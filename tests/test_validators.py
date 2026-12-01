import pytest

from pentagent.schemas import DimensionAssessment, EvaluatorOutput, EvidenceRef
from pentagent.validation import validators as v


def make_output(protocol, package, score=7, quote=None, rec="Fund", drop=None, self_score=None):
    q = quote or "Smallholder farmers in semi-arid regions lose an estimated 20 to 30 percent of irrigation water"
    dims = [
        DimensionAssessment(dimension_id=d, score=score, justification="First sentence. Second sentence.",
                            evidence=[EvidenceRef(quote=q, locator="S1")])
        for d in protocol.dimension_ids if d != drop
    ]
    return EvaluatorOutput(
        dimensions=dims, principal_strengths=["s"] * 5, principal_weaknesses=["w"] * 5,
        critical_assumptions=["a"], most_important_improvement="x", recommendation=rec,
        recommendation_justification="because", confidence="medium", confidence_reason="r",
        self_reported_overall_score=score if self_score is None else self_score)


def test_valid_output_overall_computed_in_code(protocol, package):
    r = v.validate_evaluation(make_output(protocol, package, 7, self_score=9.9), protocol, package)
    assert r.ok and r.overall == 7.0
    assert any("self-reported overall" in w for w in r.warnings)       # LLM arithmetic flagged, not trusted
    assert v.reliability(r, 12).internal_consistency == 0.0


def test_missing_dimension_is_blocking(protocol, package):
    r = v.validate_evaluation(make_output(protocol, package, drop="feasibility"), protocol, package)
    assert not r.ok and any("missing dimension 'feasibility'" in e for e in r.errors)


@pytest.mark.parametrize("bad", [0, 11, -3])
def test_score_out_of_range(protocol, package, bad):
    r = v.validate_evaluation(make_output(protocol, package, bad), protocol, package)
    assert not r.ok


def test_unknown_recommendation(protocol, package):
    r = v.validate_evaluation(make_output(protocol, package, rec="Maybe"), protocol, package)
    assert not r.ok


def test_fabricated_quote_warns_and_lowers_ers(protocol, package):
    good = v.validate_evaluation(make_output(protocol, package), protocol, package)
    bad = v.validate_evaluation(make_output(protocol, package, quote="Totally invented sentence."), protocol, package)
    assert bad.ok and bad.verified_quotes == 0
    assert v.reliability(bad, 12).ers < v.reliability(good, 12).ers


def test_quote_matching_is_whitespace_and_case_insensitive(protocol, package):
    q = "SMALLHOLDER   farmers in semi-arid\nregions lose an estimated 20 to 30 percent"
    r = v.validate_evaluation(make_output(protocol, package, quote=q), protocol, package)
    assert r.verified_quotes == r.total_quotes == 12


def test_sentence_counter():
    assert v.count_sentences("One. Two. Three.") == 3
    assert v.count_sentences("Only one") == 1
