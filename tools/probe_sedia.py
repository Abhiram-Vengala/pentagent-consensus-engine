"""Probe the EU Funding & Tenders Portal and record what it really returns.

Run from the repository root:   python tools/probe_sedia.py

It writes
    data/opportunities/raw/*.json        every response, unchanged
    data/opportunities/raw/report.txt    status codes, key paths, document links, downloads
    data/sources/raw/*                   documents that could be downloaded
    probe_output.zip                     all of the above, to attach in the chat

Nothing here is official documentation. The search request format comes from third-party
descriptions, and the per-topic JSON address is an unconfirmed guess. The point of this
script is to find out which of them work.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

TOPIC = "HORIZON-CL3-2026-02-CS-ECCC-01"
CALL = "HORIZON-CL3-2026-02-CS-ECCC"
HORIZON_PROGRAMME = "43108390"

SEARCH = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
TOPIC_JSON = ("https://ec.europa.eu/info/funding-tenders/opportunities/data/topicDetails/"
              f"{TOPIC.lower()}.json")
DOCS = "https://ec.europa.eu/info/funding-tenders/opportunities/docs/2021-2027/horizon"
KNOWN_DOCUMENTS = {  # addresses seen on official pages on 10 December 2026
    "general_annexes": f"{DOCS}/wp-call/2026-2027/wp-15-general-annexes_horizon-2026-2027_en.pdf",
    "work_programme": f"{DOCS}/wp-call/2026-2027/wp-6-civil-security-for-society_horizon-2026-2027_en.pdf",
    "application_form": f"{DOCS}/temp-form/af/af_he-ria-ia_en.pdf",
}
WANTED = {
    "topic ID": r"(^|\.)identifier$|topicIdentifier|\bccm2Id\b",
    "call ID": r"callIdentifier",
    "title": r"title",
    "action type": r"typesOfAction|typeOfAction|actionType",
    "status": r"status",
    "deadlines": r"deadline",
    "opening date": r"startDate|openingDate|plannedOpening",
    "budget": r"budget|contribution",
    "destination": r"destination",
    "cluster / programme": r"cluster|programme|focusArea|crossCuttingPriorit",
    "scope / outcomes": r"descriptionByte|description|scope|outcome",
    "conditions": r"condition",
    "document links": r"url|link|document|template|annex",
}
MAX_BYTES = 40 * 1024 * 1024
MAGIC = (b"%PDF", b"PK\x03\x04", b"{\\rtf", b"\xd0\xcf\x11\xe0")


def official(url: str) -> bool:
    """Only https addresses on europa.eu are ever downloaded."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == "europa.eu" or host.endswith(".europa.eu"))


