"""Saving and reading a plan: the plan itself, the user's status and note per item, and carry-over."""
from __future__ import annotations

import json
import logging

from .. import db
from ..compare import compare
from ..errors import ApiError, not_found
from . import build, carry

STATUSES = ("open", "done", "skipped")
NOTE_LIMIT = 500


log = logging.getLogger("casi.improve")


def _items(plan: dict) -> list[dict]:
    return [i for s in plan["steps"] for i in s["items"]]


def _previous_run(service, run: dict) -> dict | None:
    """The latest finished run of an earlier version of the same proposal."""
    with service.connect() as con:
        version = db.row(con, "SELECT proposal_id, version FROM proposal_versions WHERE id=?", (run["version_id"],))
        return db.row(
            con, "SELECT r.*, v.version AS version_no FROM runs r JOIN proposal_versions v ON v.id=r.version_id "
                 "WHERE v.proposal_id=? AND v.version<? AND r.status='VALID' "
                 "ORDER BY v.version DESC, r.started_at DESC, r.rowid DESC LIMIT 1",
            (version["proposal_id"], version["version"]))


def _statuses(service, run_id: str) -> dict[str, dict]:
    with service.connect() as con:
        return {r["item_id"]: {"status": r["status"], "note": r["note"]}
                for r in db.rows(con, "SELECT * FROM improve_items WHERE run_id=?", (run_id,))}


def _suggestions(service, run_id: str) -> dict[str, dict]:
    with service.connect() as con:
        return {r["item_id"]: json.loads(r["suggestion_json"])
                for r in db.rows(con, "SELECT * FROM improve_suggestions WHERE run_id=?", (run_id,))}


def _change_block(service, run: dict, previous: dict, plan: dict, fair_notes: tuple[bool, list[str]],
                  gone: list[dict], compared: dict | None) -> dict:
    block = {"previous_run_id": previous["id"], "previous_version": previous["version_no"],
             "comparable": fair_notes[0], "notes": fair_notes[1], "fixed": gone,
             "counts": {"fixed": sum(g["label"] == "fixed" for g in gone),
                        "needs_review": sum(g["label"] == "needs_review" for g in gone),
                        "still_open": sum(i["change"] == "still_open" for i in _items(plan)),
                        "new": sum(i["change"] == "new" for i in _items(plan))},
             "score_changes": [], "total_delta": None}
    if compared:
        block["score_changes"] = [{"name": c["name"], "before": c["median_a"], "after": c["median_b"],
                                   "delta": c["delta"], "threshold": c.get("threshold")} for c in compared["criteria"]]
        block["total_delta"] = compared["total_delta"]
    return block


def get_plan(service, run_id: str) -> dict:
    """Build the plan on the first call and keep it; later calls read it back with the user's progress."""
    with service.connect() as con:
        saved = db.row(con, "SELECT plan_json FROM improve_plans WHERE run_id=?", (run_id,))
    if saved:
        if service.run_row(run_id)["status"] != "VALID":
            build.assemble(service, run_id)  # raises the plain 409
        plan = json.loads(saved["plan_json"])
    else:
        data = build.assemble(service, run_id)
        plan = build.build_plan(data)
        previous = _previous_run(service, data["run"])
        initial: dict[str, dict] = {}
        if previous:
            old = get_plan(service, previous["id"])
            try:
                compared = compare(service, previous["id"], run_id)
            except (ApiError, OSError, ValueError, KeyError) as exc:
                log.info("scores of runs %s and %s could not be compared: %s", previous["id"], run_id, type(exc).__name__)
                compared = None
            fair = carry.comparable(previous, data["run"], compared)
            old_status = _statuses(service, previous["id"])
            gone = carry.carry(old, old_status, plan, fair=fair[0])
            plan["change"] = _change_block(service, data["run"], previous, plan, fair, gone, compared)
            for item in _items(plan):
                carried = item.pop("carried", None)
                if carried and (carried["status"] != "open" or carried.get("note")):
                    initial[item["id"]] = carried
        with service.connect() as con:
            con.execute("INSERT OR REPLACE INTO improve_plans VALUES (?,?,?,?)",
                        (run_id, data["version"]["proposal_id"], json.dumps(plan, ensure_ascii=False), plan["built_at"]))
            for item_id, state in initial.items():
                con.execute("INSERT OR REPLACE INTO improve_items VALUES (?,?,?,?,?)",
                            (run_id, item_id, state["status"], state.get("note"), db.now()))
    return with_progress(service, run_id, plan)


def with_progress(service, run_id: str, plan: dict) -> dict:
    states, suggestions = _statuses(service, run_id), _suggestions(service, run_id)
    for item in _items(plan):
        state = states.get(item["id"]) or {}
        item["status"], item["note"] = state.get("status", "open"), state.get("note") or ""
        item["suggestion"] = suggestions.get(item["id"])
    items = _items(plan)
    plan["summary"] = {"items": len(items), "open": sum(i["status"] == "open" for i in items),
                       "done": sum(i["status"] == "done" for i in items),
                       "skipped": sum(i["status"] == "skipped" for i in items),
                       "high_open": sum(i["status"] == "open" and i["priority"] == "high" for i in items)}
    return plan


def set_item(service, run_id: str, item_id: str, status: str, note: str | None) -> dict:
    if status not in STATUSES:
        raise ApiError(400, "invalid_status", "status must be open, done or skipped.")
    plan = get_plan(service, run_id)
    if item_id not in {i["id"] for i in _items(plan)}:
        raise not_found("improvement item", item_id)
    note = " ".join((note or "").split())[:NOTE_LIMIT]
    with service.connect() as con:
        con.execute("INSERT OR REPLACE INTO improve_items VALUES (?,?,?,?,?)",
                    (run_id, item_id, status, note or None, db.now()))
    return next(i for i in _items(with_progress(service, run_id, plan)) if i["id"] == item_id)


def save_suggestion(service, run_id: str, item_id: str, suggestion: dict) -> None:
    with service.connect() as con:
        con.execute("INSERT OR REPLACE INTO improve_suggestions VALUES (?,?,?,?)",
                    (run_id, item_id, json.dumps(suggestion, ensure_ascii=False), db.now()))
