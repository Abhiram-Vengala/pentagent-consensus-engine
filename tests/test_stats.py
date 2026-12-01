import math

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from pentagent.consensus import stats

SCORES = st.lists(st.floats(1, 10, allow_nan=False), min_size=5, max_size=5)


def test_cv_depends_on_ddof_as_documented():
    xs = [8, 8, 7, 5, 8]
    assert stats.cv(xs, 0) == pytest.approx(0.1618, abs=1e-3)
    assert stats.cv(xs, 1) == pytest.approx(0.1809, abs=1e-3)


def test_pcs_pci_dci_and_labels():
    assert stats.pcs(7.4, 0.08) == pytest.approx(6.808)
    assert stats.pci(0.08) == pytest.approx(92.0)
    assert stats.dci_label(94) == "Very Strong Consensus"
    assert stats.dci_label(75) == "Strong Consensus"
    assert stats.dci_label(39.9) == "Significant Disagreement"
    assert stats.pci_rating(79.9) == "Moderate" and stats.pci_rating(69) == "Low"


@pytest.mark.parametrize("cv,exp", [(0.05, "High"), (0.0501, "Medium"), (0.10, "Medium"), (0.1001, "Low")])
def test_confidence_boundaries(cv, exp):
    assert stats.confidence_level(cv) == exp


def test_cv_undefined_for_nonpositive_mean():
    assert stats.cv([0, 0, 0, 0, 0]) is None


@given(SCORES, st.floats(0.5, 5))
def test_cv_scale_invariant(xs, k):
    a, b = stats.cv(xs, 1), stats.cv([x * k for x in xs], 1)
    assert a == pytest.approx(b, rel=1e-6, abs=1e-9)


@given(SCORES)
def test_permutation_invariant(xs):
    assert stats.cv(xs) == pytest.approx(stats.cv(list(reversed(xs))))


@given(SCORES)
def test_max_zscore_bound_n5(xs):
    # blueprint issue 2: with n=5 and sample SD, |z| can never reach 2
    assert max(abs(z) for z in stats.zscores(xs, 1)) <= (5 - 1) / math.sqrt(5) + 1e-9


def test_icc_matches_pingouin():
    pg = pytest.importorskip("pingouin")
    import pandas as pd
    rng = np.random.default_rng(0)
    m = rng.integers(3, 10, size=(12, 5)).astype(float)
    ours = stats.icc_two_way(m)
    rows = [(i, j, m[i, j]) for i in range(12) for j in range(5)]
    df = pd.DataFrame(rows, columns=["t", "r", "s"])
    ref = pg.intraclass_corr(df, targets="t", raters="r", ratings="s").set_index("Type")["ICC"]
    assert ours["ICC(A,1)"] == pytest.approx(ref["ICC(A,1)"], abs=1e-6)
    assert ours["ICC(C,1)"] == pytest.approx(ref["ICC(C,1)"], abs=1e-6)
    assert ours["ICC(A,k)"] == pytest.approx(ref["ICC(A,k)"], abs=1e-6)
    assert ours["ICC(C,k)"] == pytest.approx(ref["ICC(C,k)"], abs=1e-6)


def test_icc_undefined_cases():
    assert stats.icc_two_way([[1, 2, 3]]) is None
    assert stats.icc_two_way([[1], [2]]) is None
