"""Provider interface. One adapter per vendor; provider/model are config, not code."""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """kind: rate_limit | timeout | http | refusal | truncated | auth | bad_response"""

    def __init__(self, kind: str, message: str, retryable: bool = False):
        super().__init__(f"{kind}: {message}")
        self.kind = kind
        self.message = message
        self.retryable = retryable


@dataclass
class LLMRequest:
    system: str
    user: str
    schema_name: str
    schema: dict
    max_tokens: int = 8000
    temperature: float | None = None
    seed: int | None = None
    # Side-channel used ONLY by the fake/test provider. Real adapters ignore it.
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    text: str
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    resolved_model: str | None = None
    endpoint: str | None = None
    latency_s: float | None = None


class LLMProvider(abc.ABC):
    name: str = "base"

    @abc.abstractmethod
    async def complete(self, req: LLMRequest) -> LLMResponse: ...


def estimate_tokens(text: str) -> int:
    """Rough estimate (~4 chars/token) used only for client-side rate limiting."""
    return max(1, len(text) // 4)
