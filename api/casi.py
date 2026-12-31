"""The application flow: opportunity, rules, documents, compatibility, evaluation."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from pentagent.protocol import load_protocol

from . import db, engine, evaluation, identity, potential, sources
from . import profiles as profile_registry
from .compat import semantic
from .compat.check import check as run_check
from .compat.match import candidates
from .compat.template import structure as template_structure
from .documents import extract, upload
from .errors import ApiError, not_found
from .framework.service import Frameworks
from .net import Fetcher, SourceError
from .opportunities.identifiers import parse_input
from .opportunities.model import Opportunity
from .opportunities.service import Opportunities
from .programmes import eic, prefill
from .programmes import registry as eic_registry

log = logging.getLogger("casi")
ROLES = ("draft", "template")
LETTER = "commitment_letter"  # EIC only; counted, never read and never sent to a model
BUDGET = "budget_table"
UPLOAD_SOURCES = ("general_annexes", "work_programme")
# Below this share of the template's mandatory numbered sections found, the draft is shown as not looking
# like the template. It changes only what the user is told, never what is blocked.
TEMPLATE_MATCH_MIN_SHARE = 0.3


def template_match(sections: list[dict]) -> dict:
    expected = [s for s in sections if s["requirement"] == "mandatory" and not s["not_applicable"]]
    found = sum(1 for s in expected if s["matched"])
    return {"expected": len(expected), "found": found,
            "looks_like_template": not expected or found / len(expected) >= TEMPLATE_MATCH_MIN_SHARE}


class Casi:
    def __init__(self, runner):
        """``runner`` is the existing Service, which owns proposals' versions and runs."""
        self.runner = runner
        settings = runner.settings
        self.db_path, self.data_dir = settings.db_path, settings.data_dir
        self.sources = sources.Sources(self.db_path, self.data_dir,
                                       Fetcher(settings.offline, settings.transport))
        self.opportunities = Opportunities(self.db_path, self.data_dir, self.sources)
        self.frameworks = Frameworks(self.db_path, self.sources, self.opportunities, settings.inline_jobs)
        self.frameworks.fail_interrupted()
        self._templates: dict[str, tuple[dict, dict]] = {}
        self.semantic_transport = None  # tests replace the network here

    def _one(self, sql: str, args: tuple) -> dict | None:
        with db.connect(self.db_path) as con:
            return db.row(con, sql, args)

    # ---- opportunities --------------------------------------------------------

    def facets(self) -> dict:
        items = self.opportunities.all()
        registry = sources.registry()
        programmes = [{"id": key, "label": registry["programme_labels"].get(key, key), "period": period}
                      for period, entry in registry["periods"].items() for key in entry["work_programmes"]]
        values = lambda name: sorted({getattr(i, name) for i in items if getattr(i, name)})  # noqa: E731
        return {"programme": "Horizon Europe", "work_programmes": programmes, "clusters": values("cluster"),
                "calls": values("call_id"), "destinations": values("destination"),
                "action_types": values("action_type"), "statuses": values("status"),
                "offline": self.sources.fetcher.offline, "stored_topics": len(items)}

    def search(self, filters: dict, page: int, size: int = 25) -> dict:
        size = min(max(size, 1), 500)
        items = self.opportunities.all()
        for name in ("cluster", "call_id", "destination", "action_type", "status"):
            if filters.get(name):
                items = [i for i in items if getattr(i, name) == filters[name]]
        words = (filters.get("q") or "").lower().split()
        items = [i for i in items if all(w in f"{i.topic_id} {i.title}".lower() for w in words)]
        keys = ("topic_id", "title", "call_id", "cluster", "destination", "action_type", "status",
                "deadlines", "two_stage")
        start = max(page - 1, 0) * size
        return {"total": len(items), "page": page,
                "items": [{k: getattr(i, k) for k in keys} for i in items[start:start + size]]}

    def refresh(self, prefix: str, period: str) -> dict:
        if period not in sources.registry()["periods"] or \
                prefix not in sources.registry()["periods"][period]["work_programmes"]:
            raise ApiError(400, "invalid_request", "Unknown work programme.")
        try:
            count = self.opportunities.load_programme(prefix, period, refresh=True)
        except SourceError as exc:
            raise ApiError(502, exc.code, exc.message) from exc
        return {"topics": count}

    def opportunity(self, topic_id: str) -> dict:
        return json.loads(self.opportunities.get(topic_id).model_dump_json())

    def upload_source(self, kind: str, topic_id: str, filename: str, data: bytes) -> dict:
        if kind not in UPLOAD_SOURCES:
            raise ApiError(400, "invalid_request", "kind must be general_annexes or work_programme.")
        if upload.sniff(data, filename) != "pdf":
            raise ApiError(400, "wrong_type", "Upload the official PDF.")
        parsed = parse_input(topic_id)
        identifier = parsed.variants[-1] if parsed else ""
        period = sources.period_of(identifier)
        if not period:
            raise ApiError(400, "invalid_request",
                           "No registered work-programme period matches that identifier.")
        key = period
        if kind == "work_programme":
            programme = sources.work_programme_key(identifier)
            if not programme:
                raise ApiError(400, "invalid_request", "No work programme is registered for that identifier.")
            key = f"{programme}:{period}"
        title = f"{'General Annexes' if kind == 'general_annexes' else 'Work programme'} {period}"
        try:
            found = self.sources.add(kind, data, f"upload:{kind}:{key}", title, period, "upload")
        except SourceError as exc:
            raise ApiError(400, exc.code, exc.message) from exc
        return self.sources.listing([found["sha256"]])[0]

    # ---- proposals ------------------------------------------------------------

    def context(self, proposal_id: str) -> dict | None:
        return self._one("SELECT * FROM proposal_context WHERE proposal_id=?", (proposal_id,))

    def create_proposal(self, topic_id: str, title: str, stage: str, framework_id: str | None) -> dict:
        item = self.opportunities.get(topic_id)
        title = " ".join(title.split())[:200] or item.title or item.topic_id
        if eic_registry.is_eic(item.topic_id):
            data = eic_registry.rules(item.topic_id)
            if stage != data["stage"]:
                raise eic_registry.unsupported(item.topic_id, self.frameworks.wrong_stage(data))
            framework_id = framework_id or self.frameworks.build_eic(data)["id"]
        if framework_id:
            self._same_programme(item.topic_id, self.frameworks.get(framework_id))
        protocol_id = self.frameworks.get(framework_id)["protocol_id"] if framework_id else ""
        proposal_id = db.new_id("prop")
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,?)",
                        (proposal_id, title, item.call_id, item.topic_id, "", protocol_id, db.now()))
            con.execute("INSERT INTO proposal_context VALUES (?,?,?,?,?)",
                        (proposal_id, item.topic_id, stage or "full", None, framework_id))
        return {"proposal_id": proposal_id}

    def set_framework(self, proposal_id: str, framework_id: str) -> dict:
        context = self._context_or_404(proposal_id)
        framework = self.frameworks.get(framework_id)
        self._same_programme(context["topic_id"], framework)
        with db.connect(self.db_path) as con:
            con.execute("UPDATE proposal_context SET framework_id=? WHERE proposal_id=?",
                        (framework_id, proposal_id))
            con.execute("UPDATE proposals SET protocol_id=? WHERE id=?", (framework["protocol_id"], proposal_id))
        return {"framework_id": framework_id}

    def _context_or_404(self, proposal_id: str) -> dict:
        context = self.context(proposal_id)
        if not context:
            raise not_found("proposal", proposal_id)
        return context

    def _framework(self, context: dict) -> dict:
        if not context["framework_id"]:
            raise ApiError(409, "no_framework", "No evaluation framework yet. Build it on the opportunity screen.")
        framework = self.frameworks.get(context["framework_id"])
        if framework["status"] == "rejected":
            raise ApiError(409, "framework_rejected", "This framework was rejected by a reviewer.")
        self._same_programme(context["topic_id"], framework)
        return framework

    @staticmethod
    def _same_programme(topic_id: str, framework: dict) -> None:
        """EIC calls take only EIC rules, and EIC rules fit only the supported EIC call."""
        eic_call, eic_rules = eic_registry.is_eic(topic_id), bool(framework["record"].get("eic"))
        if eic_call != eic_rules or (eic_call and (not eic_registry.is_supported(topic_id) or framework[
                "protocol_id"] != eic_registry.protocol_id(eic_registry.rules(topic_id)))):
            raise eic_registry.unsupported(topic_id, "These scoring rules do not belong to this call.")

    def protocol_for(self, proposal_id: str):
        context = self._context_or_404(proposal_id)
        item = self.opportunities.get(context["topic_id"])
        framework = self._framework(context)
        if framework["record"].get("eic"):  # no topic text to add: the call has none
            protocol = json.loads(json.dumps(framework["protocol"]))
            protocol["provenance"].update(framework_id=framework["id"], topic_id=item.topic_id,
                                          topic_sha256=item.content_sha256)
        else:
            protocol = evaluation.run_protocol(framework, item)
        # the Chair also gives the estimate behind "estimated potential score", in the same call
        protocol = {**protocol, "prompts": {**protocol.get("prompts", {}), "chair": potential.CHAIR_PROMPT}}
        return load_protocol(protocol)

    # ---- documents ------------------------------------------------------------

    def documents(self, proposal_id: str) -> list[dict]:
        self._context_or_404(proposal_id)
        with db.connect(self.db_path) as con:
            found = db.rows(con, "SELECT * FROM documents WHERE proposal_id=? ORDER BY created_at", (proposal_id,))
        return [self._document_view(d) for d in found]

    @staticmethod
    def _document_view(row: dict) -> dict:
        extracted = json.loads(row["extracted_json"]) if row["extracted_json"] else None
        return {**{k: row[k] for k in ("id", "proposal_id", "version_no", "role", "filename", "sha256", "size",
                                       "mime", "status", "created_at")},
                "warnings": json.loads(row["warnings_json"]),
                "stats": extracted["stats"] if extracted else None}

    def _document(self, document_id: str) -> dict:
        found = self._one("SELECT * FROM documents WHERE id=?", (document_id,))
        if not found:
            raise not_found("document", document_id)
        return found

    def add_document(self, proposal_id: str, role: str, filename: str, data: bytes) -> dict:
        context = self._context_or_404(proposal_id)
        is_eic = eic_registry.is_eic(context["topic_id"])
        need = eic_registry.needs(eic_registry.rules(context["topic_id"])) if is_eic else {}
        extra = [name for name, key in ((LETTER, "letters"), (BUDGET, "budget_table")) if need.get(key)]
        if role not in (["draft", *extra] if is_eic else ROLES):
            raise ApiError(400, "invalid_request",
                           "role must be " + " or ".join(f"'{r}'" for r in ["draft", *extra]) + "." if is_eic
                           else "role must be 'draft' or 'template'.")
        if role == BUDGET:
            return self._add_attachment(proposal_id, BUDGET, filename, data, upload.sniff_table(data, filename))
        kind = upload.sniff(data, filename)
        if role == LETTER:
            if kind == "txt":
                raise ApiError(400, "wrong_type", "Upload each letter as a PDF or Word file.")
            return self._add_attachment(proposal_id, LETTER, filename, data, kind)
        if is_eic and kind != "pdf":
            raise ApiError(400, "wrong_type", "Upload your Part B as a PDF. EIC page limits cannot be "
                                              "checked in other formats.")
        sha, path = upload.store(self.data_dir / "uploads" / proposal_id / role, data, filename)
        if role == "draft":
            template = None if is_eic else self._template_source(context, download=False, quiet=True)
            if template and template["sha256"] == sha:
                raise ApiError(400, "template_as_draft", "This is the empty template, not your draft.")
        elif kind == "txt" and not filename.lower().endswith((".txt", ".md")):
            raise ApiError(400, "wrong_type", "Upload the template as .docx or .pdf.")
        status, warnings, extracted = "READY", [], None
        try:
            extracted = extract.extract(data, kind)
            warnings = extracted.pop("warnings")
            extracted.pop("removed", None)
        except ValueError as exc:
            status, warnings = "FAILED", [str(exc)]
        except Exception as exc:  # a bad file must never crash the server or leak its text
            log.warning("extraction failed for a %s upload: %s", kind, type(exc).__name__)
            status, warnings = "FAILED", [f"The file could not be read ({type(exc).__name__})."]
        if role == "template" and status == "READY":
            if kind == "txt":
                warnings.append("A text template is accepted for testing only.")
            else:
                self.sources.add("application_form", data, f"upload:application_form:{context['topic_id']}",
                                 "Part B template (uploaded)", sources.period_of(context["topic_id"]) or "",
                                 "upload")
        document_id = db.new_id("doc")
        with db.connect(self.db_path) as con:
            number = db.row(con, "SELECT COUNT(*) AS n FROM documents WHERE proposal_id=? AND role=?",
                            (proposal_id, role))["n"] + 1
            con.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (document_id, proposal_id, number, role, upload.safe_name(filename), sha, len(data),
                         upload.MIME[kind], str(path), status, json.dumps(warnings),
                         json.dumps(extracted, ensure_ascii=False) if extracted else None, db.now()))
        return self._document_view(self._document(document_id))

    def _add_attachment(self, proposal_id: str, role: str, filename: str, data: bytes, kind: str) -> dict:
        """A letter or a budget table: stored so it can be counted. No text is extracted: signed letters are
        often scans, and neither has a place in a model request."""
        sha, path = upload.store(self.data_dir / "uploads" / proposal_id / role, data, filename)
        document_id = db.new_id("doc")
        with db.connect(self.db_path) as con:
            number = db.row(con, "SELECT COUNT(*) AS n FROM documents WHERE proposal_id=? AND role=?",
                            (proposal_id, role))["n"] + 1
            con.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (document_id, proposal_id, number, role, upload.safe_name(filename), sha, len(data),
                         upload.MIME[kind], str(path), "READY", "[]", None, db.now()))
        return self._document_view(self._document(document_id))

    # ---- EIC ------------------------------------------------------------------

    def _eic_context(self, proposal_id: str) -> dict:
        context = self._context_or_404(proposal_id)
        if not eic_registry.is_eic(context["topic_id"]):
            raise ApiError(409, "not_eic", "This applies to EIC proposals only.")
        return context

    def read_proposal(self, data: bytes) -> dict:
        """For the confirmation screen: what the PDF already says. The file is read and dropped."""
        if upload.sniff(data, "proposal.pdf") != "pdf":
            raise ApiError(400, "wrong_type", "Upload your Part B as a PDF.")
        try:
            return prefill.read(data)
        except Exception as exc:
            raise ApiError(400, "unreadable_file", "The file could not be read.") from exc

    def _draft_facts(self, draft: dict) -> dict:
        try:
            return prefill.read(Path(draft["stored_path"]).read_bytes())
        except Exception:  # unknown stays unknown
            return {"organisations": None, "budget_in_pdf": False}

    def set_eic_details(self, proposal_id: str, organisations: int | None, public_confirmed: bool,
                        letter_ids: list[str]) -> dict:
        self._eic_context(proposal_id)
        if organisations is None:
            organisations = self._draft_facts(self._latest_draft(proposal_id))["organisations"]
        if organisations is None:
            organisations = 0  # not asked any more; 0 means unknown
        elif not 1 <= organisations <= 200:
            raise ApiError(400, "invalid_request", "The number of organisations must be from 1 to 200.")
        own = {d["id"] for d in self.documents(proposal_id) if d["role"] == LETTER}
        if set(letter_ids) - own:
            raise ApiError(400, "invalid_request", "A letter does not belong to this application.")
        with db.connect(self.db_path) as con:
            con.execute("INSERT OR REPLACE INTO eic_details VALUES (?,?,?,?,?)",
                        (proposal_id, organisations, int(public_confirmed), json.dumps(letter_ids), db.now()))
        letters = self._letter_count(proposal_id, letter_ids)
        return {"organisations": organisations or None, "letters": letters,
                "letters_missing": max(organisations - letters, 0)}

    def _letter_count(self, proposal_id: str, letter_ids: list[str]) -> int:
        """Different files only: the same letter uploaded twice counts once."""
        return len({d["sha256"] for d in self.documents(proposal_id)
                    if d["role"] == LETTER and d["id"] in set(letter_ids)})

    def eic_details(self, proposal_id: str) -> dict:
        """The stored answers. The screen no longer asks for a public-text tick (owner's decision)."""
        found = self._one("SELECT * FROM eic_details WHERE proposal_id=?", (proposal_id,))
        if not found:
            raise ApiError(409, "eic_details_required", "The details for this call are missing.")
        return found

    def eic_checks(self, proposal_id: str, version_id: str) -> dict:
        details = self.eic_details(proposal_id)
        link = self._one("SELECT draft_id FROM version_links WHERE version_id=?", (version_id,))
        draft = self._document(link["draft_id"]) if link else self._latest_draft(proposal_id)
        letters = self._letter_count(proposal_id, json.loads(details["letter_ids_json"]))
        data = eic_registry.rules(self._context_or_404(proposal_id)["topic_id"])
        budget = any(d["role"] == BUDGET for d in self.documents(proposal_id)) \
            or self._draft_facts(draft)["budget_in_pdf"]
        return eic.eligibility(data, details["organisations"] or None, letters,
                               eic.layout(json.loads(draft["extracted_json"]), data), budget)

    def _eic_report(self, proposal_id: str, context: dict) -> dict:
        """In place of the Horizon template comparison: find the two sections and the page span."""
        framework = self._framework(context)
        draft = self._latest_draft(proposal_id)
        if not draft["extracted_json"]:
            raise ApiError(409, "draft_unreadable", "Your Part B could not be read. Upload it again as a PDF.")
        rules = eic_registry.rules(context["topic_id"])
        sections, found = eic.build_sections(json.loads(draft["extracted_json"]), rules)
        data = eic.package_data(rules, proposal_id, self._title(proposal_id), draft, framework["id"], sections)
        info = {"sections": len(sections), "omitted_empty": [], "est_tokens": 0, "injection_hits": [],
                "problems": []}
        if sections:
            checked = engine.check_package(engine.make_package(data))
            info.update(est_tokens=checked.get("est_tokens", 0),
                        injection_hits=checked.get("injection_hits", []), problems=checked.get("problems", []))
        report = {"id": db.new_id("rep"), "status": "passed",
                  "counts": {"passed": 0, "needs_review": 0, "action_required": 0}, "sections": [],
                  "criteria": [], "issues": [], "passed": [], "template_tables": [], "settings": {},
                  "disclaimer": "EIC: only the section headings and the page span are checked.",
                  "semantic": {"enabled": False, "status": "off", "suggestions": []},
                  "eic": {k: found[k] for k in ("section_pages", "total_pages", "cut_after_page", "limit")},
                  "package": info, "draft_id": draft["id"], "draft_filename": draft["filename"],
                  "draft_version": draft["version_no"], "template_sha256": eic_registry.rules_sha256(rules),
                  "framework_id": framework["id"], "created_at": db.now()}
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO compat_reports VALUES (?,?,?,?,?,?,?)",
                        (report["id"], proposal_id, draft["id"], report["template_sha256"], framework["id"],
                         json.dumps(report, ensure_ascii=False), report["created_at"]))
        return report

    def _title(self, proposal_id: str) -> str:
        return self._one("SELECT title FROM proposals WHERE id=?", (proposal_id,))["title"]

    def proposal_identity(self, version_id: str) -> dict | None:
        """Name and acronym from the draft an evaluation used."""
        link = self._one("SELECT draft_id FROM version_links WHERE version_id=?", (version_id,))
        if not link:
            return None
        draft = self._document(link["draft_id"])
        return identity.read(draft["stored_path"], json.loads(draft["extracted_json"] or "null"))

    def delete_document(self, document_id: str) -> dict:
        row = self._document(document_id)
        if self._one("SELECT version_id FROM version_links WHERE draft_id=?", (document_id,)):
            raise ApiError(409, "in_use", "An evaluation used this draft; it is kept for the audit trail.")
        with db.connect(self.db_path) as con:
            con.execute("DELETE FROM compat_reports WHERE draft_id=?", (document_id,))
            con.execute("DELETE FROM documents WHERE id=?", (document_id,))
            if row["role"] == "template":
                context = self.context(row["proposal_id"])
                con.execute("DELETE FROM rule_sources WHERE url=? AND sha256=?",
                            (f"upload:application_form:{context['topic_id']}", row["sha256"]))
            others = db.row(con, "SELECT COUNT(*) AS n FROM documents WHERE stored_path=?", (row["stored_path"],))
        if not others["n"]:
            Path(row["stored_path"]).unlink(missing_ok=True)
        return {"deleted": document_id}

    def document_structure(self, document_id: str) -> dict:
        row = self._document(document_id)
        if not row["extracted_json"]:
            return {"blocks": [], "stats": None}
        extracted = json.loads(row["extracted_json"])
        blocks = [{**b, "text": b["text"][:500]} for b in extracted["blocks"]]
        return {"blocks": blocks, "stats": extracted["stats"]}

    # ---- template -------------------------------------------------------------

    def _template_source(self, context: dict, download: bool, quiet: bool = False) -> dict | None:
        item = self.opportunities.get(context["topic_id"])
        try:
            return self.frameworks.template_for(item, context["stage"], download)
        except SourceError as exc:
            if quiet:
                return None
            raise ApiError(409, "template_required",
                           f"The official Part B template is required. {exc.message}") from exc

    def _template(self, source: dict) -> tuple[dict, dict]:
        """(structure, extracted) of a stored template."""
        sha = source["sha256"]
        if sha not in self._templates:
            data = Path(source["stored_path"]).read_bytes()
            try:
                extracted = extract.extract(data, "pdf" if data[:4] == b"%PDF" else "docx")
            except ValueError as exc:
                raise ApiError(409, "template_unreadable", f"The template cannot be read: {exc}") from exc
            self._templates[sha] = (template_structure(extracted, sha), extracted)
        return self._templates[sha]

    def template_state(self, context: dict) -> dict:
        if eic_registry.is_eic(context["topic_id"]):
            return {"available": False, "download_url": "", "error": eic_registry.rules(context["topic_id"])["template"]}
        item = self.opportunities.get(context["topic_id"])
        url = self.frameworks.template_url(item, context["stage"])
        source = self._template_source(context, download=False, quiet=True)
        if not source:
            return {"available": False, "download_url": url}
        try:
            built, _ = self._template(source)
        except ApiError as exc:
            return {"available": False, "download_url": url, "error": exc.message}
        return {"available": True, "download_url": url, "origin": source["origin"],
                "retrieved_at": source["retrieved_at"], "sha256": source["sha256"], "title": source["title"],
                "sections": [{k: s[k] for k in ("number", "title", "level", "optional")}
                             for s in built["sections"]],
                "tables": [t["number"] for t in built["tables"]]}

    def fetch_template(self, proposal_id: str) -> dict:
        context = self._context_or_404(proposal_id)
        if eic_registry.is_eic(context["topic_id"]):
            return self.template_state(context)
        self._template_source(context, download=True)
        return self.template_state(context)

    # ---- the user's corrections ------------------------------------------------

    def _draft_version(self, proposal_id: str, version_id: str) -> dict:
        self._context_or_404(proposal_id)
        row = self._document(version_id)
        if row["proposal_id"] != proposal_id or row["role"] != "draft" or not row["extracted_json"]:
            raise not_found("draft version", version_id)
        return row

    def headings(self, proposal_id: str, version_id: str) -> list[dict]:
        """Lines of one draft the user can pick as a section's heading."""
        blocks = json.loads(self._draft_version(proposal_id, version_id)["extracted_json"])["blocks"]
        out = []
        for found in candidates(blocks):
            block = found["block"]
            after = next((b["text"] for b in blocks if b["index"] > block["index"]
                          and b["type"] == "paragraph"), "")
            out.append({"block": block["index"], "number": found["number"], "title": found["title"][:200],
                        "page": block["page"], "excerpt": after[:120]})
        return out

    def _saved(self, document_sha256: str, template_sha256: str, blocks: list[dict]) -> dict:
        """{template section: block index or None}. A saved choice whose heading no longer reads the same
        (a newer reader) is ignored rather than applied to the wrong line."""
        with db.connect(self.db_path) as con:
            found = db.rows(con, "SELECT * FROM compat_mappings WHERE document_sha256=? AND template_sha256=?",
                            (document_sha256, template_sha256))
        texts = {b["index"]: b["text"][:300] for b in blocks}
        return {r["template_section"]: r for r in found
                if r["draft_block_index"] is None or texts.get(r["draft_block_index"]) == r["draft_heading_text"]}

    def set_mappings(self, proposal_id: str, version_id: str, items: list[dict]) -> dict:
        context = self._context_or_404(proposal_id)
        row = self._draft_version(proposal_id, version_id)
        source = self._template_source(context, download=True)
        built, _ = self._template(source)
        sections = {s["number"]: s for s in built["sections"]}
        blocks = json.loads(row["extracted_json"])["blocks"]
        allowed = {f["block"]["index"]: f["block"]["text"][:300] for f in candidates(blocks)}
        report = self.run_compatibility(proposal_id)
        reviewable = {i["template_ref"] for i in report["issues"] if i["status"] == "needs_review"}
        for item in items:  # everything is validated before anything is written
            number, index = item["template_section"], item.get("draft_block_index")
            if number not in sections:
                raise ApiError(400, "invalid_request", "Unknown template section.")
            if index is not None and index not in allowed:
                raise ApiError(400, "invalid_request", "That heading is not part of this draft.")
            if item.get("not_applicable") and (index is not None or not (
                    sections[number]["requirement"] != "mandatory" or number in reviewable)):
                raise ApiError(400, "invalid_request",
                               "Only an optional, conditional or uncertain section can be marked not applicable.")
        with db.connect(self.db_path) as con:
            for item in items:
                number, index = item["template_section"], item.get("draft_block_index")
                key = (row["sha256"], source["sha256"], number)
                con.execute("DELETE FROM compat_mappings WHERE document_sha256=? AND template_sha256=? "
                            "AND template_section=?", key)
                if index is None and not item.get("not_applicable"):
                    continue
                con.execute("INSERT INTO compat_mappings VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (db.new_id("map"), proposal_id, version_id, *key, index, allowed.get(index),
                             "suggestion" if item.get("accepted_suggestion") else "user", db.now()))
        return self.run_compatibility(proposal_id)

    # ---- compatibility --------------------------------------------------------

    def _latest_draft(self, proposal_id: str) -> dict:
        found = self._one("SELECT * FROM documents WHERE proposal_id=? AND role='draft' "
                          "ORDER BY version_no DESC", (proposal_id,))
        if not found:
            raise ApiError(409, "no_draft", "Upload your draft first.")
        if found["status"] != "READY":
            raise ApiError(409, "draft_unreadable", "; ".join(json.loads(found["warnings_json"])))
        return found

    def _page_limit(self, built: dict, item: Opportunity, framework: dict) -> tuple[int | None, str]:
        wanted = "page_limit_lump_sum" if item.lump_sum else "page_limit"
        if built[wanted]:
            return built[wanted], "template" + (", lump sum" if item.lump_sum else "")
        sha = framework["record"]["source"]["sha256"]
        if sha:
            text = " ".join(" ".join(p["text"].split()) for p in self.sources.pages(sha))
            found = template_structure({"blocks": [{"type": "paragraph", "text": text, "page": 1,
                                                    "number": None}]})
            if found[wanted]:
                return found[wanted], "General Annexes" + (", lump sum" if item.lump_sum else "")
        if built["page_limit"]:
            return built["page_limit"], "template, general limit"
        return None, ""

    def run_compatibility(self, proposal_id: str, semantic_profile: str = "",
                          confirm_public: bool = False) -> dict:
        context = self._context_or_404(proposal_id)
        if eic_registry.is_eic(context["topic_id"]):
            return self._eic_report(proposal_id, context)  # no template and no model-based matching
        framework = self._framework(context)
        draft = self._latest_draft(proposal_id)
        source = self._template_source(context, download=True)
        built, _ = self._template(source)
        item = self.opportunities.get(context["topic_id"])
        extracted = json.loads(draft["extracted_json"])
        limit, limit_source = self._page_limit(built, item, framework)
        saved = self._saved(draft["sha256"], source["sha256"], extracted["blocks"])
        report = run_check(built, extracted, framework["record"]["criteria"],
                           is_pdf=draft["mime"] == upload.MIME["pdf"],
                           page_limit=limit, page_limit_source=limit_source,
                           manual={number: r["draft_block_index"] for number, r in saved.items()})
        for section in report["sections"]:
            choice = saved.get(section["number"])
            section["mapping"] = choice["source"] if choice else None
        report["template_match"] = template_match(report["sections"])
        report["semantic"] = {"enabled": semantic.enabled(), "status": "off", "suggestions": []}
        if semantic.enabled() and semantic_profile and confirm_public:
            semantic.add_to_report(report, self._suggest(semantic_profile, report, built, extracted))
        sections, omitted = evaluation.build_sections(extracted, report["sections"])
        data = self._package_data(proposal_id, draft, item, framework, sections)
        info = {"sections": len(sections), "omitted_empty": omitted, "est_tokens": 0, "injection_hits": [],
                "problems": []}
        if sections:
            checked = engine.check_package(engine.make_package(data))
            info.update(est_tokens=checked.get("est_tokens", 0),
                        injection_hits=checked.get("injection_hits", []), problems=checked.get("problems", []))
        report.update(package=info, draft_id=draft["id"], draft_filename=draft["filename"],
                      draft_version=draft["version_no"], template_sha256=source["sha256"],
                      framework_id=framework["id"], id=db.new_id("rep"), created_at=db.now())
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO compat_reports VALUES (?,?,?,?,?,?,?)",
                        (report["id"], proposal_id, draft["id"], source["sha256"], framework["id"],
                         json.dumps(report, ensure_ascii=False), report["created_at"]))
        return report

    def _suggest(self, name: str, report: dict, built: dict, extracted: dict) -> dict:
        engine.load_env()
        if not profile_registry.known(name) or not profile_registry.is_live(name) \
                or not profile_registry.needs_confirm_public(engine.load_profile(name)):
            return {"status": "needs a live development profile", "suggestions": []}
        return semantic.suggest(db_path=self.db_path, report=report, template=built, blocks=extracted["blocks"],
                                profile=engine.to_plain(engine.load_profile(name)),
                                transport=self.semantic_transport)

    def _package_data(self, proposal_id, draft, item, framework, sections) -> dict:
        proposal = self._one("SELECT title FROM proposals WHERE id=?", (proposal_id,))
        return {
            "package_id": f"{proposal_id}-d{draft['version_no']}", "title": proposal["title"],
            "subject": f"Horizon Europe {item.action_type} proposal, Part B, topic {item.topic_id}",
            "sections": sections,
            "metadata": {"topic_id": item.topic_id, "draft_sha256": draft["sha256"],
                         "framework_id": framework["id"]},
        }

    def latest_report(self, proposal_id: str) -> dict | None:
        found = self._one("SELECT report_json FROM compat_reports WHERE proposal_id=? "
                          "ORDER BY created_at DESC", (proposal_id,))
        return json.loads(found["report_json"]) if found else None

    # ---- evaluation -----------------------------------------------------------

    def evaluate(self, proposal_id: str, profile: str, scenario: str, acknowledge: bool,
                 confirm_public: bool, report: dict | None = None, proceed_anyway: bool = False) -> dict:
        """``report`` is a compatibility check just run on the current draft (the route runs it off the
        event loop); without one it is run here. A stored, older report is never reused."""
        if not profile_registry.known(profile):
            raise ApiError(400, "unknown_profile",
                           f"profile must be one of: {', '.join(engine.profile_names())}.")
        topic_id = self._context_or_404(proposal_id)["topic_id"]
        is_eic = eic_registry.is_eic(topic_id)
        if is_eic:
            self.eic_details(proposal_id)
            confirm_public = True
        report = report or self.run_compatibility(proposal_id)
        # The owner's decision for now: the user may override blocking structure items, and the run records it.
        # To block again, remove "and not proceed_anyway".
        if report["counts"]["action_required"] and not proceed_anyway:
            raise ApiError(409, "compatibility_blocked",
                           f"{report['counts']['action_required']} issue(s) need action. Fix them in your draft "
                           "(or correct a wrong match) and check again.")
        if report["counts"]["needs_review"] and not acknowledge:
            raise ApiError(409, "review_required",
                           f"{report['counts']['needs_review']} item(s) need your review. Look at them, then "
                           "confirm that you have.")
        if profile_registry.needs_confirm_public(engine.load_profile(profile)) and not confirm_public:
            raise ApiError(409, "confirm_public_required",
                           "Development models may keep what you send. Confirm the text is synthetic "
                           "or already public.")
        context = self.context(proposal_id)
        framework = self._framework(context)
        self.runner._build_profile(profile, scenario, framework["protocol_id"])  # fails early: missing key
        draft = self._document(report["draft_id"])
        item = self.opportunities.get(context["topic_id"])
        if is_eic:
            rules = eic_registry.rules(topic_id)
            sections, _ = eic.build_sections(json.loads(draft["extracted_json"]), rules)
            data = eic.package_data(rules, proposal_id, self._title(proposal_id), draft, framework["id"], sections)
        else:
            sections, _ = evaluation.build_sections(json.loads(draft["extracted_json"]), report["sections"])
            data = self._package_data(proposal_id, draft, item, framework, sections)
        package, _ = self.runner.checked_package(data)
        with db.connect(self.db_path) as con:
            latest = db.row(con, "SELECT * FROM proposal_versions WHERE proposal_id=? ORDER BY version DESC",
                            (proposal_id,))
        if latest and latest["package_sha256"] == package.sha256():
            version_id = latest["id"]
        else:
            with db.connect(self.db_path) as con:
                version_id = self.runner._insert_version(
                    con, proposal_id, (latest["version"] + 1) if latest else 1, package,
                    f"Draft {draft['version_no']}: {draft['filename']}")
        with db.connect(self.db_path) as con:
            con.execute("INSERT OR REPLACE INTO version_links VALUES (?,?,?,?)",
                        (version_id, draft["id"], report["id"], int(bool(report["counts"]["needs_review"]))))
        override = None
        if report["counts"]["action_required"]:
            override = {"action_required": report["counts"]["action_required"],
                        "needs_review": report["counts"]["needs_review"]}
        started = self.runner.start_run(version_id, profile, scenario, None, confirm_public, override=override)
        return {**started, "version_id": version_id}

    def workspace(self, proposal_id: str) -> dict:
        context = self._context_or_404(proposal_id)
        item = self.opportunities.get(context["topic_id"])
        framework = self.frameworks.get(context["framework_id"]) if context["framework_id"] else None
        report = self.latest_report(proposal_id)
        if report and "needs_review" not in report["counts"]:
            report = None  # made by the earlier check, which had no such status: check again
        documents = self.documents(proposal_id)
        drafts = [d for d in documents if d["role"] == "draft"]
        if report:
            current = drafts and report["draft_id"] == drafts[-1]["id"] \
                and report["framework_id"] == context["framework_id"]
            report["stale"] = not current
        return {"proposal": self.runner.proposal(proposal_id), "stage": context["stage"],
                "opportunity": json.loads(item.model_dump_json(exclude={"topic_text"})),
                "framework": framework_view(framework) if framework else None,
                "documents": documents, "template": self.template_state(context), "report": report}


def framework_view(framework: dict) -> dict:
    """What the UI needs: no protocol dump, but every rule with its quote."""
    record = framework["record"]
    return {**{k: framework[k] for k in ("id", "status", "protocol_id", "protocol_sha256",
                                         "verified_by", "verified_at")},
            **{k: record[k] for k in ("action_type", "stage", "period", "criteria", "numbers", "scale",
                                      "overall_threshold", "checks", "source", "extracted_at")},
            **({"needs": record["needs"]} if "needs" in record else {})}
