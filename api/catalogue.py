"""Load and validate the hand-written sample catalogue."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from . import engine
from .errors import ApiError

CATALOGUE_PATH = Path(__file__).with_name("catalogue.json")


class Catalogue:
    def __init__(self, path: Path = CATALOGUE_PATH):
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.frameworks: dict[str, dict] = {}
        for call in self.data["calls"]:
            if call.get("status") != "available":
                continue
            try:
                protocol = engine.load_protocol(call["protocol_id"])
            except Exception as exc:
                raise RuntimeError(
                    f"Catalogue call '{call['call_id']}' needs protocol "
                    f"'{call.get('protocol_id')}', which could not be loaded: {exc}") from exc
            self.frameworks[call["protocol_id"]] = engine.framework_summary(protocol)

    def public(self) -> dict:
        data = copy.deepcopy(self.data)
        for call in data["calls"]:
            if call.get("status") == "available":
                call["framework"] = self.frameworks[call["protocol_id"]]
        return data

    def call(self, call_id: str) -> dict:
        found = next((c for c in self.data["calls"] if c["call_id"] == call_id), None)
        if found is None:
            raise ApiError(400, "unknown_call", f"Unknown call '{call_id}'.")
        return found

    def selection(self, call_id: str, topic_id: str, destination_id: str) -> dict:
        call = self.call(call_id)
        if call.get("status") != "available":
            raise ApiError(400, "call_not_available", f"Call '{call_id}' is planned, not available yet.")
        if topic_id not in {t["topic_id"] for t in call["topics"]}:
            raise ApiError(400, "unknown_topic", f"Unknown topic '{topic_id}' for this call.")
        if destination_id not in {d["destination_id"] for d in call["destinations"]}:
            raise ApiError(400, "unknown_destination",
                           f"Unknown destination '{destination_id}' for this call.")
        return call

    def titles(self, call_id: str, topic_id: str, destination_id: str) -> dict:
        call = next((c for c in self.data["calls"] if c["call_id"] == call_id), {})
        topic = next((t for t in call.get("topics", []) if t["topic_id"] == topic_id), {})
        dest = next((d for d in call.get("destinations", [])
                     if d["destination_id"] == destination_id), {})
        return {"call": call.get("title", call_id), "topic": topic.get("title", topic_id),
                "destination": dest.get("title", destination_id)}
