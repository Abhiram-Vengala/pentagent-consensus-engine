"""Deterministic consensus statistics. Never delegated to an LLM (CASI RFC step 6)."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from pentagent.schemas import StatBlock


def mean(xs: Sequence[float]) -> float:
    return float(np.mean(xs))


def sd(xs: Sequence[float], ddof: int = 1) -> float:
    if len(xs) - ddof <= 0:
        return 0.0
    return float(np.std(xs, ddof=ddof))


def cv(xs: Sequence[float], ddof: int = 1) -> float | None:
    """sigma / mean as a decimal (0.08 = 8%). None if the mean is not positive."""
    m = mean(xs)
    if m <= 0:
        return None
    return sd(xs, ddof) / m


def pcs(mean_score: float, cv_value: float) -> float:
    """PCS = mean * (1 - CV), CV used as a decimal (RFC 2.5)."""
    return mean_score * (1.0 - cv_value)


def pci(cv_value: float) -> float:
    """PCI = 100 * (1 - CV) (RFC 6.3.6)."""
    return 100.0 * (1.0 - cv_value)


def dci(cv_value: float) -> float:
    """Dimension Consensus Index = (1 - CV) * 100 (RFC 6.3.4)."""
    return (1.0 - cv_value) * 100.0


def dci_label(value: float) -> str:
    if value >= 90:
        return "Very Strong Consensus"
    if value >= 75:
        return "Strong Consensus"
    if value >= 60:
        return "Moderate Consensus"
    if value >= 40:
        return "Weak Consensus"
    return "Significant Disagreement"


def pci_rating(value: float) -> str:
    if value >= 90:
        return "Very High"
    if value >= 80:
        return "High"
    if value >= 70:
        return "Moderate"
    return "Low"


def confidence_level(cv_value: float, high_max: float = 0.05, consensus_max: float = 0.10) -> str:
    if cv_value <= high_max:
        return "High"
    if cv_value <= consensus_max:
        return "Medium"
    return "Low"


def zscores(xs: Sequence[float], ddof: int = 1) -> list[float]:
    s = sd(xs, ddof)
    m = mean(xs)
    if s == 0:
        return [0.0 for _ in xs]
    return [(x - m) / s for x in xs]


def median(xs: Sequence[float]) -> float:
    return float(np.median(xs))


def stat_block(xs: Sequence[float], ddof: int = 1) -> StatBlock:
    c = cv(xs, ddof)
    d = dci(c) if c is not None else None
    return StatBlock(
        n=len(xs),
        mean=mean(xs),
        sd=sd(xs, ddof),
        cv=c,
        minimum=float(min(xs)),
        maximum=float(max(xs)),
        range=float(max(xs) - min(xs)),
        dci=d,
        dci_label=dci_label(d) if d is not None else None,
    )


def icc_two_way(matrix: Sequence[Sequence[float]]) -> dict[str, float] | None:
    """Two-way ICC (McGraw & Wong) for a complete targets x raters matrix.

    Returns ICC(C,1), ICC(A,1), ICC(C,k), ICC(A,k) (consistency/absolute, single/average).
    None if undefined (fewer than 2 targets/raters or zero variance).
    """
    x = np.asarray(matrix, dtype=float)
    if x.ndim != 2:
        return None
    n, k = x.shape
    if n < 2 or k < 2:
        return None
    grand = x.mean()
    ssr = k * float(((x.mean(axis=1) - grand) ** 2).sum())
    ssc = n * float(((x.mean(axis=0) - grand) ** 2).sum())
    sst = float(((x - grand) ** 2).sum())
    sse = sst - ssr - ssc
    msr = ssr / (n - 1)
    msc = ssc / (k - 1)
    mse = sse / ((n - 1) * (k - 1))
    if msr == 0 and mse == 0:
        return None
    out = {
        "ICC(C,1)": (msr - mse) / (msr + (k - 1) * mse),
        "ICC(A,1)": (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n),
        "ICC(C,k)": (msr - mse) / msr if msr else math.nan,
        "ICC(A,k)": (msr - mse) / (msr + (msc - mse) / n),
    }
    return {name: float(v) for name, v in out.items()}


def icc_label(value: float) -> str:
    if value >= 0.90:
        return "Excellent Reliability"
    if value >= 0.75:
        return "Good Reliability"
    if value >= 0.50:
        return "Moderate Reliability"
    return "Poor Reliability"