class Probe:
    def __init__(self, client: httpx.Client, root: Path):
        self.client = client
        self.raw = root / "data" / "opportunities" / "raw"
        self.docs = root / "data" / "sources" / "raw"
        self.root = root
        self.lines: list[str] = []
        self.records: list[dict] = []   # result objects that mention the topic or call
        self.saved: list[Path] = []
        self.links: set[str] = set()
        self.paths: dict[str, str] = {}

    def say(self, text: str = "") -> None:
        self.lines.append(text)
        print(text)

    def save(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.saved.append(path)

    # ---- requests -------------------------------------------------------------

    def search(self, name: str, text: str, query: dict | None, page_size: int) -> list[dict]:
        files = {"languages": ("blob", json.dumps(["en"]), "application/json")}
        if query is not None:
            files["query"] = ("blob", json.dumps(query), "application/json")
        params = {"apiKey": "SEDIA", "text": text, "pageSize": str(page_size), "pageNumber": "1"}
        try:
            response = self.client.post(SEARCH, params=params, files=files)
        except httpx.HTTPError as exc:
            self.say(f"  {name}: UNREACHABLE ({type(exc).__name__}: {exc})")
            return []
        self.save(self.raw / f"{name}.json", response.content)
        try:
            data = response.json()
            results = data["results"]
        except (ValueError, KeyError, TypeError):
            self.say(f"  {name}: HTTP {response.status_code}, not the expected shape: "
                     f"{response.text[:200]!r}")
            return []
        self.say(f"  {name}: HTTP {response.status_code}, totalResults={data.get('totalResults')}, "
                 f"returned={len(results)}")
        return [r for r in results if isinstance(r, dict)]

    def run_searches(self) -> None:
        self.say("1. SEARCH SERVICE")
        grants = {"terms": {"type": ["1", "2"]}}
        horizon = {"terms": {"frameworkProgramme": [HORIZON_PROGRAMME]}}
        attempts = [
            ("topic_quoted", f'"{TOPIC}"', {"bool": {"must": [grants]}}, 20),
            ("topic_plain", TOPIC, None, 20),
            ("call_quoted", f'"{CALL}"', {"bool": {"must": [grants]}}, 50),
            ("call_filter", "***", {"bool": {"must": [grants, {"terms": {"callIdentifier": [CALL]}}]}}, 50),
            ("horizon_page", "***", {"bool": {"must": [grants, horizon]}}, 20),
        ]
        for name, text, query, size in attempts:
            results = self.search(name, text, query, size)
            for result in results:
                flat = json.dumps(result)
                if CALL.lower() in flat.lower():
                    self.records.append(result)
                self.walk(result, "result", collect_links=CALL.lower() in flat.lower())
            exact = sum(1 for r in results if TOPIC in json.dumps(r.get("metadata", {})))
            if results:
                self.say(f"      results whose metadata contains the topic ID: {exact}")

    def run_topic_json(self) -> None:
        self.say("\n2. PER-TOPIC JSON (unconfirmed address)")
        try:
            response = self.client.get(TOPIC_JSON, params={"lang": "en"})
        except httpx.HTTPError as exc:
            self.say(f"  UNREACHABLE ({type(exc).__name__}: {exc})")
            return
        self.say(f"  HTTP {response.status_code}, {response.headers.get('content-type')}, "
                 f"{len(response.content)} bytes")
        self.save(self.raw / "topic_details.json", response.content)
        try:
            data = response.json()
        except ValueError:
            self.say("  not JSON")
            return
        self.walk(data, "topicJson", collect_links=True)

    # ---- reading the responses ------------------------------------------------

    def walk(self, value, path: str, collect_links: bool, depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(value, dict):
            for key, child in value.items():
                self.walk(child, f"{path}.{key}", collect_links, depth + 1)
        elif isinstance(value, list):
            for child in value[:50]:
                self.walk(child, f"{path}[]", collect_links, depth + 1)
        else:
            text = "" if value is None else str(value)
            if text and path not in self.paths:
                self.paths[path] = " ".join(text.split())[:120]
            if isinstance(value, str):
                if value.lstrip()[:1] in "[{":  # JSON packed into a string, e.g. a budget table
                    try:
                        self.walk(json.loads(value), f"{path}(json)", collect_links, depth + 1)
                    except ValueError:
                        pass
                if collect_links:
                    self.find_links(value)

    def find_links(self, text: str) -> None:
        found = re.findall(r"""href\s*=\s*["']([^"']+)["']""", text)
        found += re.findall(r"""https?://[^\s"'<>\\)]+""", text)
        for link in found:
            link = urljoin("https://ec.europa.eu/", html.unescape(link.strip()).rstrip(".,;"))
            if link.startswith("http"):
                self.links.add(link)

    def report_fields(self) -> None:
        self.say("\n3. KEY PATHS SEEN (first example value)")
        for path in sorted(self.paths):
            self.say(f"  {path} = {self.paths[path]}")
        self.say("\n4. WHICH PATHS LOOK LIKE EACH FIELD")
        for name, pattern in WANTED.items():
            hits = [p for p in sorted(self.paths) if re.search(pattern, p, re.I)]
            self.say(f"  {name}: {', '.join(hits[:12]) if hits else 'NOT FOUND'}")

    # ---- documents ------------------------------------------------------------

    def download(self, label: str, url: str) -> None:
        if not official(url):
            self.say(f"  {label}: skipped, not an https europa.eu address: {url}")
            return
        try:
            with self.client.stream("GET", url) as response:
                if not official(str(response.url)):
                    self.say(f"  {label}: redirected off europa.eu, skipped")
                    return
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        self.say(f"  {label}: larger than {MAX_BYTES} bytes, skipped")
                        return
                status, ctype = response.status_code, response.headers.get("content-type")
        except httpx.HTTPError as exc:
            self.say(f"  {label}: UNREACHABLE ({type(exc).__name__}: {exc})\n      {url}")
            return
        is_document = bytes(body[:4]).startswith(MAGIC)
        self.say(f"  {label}: HTTP {status}, {ctype}, {len(body)} bytes, "
                 f"{'document' if is_document else 'NOT a document'}\n      {url}")
        if status == 200 and is_document:
            name = unquote(urlsplit(url).path.rsplit("/", 1)[-1]) or "document"
            name = re.sub(r"[^A-Za-z0-9._-]", "_", name)[-100:]
            self.save(self.docs / name, bytes(body))
            self.say(f"      saved as {name}, sha256 {hashlib.sha256(body).hexdigest()}")

    def run_downloads(self) -> None:
        self.say("\n5. LINKS FOUND IN THE TOPIC AND CALL RECORDS")
        for link in sorted(self.links):
            self.say(f"  {link}")
        if not self.links:
            self.say("  none")
        self.say("\n6. DOWNLOADS")
        done = set()
        wanted = re.compile(r"temp-form|general-annexes|wp-call|\.(pdf|docx?|rtf)(\?|$)", re.I)
        for link in sorted(self.links):
            if wanted.search(link) and len(done) < 25:
                done.add(link)
                self.download("from portal data", link)
        for kind, url in KNOWN_DOCUMENTS.items():
            if url not in done:
                self.download(f"known address, {kind}", url)
        if not any(re.search(r"temp-form/ef|evaluation[-_]?form|/ef_", u, re.I) for u in done):
            self.say("  evaluation_form: no link found in the portal data")

    # ---- output ---------------------------------------------------------------

    def run(self) -> Path:
        self.say(f"CASI portal probe, {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
        self.say(f"topic {TOPIC}, call {CALL}\n")
        for step in (self.run_searches, self.run_topic_json, self.report_fields, self.run_downloads):
            try:
                step()
            except Exception as exc:  # one broken step must not lose the rest of the evidence
                self.say(f"  STEP FAILED {step.__name__}: {type(exc).__name__}: {exc}")
        report = self.raw / "report.txt"
        self.save(report, ("\n".join(self.lines) + "\n").encode("utf-8"))
        archive = self.root / "probe_output.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in dict.fromkeys(self.saved):
                zf.write(path, path.relative_to(self.root).as_posix())
        return archive


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    root = Path(__file__).resolve().parents[1]
    headers = {"User-Agent": "CASI-probe/1.0 (development)", "Accept": "*/*"}
    with httpx.Client(timeout=90, follow_redirects=True, headers=headers) as client:
        archive = Probe(client, root).run()
    size = archive.stat().st_size / 1024 / 1024
    print(f"\nDONE. Attach this file in the chat: {archive}  ({size:.1f} MB)")


if __name__ == "__main__":
    main()
