"""Resolve, store and list opportunities."""
from __future__ import annotations

import json
from pathlib import Path

from .. import db, sources
from ..programmes import registry as eic_registry
from ..errors import ApiError
from ..net import SourceError
from ..pdftext import strip_furniture
from . import portal, workprogramme
from .identifiers import match_key, parse_input
from .model import Document, Opportunity


class Opportunities:
    def __init__(self, db_path: Path, data_dir: Path, source_store: sources.Sources):
        self.db_path = db_path
        self.snapshots = data_dir / "opportunities" / "snapshot"
        self.sources = source_store
        self._lines: dict[str, list] = {}

    # ---- store ----------------------------------------------------------------

    def save(self, item: Opportunity) -> Opportunity:
        item.fetched_at = item.fetched_at or db.now()
        key = sources.work_programme_key(item.topic_id)
        if key:
            item.cluster = sources.registry()["programme_labels"].get(key, key)
        item.seal()
        with db.connect(self.db_path) as con:
            con.execute("INSERT OR REPLACE INTO opportunities VALUES (?,?,?,?,?,?,?,?)",
                        (item.topic_id, item.cluster, item.call_id, item.destination, item.action_type,
                         item.title, item.model_dump_json(), item.fetched_at))
        self.snapshots.mkdir(parents=True, exist_ok=True)
        (self.snapshots / f"{item.topic_id}.json").write_text(item.model_dump_json(indent=1), encoding="utf-8")
        return item

    def all(self) -> list[Opportunity]:
        with db.connect(self.db_path) as con:
            found = db.rows(con, "SELECT data_json FROM opportunities ORDER BY topic_id")
        known = {r.topic_id: r for r in
                 (Opportunity.model_validate_json(f["data_json"]) for f in found)}
        for path in sorted(self.snapshots.glob("*.json")) if self.snapshots.is_dir() else []:
            if path.stem not in known:
                item = Opportunity.model_validate_json(path.read_text(encoding="utf-8"))
                item.source = f"Saved snapshot from {item.fetched_at[:10]} ({item.source})"
                known[item.topic_id] = item
        # an EIC record stored by an earlier version may carry a Horizon action type: never serve it
        return [known[k].with_status() for k in sorted(known) if not eic_registry.is_eic(k)]

    def get(self, topic_id: str) -> Opportunity:
        if eic_registry.is_eic(topic_id):
            return eic_registry.opportunity(topic_id)
        key = match_key(topic_id)
        for item in self.all():
            if match_key(item.topic_id) == key:
                return item
        raise ApiError(404, "not_found", f"No stored opportunity '{topic_id}'. Search for it first.")

    # ---- work programme --------------------------------------------------------

    def work_programme(self, identifier: str, refresh: bool = False) -> dict:
        key = sources.work_programme_key(identifier)
        period = sources.period_of(identifier)
        if not key or not period:
            raise SourceError("no_address", f"No work programme is registered for {identifier}. "
                                            "Upload the work programme PDF.")
        url = sources.registry()["periods"][period]["work_programmes"][key]
        return self.sources.obtain("work_programme", url, f"{key}:{period}",
                                   f"Work programme {period}, {key}", period, refresh)

    def lines(self, sha: str) -> list:
        if sha not in self._lines:
            self._lines = {sha: strip_furniture(self.sources.pages(sha))}  # keep one document in memory
        return self._lines[sha]

    def _from_document(self, document: dict, ident: str) -> Opportunity | None:
        item = workprogramme.parse_topic(self.lines(document["sha256"]), ident)
        if not item:
            return None
        uploaded = document["origin"] == "upload"
        url = "" if uploaded else document["url"]
        item.source = f"{document['title']}{' (uploaded by you)' if uploaded else ''}"
        item.source_url, item.source_sha256 = url, document["sha256"]
        if url:
            item.documents.append(Document(kind="work_programme", title=document["title"], url=url))
        return item

    def load_programme(self, prefix: str, period: str, refresh: bool = False) -> int:
        """Read every topic of one work programme into the browse list."""
        document = self.work_programme(f"{prefix}-{period[:4]}", refresh)
        count = 0
        for ident in workprogramme.topic_ids(self.lines(document["sha256"])):
            item = self._from_document(document, ident)
            if item:
                self.save(item)
                count += 1
        return count

    # ---- resolver --------------------------------------------------------------

    def resolve(self, text: str, refresh: bool = False) -> dict:
        parsed = parse_input(text)
        if not parsed:
            raise ApiError(400, "not_found", "That is not a topic ID, call ID or Funding & Tenders Portal link.")
        if eic_registry.is_eic(parsed.identifier):
            found = eic_registry.opportunity(parsed.identifier)  # refuses every other EIC call
            return {"kind": "topic", "identifier": parsed.identifier, "notes": [], "source": found.source,
                    "fetched_at": found.fetched_at, "opportunity": found.model_dump()}
        keys = {match_key(v) for v in parsed.variants}
        notes: list[str] = []

        def pick(items):
            topics = [i for i in items if match_key(i.topic_id) in keys]
            if topics and parsed.kind_hint != "call":
                return "topic", topics[:1]
            calls = [i for i in items if i.call_id and match_key(i.call_id) in keys]
            return ("call", calls) if calls else (None, [])

        kind, found = pick(self.all())
        if refresh or kind != "topic":  # a call's topic list may be incomplete in the cache
            unreachable = []
            fresh: list[Opportunity] = []
            ident = parsed.variants[-1]
            try:
                fresh = portal.search(self.sources.fetcher, ident)
                if not fresh:
                    notes.append("The portal search service returned no matching record.")
            except SourceError as exc:
                unreachable.append(exc.message)
            try:
                document = self.work_programme(ident, refresh)
                lines = self.lines(document["sha256"])
                wanted = [i for i in workprogramme.topic_ids(lines)
                          if match_key(i) in keys or any(match_key(i).startswith(k) for k in keys)]
                parsed_items = [x for x in (self._from_document(document, i) for i in wanted) if x]
                portal_by_key = {match_key(i.topic_id): i for i in fresh}
                for item in parsed_items:
                    extra = portal_by_key.pop(match_key(item.topic_id), None)
                    if extra:
                        item.status, item.status_note = extra.status, "from the EU portal"
                        item.call_title = item.call_title or extra.call_title
                        item.destination = item.destination or extra.destination
                        item.documents += extra.documents
                fresh = parsed_items + list(portal_by_key.values())
            except SourceError as exc:
                unreachable.append(exc.message)
            for item in fresh:
                self.save(item)
            notes += unreachable
            if fresh:
                kind, found = pick([i.with_status() for i in fresh])
            if not kind:
                kind, found = pick(self.all())
            if not kind:
                code = "unreachable" if unreachable else "not_found"
                detail = " ".join(notes) or "No source lists it."
                raise ApiError(502 if unreachable else 404, code,
                               f"'{parsed.identifier}' was not found. {detail}")
        found = [i.with_status() for i in found]
        base = {"kind": kind, "identifier": parsed.identifier, "notes": notes,
                "source": found[0].source, "fetched_at": found[0].fetched_at}
        if kind == "topic":
            return {**base, "opportunity": found[0].model_dump()}
        return {**base, "topics": [i.model_dump(exclude={"topic_text"}) for i in found]}

    def stored_json(self, topic_id: str) -> dict:
        return json.loads(self.get(topic_id).model_dump_json())
