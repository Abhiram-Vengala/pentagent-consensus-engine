"""EU Funding & Tenders search service.

NOT VERIFIED AGAINST LIVE OUTPUT. The request format comes from third-party descriptions. Field
names are read defensively: a field that is absent stays empty. Run tools/probe_sedia.py to see
what the service really returns, and adjust the names below.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime

import httpx

from ..net import Fetcher, SourceError, official
from .identifiers import match_key
from .model import Document, Opportunity

SEARCH_URL = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
PAGE_URL = "https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities/topic-details/"
STATUS = {"31094501": "Forthcoming", "31094502": "Open", "31094503": "Closed"}


def _first(metadata: dict, *names: str) -> str:
    for name in names:
        value = metadata.get(name)
        if isinstance(value, list):
            value = value[0] if value else None
        if value not in (None, ""):
            return str(value)
    return ""


def _plain(markup: str) -> str:
    text = re.sub(r"(?i)<(br|/p|/li|/h\d|/div|/tr)\s*/?>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def _iso(value: str) -> str:
    try:
        return datetime.fromisoformat(value[:10]).date().isoformat()
    except ValueError:
        return ""


def _action(value: str) -> str:
    for code, words in (("COFUND", "cofund"), ("PCP", "pre-commercial"), ("PPI", "public procurement"),
                        ("CSA", "coordination and support"), ("RIA", "research and innovation"),
                        ("IA", "innovation action")):
        if words in value.lower().replace("co-fund", "cofund") or value.upper().endswith(f"-{code}"):
            return code
    return ""


def to_opportunity(result: dict) -> Opportunity | None:
    meta = result.get("metadata")
    if not isinstance(meta, dict):
        return None
    ident = _first(meta, "identifier", "topicIdentifier").upper()
    if not ident:
        return None
    if ident.startswith("HORIZON-EIC"):
        return None  # EIC calls come only from api/programmes, never from a portal record with an action type
    description = _first(meta, "descriptionByte", "description")
    conditions = _plain(_first(meta, "topicConditions"))
    links = re.findall(r"""href\s*=\s*["'](https://[^"']+)["']""",
                       _first(meta, "topicConditions") + description)
    documents = [Document(kind="application_form" if "/temp-form/af/" in u else "other",
                          title=u.rsplit("/", 1)[-1], url=u) for u in dict.fromkeys(links) if official(u)]
    scope = _plain(description)
    outcome = re.search(r"Expected Outcome\s*:?(.*?)(?=^Scope\b)", scope, re.S | re.M | re.I)
    deadlines = meta.get("deadlineDate") or []
    deadlines = deadlines if isinstance(deadlines, list) else [deadlines]
    return Opportunity(
        topic_id=ident, title=_first(meta, "title") or str(result.get("summary") or ""),
        call_id=_first(meta, "callIdentifier").upper(), call_title=_first(meta, "callTitle"),
        destination=_first(meta, "destinationDescription", "destinationDetails", "destination"),
        action_type=_action(_first(meta, "typesOfAction", "typeOfAction")),
        status=STATUS.get(_first(meta, "status"), ""), opening_date=_iso(_first(meta, "startDate")),
        deadlines=sorted({d for d in (_iso(str(v)) for v in deadlines) if d}),
        two_stage=bool(re.search(r"two[- ]stage", conditions + _first(meta, "deadlineModel"), re.I)),
        lump_sum=bool(re.search(r"lump[- ]sum", conditions + scope, re.I)),
        scope_text=scope[outcome.end():].strip() if outcome else scope,
        expected_outcomes_text=outcome.group(1).strip() if outcome else "",
        conditions_text=conditions, topic_text=f"{scope}\n{conditions}", documents=documents,
        source="EU portal search service (field mapping not yet verified)", source_url=PAGE_URL + ident,
    )


def search(fetcher: Fetcher, identifier: str) -> list[Opportunity]:
    """Records whose topic ID or call ID matches. Raises SourceError when the service cannot answer."""
    if fetcher.offline:
        raise SourceError("offline", "Offline mode: the portal was not asked.")
    query = {"bool": {"must": [{"terms": {"type": ["1", "2"]}}]}}
    files = {"query": ("blob", json.dumps(query), "application/json"),
             "languages": ("blob", '["en"]', "application/json")}
    params = {"apiKey": "SEDIA", "text": f'"{identifier}"', "pageSize": "50", "pageNumber": "1"}
    try:
        with fetcher.client() as client:
            response = client.post(SEARCH_URL, params=params, files=files)
        response.raise_for_status()
        results = response.json()["results"]
        found = [to_opportunity(r) for r in results if isinstance(r, dict)]
    except httpx.HTTPError as exc:
        raise SourceError("unreachable", f"The portal search service did not answer ({type(exc).__name__}).") from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise SourceError("unreachable", "The portal search service answered in an unexpected shape.") from exc
    key = match_key(identifier)
    unique: dict[str, Opportunity] = {}
    for item in found:
        if item and key in (match_key(item.topic_id), match_key(item.call_id)):
            unique.setdefault(item.topic_id, item)
    return list(unique.values())
