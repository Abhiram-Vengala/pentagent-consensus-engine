"""Registry and cache of official documents. Files are stored by SHA-256 and never changed."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import db
from .net import Fetcher, SourceError
from .pdftext import read_pdf

REGISTRY_PATH = Path(__file__).resolve().parents[1] / "data" / "framework_sources.json"
KINDS = ("topic_text", "work_programme", "general_annexes", "application_form", "evaluation_form", "other")


def registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def period_of(identifier: str) -> str | None:
    if re.match(r"HORIZON-?EIC(?![A-Z])", identifier or "", re.I):
        return None  # the EIC has its own annual work programme; Horizon annexes and templates do not apply
    year = re.search(r"-(20\d\d)(?:-|$)", identifier)
    if not year:
        return None
    for period in registry()["periods"]:
        first, last = period.split("-")
        if int(first) <= int(year.group(1)) <= int(last):
            return period
    return None


def work_programme_key(identifier: str) -> str | None:
    period = period_of(identifier)
    if not period:
        return None
    programmes = registry()["periods"][period]["work_programmes"]
    return next((k for k in programmes if identifier.startswith(k + "-")), None)


class Sources:
    def __init__(self, db_path: Path, data_dir: Path, fetcher: Fetcher):
        self.db_path = db_path
        self.folder = data_dir / "sources"
        self.fetcher = fetcher

    def add(self, kind: str, data: bytes, url: str, title: str, period: str, origin: str) -> dict:
        if kind not in KINDS:
            raise ValueError(f"unknown source kind {kind}")
        is_pdf = data[:4] == b"%PDF"
        if not is_pdf and data[:2] != b"PK":
            raise SourceError("not_a_document", f"Not a PDF or DOCX document: {title}")
        sha = hashlib.sha256(data).hexdigest()
        self.folder.mkdir(parents=True, exist_ok=True)
        stored = self.folder / f"{sha}.{'pdf' if is_pdf else 'docx'}"
        stored.write_bytes(data)
        pages_path = self.folder / f"{sha}.pages.json"
        if not pages_path.exists():
            if is_pdf:
                try:
                    pages = read_pdf(data, with_spans=kind == "general_annexes")
                except ValueError as exc:
                    raise SourceError("unreadable", f"{title}: {exc}") from exc
            else:
                from .documents.extract import docx_text
                pages = [{"page": 1, "text": docx_text(data)}]
            if not any(p["text"].strip() for p in pages):
                raise SourceError("unreadable", f"{title}: no readable text")
            pages_path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
            (self.folder / f"{sha}.txt").write_text(
                "".join(f"\n[[page {p['page']}]]\n{p['text']}" for p in pages), encoding="utf-8")
        with db.connect(self.db_path) as con:
            con.execute("INSERT OR REPLACE INTO rule_sources VALUES (?,?,?,?,?,?,?,?,?)",
                        (sha, kind, url, title, period, len(data), db.now(), str(stored), origin))
        return self.get(sha, kind)

    def get(self, sha: str, kind: str | None = None) -> dict | None:
        with db.connect(self.db_path) as con:
            if kind:
                return db.row(con, "SELECT * FROM rule_sources WHERE sha256=? AND kind=?", (sha, kind))
            return db.row(con, "SELECT * FROM rule_sources WHERE sha256=?", (sha,))

    def cached(self, url: str) -> dict | None:
        with db.connect(self.db_path) as con:
            found = db.row(con, "SELECT * FROM rule_sources WHERE url=? ORDER BY retrieved_at DESC", (url,))
        return found if found and Path(found["stored_path"]).exists() else None

    def pages(self, sha: str) -> list[dict]:
        return json.loads((self.folder / f"{sha}.pages.json").read_text(encoding="utf-8"))

    def obtain(self, kind: str, url: str | None, key: str, title: str, period: str,
               refresh: bool = False) -> dict:
        """A document uploaded by the user for this key wins, then the cache, then a download."""
        uploaded = self.cached(f"upload:{kind}:{key}")
        if uploaded:
            return uploaded
        if not url:
            raise SourceError("no_address", f"No official address is known for the {title}. Upload it.")
        found = self.cached(url)
        if found and not refresh:
            return found
        try:
            data, _ = self.fetcher.get(url)
            return self.add(kind, data, url, title, period, "download")
        except SourceError:
            if found:
                return found
            raise

    def listing(self, shas: list[str]) -> list[dict]:
        out = []
        for sha in dict.fromkeys(shas):
            found = self.get(sha)
            if found:
                out.append({k: found[k] for k in
                            ("sha256", "kind", "url", "title", "period", "size", "retrieved_at", "origin")})
        return out
