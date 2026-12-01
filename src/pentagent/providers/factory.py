from __future__ import annotations

from pentagent.config import EvaluatorConfig
from pentagent.providers.base import LLMProvider
from pentagent.providers.fake import FakeProvider
from pentagent.providers.gemini import GeminiProvider
from pentagent.providers.openai_compat import OpenAICompatProvider


def build_provider(cfg: EvaluatorConfig) -> LLMProvider:
    if cfg.provider == "fake":
        return FakeProvider(cfg)
    if cfg.provider == "gemini":
        return GeminiProvider(cfg)
    if cfg.provider == "openai_compat":
        return OpenAICompatProvider(cfg)
    raise ValueError(f"unknown provider '{cfg.provider}' for {cfg.id}")
