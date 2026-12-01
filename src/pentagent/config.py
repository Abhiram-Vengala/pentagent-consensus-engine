"""Run profiles: which models play LLM1..LLM5. dev-free vs prod is a *config* difference."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from pentagent.protocol import HOME


class EvaluatorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    provider: str  # fake | gemini | openai_compat | replay
    model: str
    api_key_env: str | None = None
    base_url: str | None = None
    temperature: float | None = None  # None = omit and use provider default (recorded as such)
    seed: int | None = None
    max_tokens: int = 8000
    rpm: int | None = None
    tpm: int | None = None
    timeout_s: float = 120.0
    options: dict[str, Any] = Field(default_factory=dict)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str
    is_development: bool
    chair: str
    max_provider_retries: int = 3
    max_repairs: int = 2
    backoff_base_s: float = 2.0
    evaluators: list[EvaluatorConfig]

    @model_validator(mode="after")
    def _check(self) -> "Profile":
        ids = [e.id for e in self.evaluators]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evaluator ids")
        if len(ids) != 5:
            raise ValueError(f"Pentagent requires exactly 5 evaluators, got {len(ids)}")
        if self.chair not in ids:
            raise ValueError("chair must be one of the evaluators")
        return self

    def evaluator(self, eid: str) -> EvaluatorConfig:
        return next(e for e in self.evaluators if e.id == eid)


def load_profile(path: str | Path) -> Profile:
    p = Path(path)
    if not p.exists():
        p = HOME / "profiles" / (p.name if p.suffix in (".yaml", ".yml") else p.name + ".yaml")
    return Profile.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
