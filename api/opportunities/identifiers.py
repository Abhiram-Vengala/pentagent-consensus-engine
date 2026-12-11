"""Read what a user pasted: a topic ID, a call ID or a portal link. Pure functions, no network.

The shape of an identifier does NOT say whether it is a call or a topic: ``HORIZON-CL3-2026-01``
is a call, while ``HORIZON-CL3-2026-02-CS-ECCC-01`` is a topic, and both end in two digits.
So ``kind_hint`` is only set when a portal link says which one it is. Otherwise the resolver
has to look the identifier up and let the data decide.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit

PORTAL_HOSTS = ("ec.europa.eu", "www.ec.europa.eu")
MAX_INPUT = 2000

_ID = re.compile(r"[A-Z][A-Z0-9]*(?:[-_][A-Z0-9.]+)+")
_YEAR = re.compile(r"(?<![0-9])20[2-3][0-9](?![0-9])")
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")


@dataclass(frozen=True)
class ParsedInput:
    identifier: str            # upper case, as given
    kind_hint: str | None      # "topic", "call" or None (unknown until looked up)
    variants: tuple[str, ...]  # the identifier first, then other spellings worth trying


def match_key(identifier: str) -> str:
    """Key for comparing identifiers that differ only in hyphens or case (...ECCC01 vs ...ECCC-01)."""
    return re.sub(r"[-\s]", "", identifier.translate(_DASHES)).upper()


def _clean_id(text: str) -> str | None:
    candidate = text.strip().strip("\"'<>()[]{}.,;:").translate(_DASHES)
    candidate = re.sub(r"\s*-\s*", "-", candidate).upper()  # a PDF line break next to a hyphen
    if len(candidate) > 100 or not _ID.fullmatch(candidate) or not _YEAR.search(candidate):
        return None
    return candidate


def _variants(identifier: str) -> tuple[str, ...]:
    out = [identifier]
    hyphenated = re.sub(r"(?<=-)([A-Z]{2,})([0-9]{2})$", r"\1-\2", identifier)
    if hyphenated != identifier:
        out.append(hyphenated)
    return tuple(out)


def _from_url(text: str) -> tuple[str, str] | None:
    url = text if "://" in text else f"https://{text}"
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if host not in PORTAL_HOSTS:
        return None
    segments = [unquote(s) for s in parts.path.split("/") if s]
    for marker in ("topic-details", "competitive-calls-cs"):
        if marker in segments[:-1]:
            found = segments[segments.index(marker) + 1]
            return (found, "topic") if marker == "topic-details" else None
    # a topic page also carries callIdentifier sometimes, so the path is checked first
    query = {k.lower(): v for k, v in parse_qs(parts.query).items()}
    if query.get("callidentifier"):
        return query["callidentifier"][0], "call"
    return None


def parse_input(text: str) -> ParsedInput | None:
    """Return the identifier the user meant, or None when the input is not one."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or len(text) > MAX_INPUT:
        return None
    hint = None
    if "/" in text:
        found = _from_url(text)
        if found is None:
            return None
        text, hint = found
    identifier = _clean_id(text)
    if identifier is None:
        return None
    return ParsedInput(identifier, hint, _variants(identifier))
