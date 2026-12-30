"""Which EIC calls are supported, their rules, and the guard that keeps them away from Horizon rules.

Every identifier that starts with HORIZON-EIC belongs here. It is either one of the supported calls or it
is refused. Nothing here falls back to another programme's rules.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from ..errors import ApiError
from ..opportunities.identifiers import match_key
from ..opportunities.model import Document, Opportunity

FOLDER = Path(__file__).resolve().parents[2] / "data" / "programmes" / "eic"
SUPPORTED = "Only EIC Pathfinder Open 2025, 2026 and the first stage of 2027 can be assessed"


def all_rules() -> list[dict]:
    """One reviewed file for each supported call, oldest first."""
    found = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in FOLDER.glob("pathfinder-open-*.yaml")]
    return sorted(found, key=lambda d: d["wp_year"])


def _find(identifier: str) -> dict | None:
    wanted = match_key(identifier or "")
    for data in all_rules():
        if wanted in {match_key(i) for i in [data["topic_id"], *data["unverified_aliases"]]}:
            return data
    return None


def rules(identifier: str) -> dict:
    """The rules of one call. Refuses a call that has none."""
    data = _find(identifier)
    if data is None:
        raise unsupported(identifier)
    return data


def protocol_id(data: dict) -> str:
    return f"eic-pathfinder-open-{data['wp_year']}-{data['stage']}-v{data['rules_version']}"


def rules_for_protocol(identifier: str) -> dict:
    for data in all_rules():
        if protocol_id(data) == identifier:
            return data
    raise ApiError(409, "unsupported_call", f"No reviewed EIC rules for {identifier}. {SUPPORTED}.")


def needs(data: dict) -> dict:
    """What the call asks for besides the proposal."""
    return {"letters": data.get("letters_of_commitment", True),
            "budget_table": data.get("budget_table_required", False)}


def rules_sha256(data: dict) -> str:
    text = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_eic(identifier: str) -> bool:
    return match_key(identifier or "").startswith("HORIZONEIC")


def is_supported(identifier: str) -> bool:
    return _find(identifier) is not None


def unsupported(identifier: str, what: str = "") -> ApiError:
    return ApiError(422, "unsupported_call",
                    f"{what or identifier.upper() + ' is not supported yet.'} {SUPPORTED}, and EIC proposals "
                    "are never scored with other rules.")


def opportunity(identifier: str) -> Opportunity:
    data = rules(identifier)
    source = data["source"]
    item = Opportunity(
        programme=data["programme"], cluster="European Innovation Council", call_id=data["topic_id"],
        call_title=data["call_title"], topic_id=data["topic_id"], title=data["title"],
        action_type="",  # deliberately empty: an action type would select Horizon templates and rules
        opening_date="", deadlines=[data["deadline_date"]], two_stage=data["stage"] == "stage1",
        documents=[Document(kind="work_programme", title=source["title"], url=source["url"])],
        source=source["title"], source_url=source["url"], fetched_at=source["checked_on"])
    return item.seal().with_status()
