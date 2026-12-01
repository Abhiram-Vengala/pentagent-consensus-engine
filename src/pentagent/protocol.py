"""Protocol bundle loader. The engine takes a protocol as input; it never hard-codes dimensions."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from pentagent.schemas import canonical_json, sha256_text

HOME = Path(__file__).resolve().parents[2]


class Dimension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    group: str
    name: str
    question: str


class Scale(BaseModel):
    min: int
    max: int


class Statistics(BaseModel):
    sd_ddof: int
    cv_consensus_max: float
    cv_high_confidence_max: float
    score_spread_max_points: float


class TriggerRules(BaseModel):
    max_review_cycles: int
    outlier_z: float
    outlier_points_from_median: float
    minority_z: float
    minority_pct: float
    recommendation_rank_gap: int


class StageB(BaseModel):
    pcs_below_normalised: float
    cv_above: float


class Protocol(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_id: str
    protocol_version: str
    domain: str
    evaluation_objective: str
    scale: Scale
    normalised_scale_factor: float
    statistics: Statistics
    triggers: TriggerRules
    stage_b_context_reveal: StageB
    recommendations: list[str]
    dimensions: list[Dimension]

    @model_validator(mode="after")
    def _check(self) -> "Protocol":
        ids = [d.id for d in self.dimensions]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate dimension ids")
        if self.statistics.sd_ddof not in (0, 1):
            raise ValueError("sd_ddof must be 0 or 1")
        if len(set(self.recommendations)) != len(self.recommendations):
            raise ValueError("duplicate recommendation labels")
        return self

    @property
    def dimension_ids(self) -> list[str]:
        return [d.id for d in self.dimensions]

    def rank(self, recommendation: str) -> int:
        return self.recommendations.index(recommendation)

    def sha256(self) -> str:
        return sha256_text(canonical_json(self.model_dump()))


def load_protocol(path: str | Path) -> Protocol:
    p = Path(path)
    if not p.is_absolute() and not p.exists():
        p = HOME / "protocols" / (p.name if p.suffix in (".yaml", ".yml") else p.name + ".yaml")
    return Protocol.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
