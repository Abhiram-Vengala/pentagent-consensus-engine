"""The arithmetic and the checks, without a server. Scores here are invented test input."""
from datetime import datetime, timezone

import pytest

from api.programmes import check, eic, registry

RULES = registry.rules("HORIZON-EIC-2027-PATHFINDEROPEN-01")
PROTOCOL = eic.framework(RULES, "2026-12-29T00:00:00+00:00")[1]
EXCELLENCE, IMPACT = [d["id"] for d in PROTOCOL["dimensions"]]
BEFORE = datetime(2027, 2, 25, 15, 59, tzinfo=timezone.utc)
AFTER = datetime(2027, 2, 25, 16, 1, tzinfo=timezone.utc)
FITS = {"section_pages": 9, "cut_after_page": None, "total_pages": 9}


def evaluations(excellence, impact):
    return {f"E{n}": {"scores": {EXCELLENCE: e, IMPACT: i}}
            for n, (e, i) in enumerate(zip(excellence, impact), 1)}


def report(excellence, impact, chair="Fails both criterion thresholds", status="VALID"):
    consensus = {"status": status, "chair": {"final_recommendation": chair}}
    return eic.report(PROTOCOL, evaluations(excellence, impact), consensus, None)


def test_the_rules_match_what_was_checked_in_the_work_programme():
    data = RULES
    assert data["topic_id"] == "HORIZON-EIC-2027-PATHFINDEROPEN-01"
    assert [(c["threshold"], c["weight"]) for c in data["criteria"]] == [(4, 0.6), (4, 0.4)]
    assert data["page_limit"] == 10 and data["minimum_organisations"] == 3
    assert data["overall_threshold"] is None and data["deadline_utc"] == "2027-02-25T16:00:00Z"


def test_a_strong_criterion_cannot_hide_a_weak_one():
    found = report([5] * 5, [3.5] * 5)
    assert found["total"] == pytest.approx(4.4) and found["meets_thresholds"] is False
    assert found["outcome"] == "Fails one criterion threshold"


@pytest.mark.parametrize("impact, meets", [([4] * 5, True), ([4, 4, 4, 4, 3.5], False),
                                           ([5, 4, 4, 3.5, 3.5], True)])
def test_the_threshold_applies_to_the_average_of_the_five(impact, meets):
    assert report([4.5] * 5, impact)["meets_thresholds"] is meets


def test_the_chair_cannot_change_a_number_or_the_outcome():
    a = report([4.5] * 5, [4] * 5, chair="Fails both criterion thresholds")
    b = report([4.5] * 5, [4] * 5, chair="Meets both criterion thresholds")
    assert [a[k] for k in ("total", "criteria", "outcome")] == [b[k] for k in ("total", "criteria", "outcome")]
    assert a["outcome"] == "Meets both criterion thresholds"
    assert a["chair"]["recommendation"] == "Fails both criterion thresholds"


def test_no_result_without_five_complete_evaluators():
    for found in (report([4] * 4, [4] * 4), report([4] * 5, [4, 4, 4, 4, None]),
                  report([4] * 5, [4] * 5, status="INVALID")):
        assert not found["valid"] and found["total"] is None and found["meets_thresholds"] is None


@pytest.mark.parametrize("organisations, letters, found, now, code", [
    (None, 0, FITS, BEFORE, "organisations_unknown"),
    (2, 2, FITS, BEFORE, "too_few_organisations"),
    (4, 3, FITS, BEFORE, "letters_missing"),
    (3, 3, FITS, AFTER, "deadline_passed"),
    (3, 3, {"section_pages": 12, "cut_after_page": 10}, BEFORE, "over_page_limit"),
    (3, 3, {"section_pages": None, "cut_after_page": None}, BEFORE, "page_limit_not_checked")])
def test_eligibility_problems(organisations, letters, found, now, code):
    out = eic.eligibility(RULES, organisations, letters, found, now=now)
    assert out["problem"] and out["issues"][0] == code


def test_letters_never_establish_eligibility():
    out = eic.eligibility(RULES, 3, 3, FITS, now=BEFORE)
    assert not out["problem"] and "only partly checked" in out["line"]
    assert "eligible." not in out["line"].lower() and out["letters_missing"] == 0


def test_the_quote_checker_finds_and_misses_on_synthetic_pages():
    data = {"rules": {"a": {"page": 2, "quote": "three independent entities"}}, "criteria": []}
    pages = check.text_pages("1\nintro\n2\nat least three  independent\nentities\n3\nend\n")
    assert check.check(pages, data)[0]["found"]
    data["rules"]["a"]["quote"] = "five independent entities"
    assert not check.check(pages, data)[0]["found"]
