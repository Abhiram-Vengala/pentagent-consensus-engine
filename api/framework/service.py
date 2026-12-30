"""Rules jobs, framework storage and review."""
from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path

from pentagent.protocol import load_protocol

from .. import db, sources
from ..errors import ApiError
from ..net import SourceError
from ..opportunities.model import Opportunity
from ..programmes import eic
from ..programmes import registry as eic_registry
from . import annexes, builder, rules

STEPS = ["FETCH_TOPIC", "FETCH_WORK_PROGRAMME", "FETCH_ANNEXES", "FETCH_TEMPLATE", "EXTRACT_FRAMEWORK"]


def template_key(opportunity: Opportunity, stage: str) -> str | None:
    if opportunity.action_type in ("RIA", "IA"):
        if stage != "stage1":
            return "ria_ia"
        blind = re.search(r"\bblind\b", opportunity.conditions_text, re.I)
        return "ria_ia_stage1_blind" if blind else "ria_ia_stage1"
    return {"CSA": "csa", "PCP": "pcp", "PPI": "ppi"}.get(opportunity.action_type)


class Frameworks:
    def __init__(self, db_path: Path, source_store: sources.Sources, opportunities, run_inline: bool = False):
        self.db_path = db_path
        self.sources = source_store
        self.opportunities = opportunities
        self.run_inline = run_inline
        self._lock = threading.Lock()

    # ---- template ---------------------------------------------------------------

    def template_for(self, opportunity: Opportunity, stage: str, download: bool = True) -> dict:
        """The official application form as a stored source. Raises SourceError when not obtainable."""
        key = template_key(opportunity, stage)
        if not key:
            uploaded = self.sources.cached(f"upload:application_form:{opportunity.topic_id}")
            if uploaded:
                return uploaded
            raise SourceError("no_address", f"No official template address is known for action type "
                                            f"'{opportunity.action_type or 'not found'}'. Upload the template.")
        linked = [d.url for d in opportunity.documents if d.kind == "application_form"]
        url = linked[0] if linked else sources.registry()["application_forms"].get(key)
        uploaded = self.sources.cached(f"upload:application_form:{opportunity.topic_id}")
        if uploaded:
            return uploaded
        if not download:
            cached = self.sources.cached(url)
            if cached:
                return cached
            raise SourceError("not_fetched", "The official template has not been fetched yet.")
        return self.sources.obtain("application_form", url, key, f"Part B application form ({key})",
                                   sources.period_of(opportunity.topic_id) or "")

    def template_url(self, opportunity: Opportunity, stage: str) -> str:
        key = template_key(opportunity, stage)
        linked = [d.url for d in opportunity.documents if d.kind == "application_form"]
        return linked[0] if linked else sources.registry()["application_forms"].get(key or "", "")

    # ---- jobs -------------------------------------------------------------------

    def start(self, topic_id: str, stage: str | None, refresh: bool = False) -> dict:
        opportunity = self.opportunities.get(topic_id)
        if eic_registry.is_eic(opportunity.topic_id):
            return self._eic_job(opportunity, stage)
        stage = stage or ("stage1" if opportunity.two_stage else "full")
        if stage not in builder.STAGES:
            raise ApiError(400, "invalid_request", "stage must be 'full' or 'stage1'.")
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        steps = [{"name": n, "state": "pending", "message": ""} for n in STEPS]
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO rules_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                        (job_id, opportunity.topic_id, stage, "RUNNING", json.dumps(steps), None, None,
                         "{}", db.now()))
        if self.run_inline:
            self._run(job_id, opportunity, stage, refresh)
        else:
            threading.Thread(target=self._run, args=(job_id, opportunity, stage, refresh), daemon=True).start()
        return self.job(job_id)

    def fail_interrupted(self) -> None:
        with db.connect(self.db_path) as con:
            con.execute("UPDATE rules_jobs SET state='FAILED', error=? WHERE state='RUNNING'",
                        ("The API restarted while this job was running. Start it again.",))

    def _run(self, job_id: str, opportunity: Opportunity, stage: str, refresh: bool) -> None:
        steps = {n: {"name": n, "state": "pending", "message": ""} for n in STEPS}
        result: dict = {"sources": [], "rules": [], "needs_upload": []}

        def mark(name: str, step_state: str, message: str = "", **fields) -> None:
            steps[name].update(state=step_state, message=message)
            columns = {"steps_json": json.dumps(list(steps.values())), "result_json": json.dumps(result), **fields}
            with db.connect(self.db_path) as con:
                con.execute(f"UPDATE rules_jobs SET {', '.join(f'{k}=?' for k in columns)} WHERE id=?",
                            (*columns.values(), job_id))

        current = STEPS[0]
        try:
            with self._lock:
                mark(current, "running")
                if not opportunity.topic_text:
                    raise SourceError("no_topic_text", "The stored record has no topic text.")
                result["rules"] = rules.scan(opportunity.conditions_text, opportunity.topic_text)
                mark(current, "done", opportunity.source)

                current = STEPS[1]
                mark(current, "running")
                if opportunity.source_sha256:
                    result["sources"].append(opportunity.source_sha256)
                    mark(current, "done", f"Topic read from page {opportunity.source_pages[0]}." if opportunity.source_pages else "")
                else:
                    try:
                        document = self.opportunities.work_programme(opportunity.topic_id, refresh)
                        result["sources"].append(document["sha256"])
                        mark(current, "done", document["title"])
                    except SourceError as exc:
                        result["needs_upload"].append("work_programme")
                        mark(current, "failed", exc.message)

                current = STEPS[2]
                mark(current, "running")
                period = sources.period_of(opportunity.topic_id)
                url = sources.registry()["periods"].get(period or "", {}).get("general_annexes")
                try:
                    if not period:
                        raise SourceError("no_address", "No work-programme period is registered for this topic. "
                                                        "Upload the General Annexes.")
                    document = self.sources.obtain("general_annexes", url, period,
                                                   f"General Annexes {period}", period, refresh)
                except SourceError:
                    result["needs_upload"].append("general_annexes")
                    raise
                result["sources"].append(document["sha256"])
                mark(current, "done", document["title"])

                current = STEPS[3]
                mark(current, "running")
                try:
                    template = self.template_for(opportunity, stage)
                    result["sources"].append(template["sha256"])
                    when = template["retrieved_at"][:10]
                    mark(current, "done", f"Official template fetched {when}" if template["origin"] == "download"
                         else f"Template uploaded {when}")
                except SourceError as exc:
                    result["needs_upload"].append("application_form")
                    result["template_url"] = self.template_url(opportunity, stage)
                    mark(current, "failed", exc.message)

                current = STEPS[4]
                mark(current, "running")
                framework = self.build(document, opportunity.action_type, stage)
                mark(current, "done", f"{framework['status']}", state="READY", framework_id=framework["id"])
        except (SourceError, builder.FrameworkError) as exc:
            result["error_code"] = exc.code
            result["excerpt"] = getattr(exc, "excerpt", "")
            if exc.code in ("section_not_found", "criteria_not_found", "scale_not_found"):
                result["needs_upload"].append("general_annexes")  # the document read may be the wrong one
            mark(current, "failed", exc.message, state="FAILED", error=f"{current}: {exc.message}")
        except Exception as exc:  # never leave a job running; never echo document text
            mark(current, "failed", type(exc).__name__, state="FAILED",
                 error=f"{current}: unexpected {type(exc).__name__}")

    @staticmethod
    def wrong_stage(data: dict) -> str:
        if data["stage"] == "stage1":
            return "The second stage (full proposal) is not supported yet."
        return f"EIC Pathfinder Open {data['wp_year']} has a single full application, not a first stage."

    def _eic_job(self, opportunity: Opportunity, stage: str | None) -> dict:
        """EIC rules come from a reviewed file, so there is nothing to fetch or extract."""
        data = eic_registry.rules(opportunity.topic_id)
        stage = stage or data["stage"]
        if stage != data["stage"]:
            raise eic_registry.unsupported(opportunity.topic_id, self.wrong_stage(data))
        framework = self.build_eic(data)
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        steps = [{"name": "EXTRACT_FRAMEWORK", "state": "done", "message": "Reviewed EIC rules"}]
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO rules_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                        (job_id, opportunity.topic_id, stage, "READY", json.dumps(steps), None, framework["id"],
                         "{}", db.now()))
        return self.job(job_id)

    def build_eic(self, data: dict) -> dict:
        key, protocol, record = eic.framework(data, db.now())
        with db.connect(self.db_path) as con:
            existing = db.row(con, "SELECT id FROM frameworks WHERE key=?", (key,))
        if existing:
            return self.get(existing["id"])
        load_protocol(protocol)
        return self._store(key, protocol, record, "transcribed")

    def job(self, job_id: str) -> dict:
        with db.connect(self.db_path) as con:
            row = db.row(con, "SELECT * FROM rules_jobs WHERE id=?", (job_id,))
        if not row:
            raise ApiError(404, "not_found", "No such rules job.")
        result = json.loads(row["result_json"])
        return {
            "id": row["id"], "topic_id": row["topic_id"], "stage": row["stage"], "state": row["state"],
            "steps": json.loads(row["steps_json"]), "error": row["error"],
            "error_code": result.get("error_code"), "excerpt": result.get("excerpt", ""),
            "framework_id": row["framework_id"], "needs_upload": result.get("needs_upload", []),
            "template_url": result.get("template_url", ""), "rules": result.get("rules", []),
            "sources": self.sources.listing(result.get("sources", [])),
        }

    # ---- storage and review ------------------------------------------------------

    def build(self, annex_source: dict, action_type: str, stage: str) -> dict:
        key = f"{annex_source['sha256']}:{action_type}:{stage}"
        with db.connect(self.db_path) as con:
            existing = db.row(con, "SELECT id FROM frameworks WHERE key=?", (key,))
        if existing:
            return self.get(existing["id"])
        protocol, record = builder.build(self.sources.pages(annex_source["sha256"]), annex_source,
                                         action_type, stage, db.now())
        with db.connect(self.db_path) as con:
            previous = db.row(con, "SELECT record_json FROM frameworks WHERE key LIKE ? ORDER BY created_at DESC",
                              (f"%:{action_type}:{stage}",))
        if previous:
            old = json.loads(previous["record_json"])
            fields = ("overall_threshold", "scale", "criteria")
            record["checks"]["changed_since_previous"] = [f for f in fields if old[f] != record[f]]
        return self._store(key, protocol, record, "auto_extracted")

    def fallback(self, reason: str) -> dict:
        with db.connect(self.db_path) as con:
            existing = db.row(con, "SELECT id FROM frameworks WHERE key='fallback'")
        if existing:
            return self.get(existing["id"])
        protocol, record = builder.fallback(db.now(), reason)
        return self._store("fallback", protocol, record, "fallback_default")

    def _store(self, key: str, protocol: dict, record: dict, status: str) -> dict:
        framework_id = f"fw_{uuid.uuid4().hex[:12]}"
        with db.connect(self.db_path) as con:
            con.execute("INSERT INTO frameworks VALUES (?,?,?,?,?,?,?,?,?)",
                        (framework_id, key, protocol["protocol_id"], json.dumps(protocol, ensure_ascii=False),
                         json.dumps(record, ensure_ascii=False), status, None, None, db.now()))
        return self.get(framework_id)

    def get(self, framework_id: str) -> dict:
        with db.connect(self.db_path) as con:
            row = db.row(con, "SELECT * FROM frameworks WHERE id=?", (framework_id,))
        if not row:
            raise ApiError(404, "not_found", "No such framework.")
        protocol = json.loads(row["protocol_json"])
        return {"id": row["id"], "protocol_id": row["protocol_id"], "status": row["status"],
                "verified_by": row["verified_by"], "verified_at": row["verified_at"],
                "protocol_sha256": load_protocol(protocol).sha256(),
                "record": json.loads(row["record_json"]), "protocol": protocol}

    def _update(self, framework_id: str, protocol: dict, record: dict, status: str,
                who: str | None, when: str | None) -> dict:
        load_protocol(protocol)
        with db.connect(self.db_path) as con:
            con.execute("UPDATE frameworks SET protocol_json=?, record_json=?, status=?, verified_by=?, "
                        "verified_at=? WHERE id=?",
                        (json.dumps(protocol, ensure_ascii=False), json.dumps(record, ensure_ascii=False),
                         status, who, when, framework_id))
        return self.get(framework_id)

    def review(self, framework_id: str, status: str, name: str) -> dict:
        name = " ".join(name.split())[:100]
        if not name:
            raise ApiError(400, "invalid_request", "Enter your name.")
        found = self.get(framework_id)
        if found["status"] == "fallback_default" and status == "verified":
            raise ApiError(409, "not_verifiable", "The fallback default is not built from sources.")
        when = db.now()
        protocol = found["protocol"]
        protocol["provenance"] = builder.provenance(found["record"], status, reviewed_by=name, reviewed_at=when)
        return self._update(framework_id, protocol, found["record"], status, name, when)

    def set_aspects(self, framework_id: str, criterion: str, aspects: list[str]) -> dict:
        """A reviewer may supply aspects the parser could not read. Each must be in the source word for word."""
        found = self.get(framework_id)
        record, protocol = found["record"], found["protocol"]
        if found["status"] == "fallback_default":
            raise ApiError(409, "not_editable", "The fallback default is not built from sources.")
        if record.get("eic"):
            raise ApiError(409, "not_editable", "EIC rules are changed only in the reviewed rules file.")
        entry = next((c for c in record["criteria"] if c["id"] == criterion), None)
        if not entry:
            raise ApiError(404, "not_found", "No such criterion.")
        text = annexes.Text(annexes.find_section(self.sources.pages(record["source"]["sha256"])))
        checked = []
        for aspect in aspects:
            if not aspect.strip():
                continue
            located = text.locate(aspect) if len(aspect.strip()) >= 15 else None
            if not located:
                raise ApiError(400, "quote_not_found",
                               f"This wording is not in the award-criteria text: '{aspect.strip()[:120]}'")
            checked.append(located)
        entry["aspects"], entry["aspect_pages"] = [t for t, _ in checked], [p for _, p in checked]
        for dimension in protocol["dimensions"]:
            if dimension["id"] == criterion:
                dimension["aspects"] = entry["aspects"]
        record["checks"]["aspects_edited_by_reviewer"] = True
        protocol["provenance"] = builder.provenance(record, "auto_extracted")
        return self._update(framework_id, protocol, record, "auto_extracted", None, None)
