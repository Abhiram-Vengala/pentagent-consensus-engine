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
RULES_FILE = FOLDER / "pathfinder-open-2027-stage1.yaml"
STAGE = "stage1"


def rules() -> dict:
    return yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))


def rules_sha256(data: dict | None = None) -> str:
    text = json.dumps(data or rules(), sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_eic(identifier: str) -> bool:
    return match_key(identifier or "").startswith("HORIZONEIC")


def is_supported(identifier: str) -> bool:
    data = rules()
    return match_key(identifier or "") in {match_key(i) for i in [data["topic_id"], *data["unverified_aliases"]]}


def unsupported(identifier: str, what: str = "") -> ApiError:
    return ApiError(422, "unsupported_call",
                    f"{what or identifier.upper() + ' is not supported yet.'} Only the first stage of EIC "
                    "Pathfinder Open 2027 can be assessed, and EIC proposals are never scored with other rules.")


def opportunity(identifier: str) -> Opportunity:
    if not is_supported(identifier):
        raise unsupported(identifier)
    data = rules()
    source = data["source"]
    item = Opportunity(
        programme=data["programme"], cluster="European Innovation Council", call_id=data["topic_id"],
        call_title=data["call_title"], topic_id=data["topic_id"], title=data["title"],
        action_type="",  # deliberately empty: an action type would select Horizon templates and rules
        opening_date="", deadlines=[data["deadline_date"]], two_stage=True,
        documents=[Document(kind="work_programme", title=source["title"], url=source["url"])],
        source=source["title"], source_url=source["url"], fetched_at=source["checked_on"])
    return item.seal().with_status()
