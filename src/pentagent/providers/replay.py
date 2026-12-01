"""Replay provider: serves responses recorded in a sealed run's calls/ folder. Zero API calls."""
from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path

from pentagent.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError
from pentagent.schemas import canonical_json, sha256_text


def request_key(req: LLMRequest) -> str:
    return sha256_text(canonical_json([req.system, req.user, req.schema_name]))


class ReplayProvider(LLMProvider):
    name = "replay"

    def __init__(self, run_dir: Path, evaluator_id: str):
        self.evaluator_id = evaluator_id
        self.queue: dict[str, deque] = defaultdict(deque)
        for f in sorted((Path(run_dir) / "calls").glob("*.json")):
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec["meta"]["evaluator_id"] == evaluator_id:
                self.queue[rec["request_key"]].append(rec)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        q = self.queue.get(request_key(req))
        if not q:
            raise ProviderError("replay_miss", "no recorded response for this request", retryable=False)
        rec = q.popleft()
        if rec.get("error_kind"):
            raise ProviderError(rec["error_kind"], rec.get("error", ""), retryable=bool(rec.get("retryable")))
        r = rec["response"]
        return LLMResponse(**r)
