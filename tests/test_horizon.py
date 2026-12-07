import copy
import json

import pytest
import yaml

from pentagent.audit.store import verify_run
from pentagent.consensus.official import indicative_result, threshold_checks
from pentagent.consensus.triggers import axis_triggers
from pentagent.orchestration.runner import load_run_inputs, run_pipeline
from pentagent.prompts import build_evaluator_prompt
from pentagent.protocol import HOME, Protocol, load_protocol
from pentagent.providers.replay import ReplayProvider
from pentagent.schemas import (DimensionAssessment, Evaluation, EvaluatorOutput, EvidenceRef,
                               evaluator_wire_schema)
from pentagent.validation import validators as v

REC = ["Meets all thresholds", "Fails one criterion threshold", "Fails two or more criterion thresholds"]


async def no_sleep(_):
    return None


def raw(horizon):
    return yaml.safe_load((HOME / "protocols/horizon-ria-v1.0.yaml").read_text(encoding="utf-8"))


def output(protocol, package, scores, rec=REC[0]):
    quote = package.sections[0].text.split(".")[0]
    dims = [DimensionAssessment(dimension_id=d, score=scores[d], justification="One sentence. Two sentences.",
                                evidence=[EvidenceRef(quote=quote, locator=package.sections[0].id)])
            for d in protocol.dimension_ids]
    return EvaluatorOutput(
        dimensions=dims, principal_strengths=["s"] * 5, principal_weaknesses=["w"] * 5, critical_assumptions=["a"],
        most_important_improvement="x", recommendation=rec, recommendation_justification="because",
        confidence="medium", confidence_reason="r", self_reported_overall_score=sum(scores.values()))


def ev(eid, protocol, scores):
    total = float(sum(scores.values()))
    # model_construct: the checks under test only read scores and totals, not the raw LLM output
    return Evaluation.model_construct(evaluation_id=eid, evaluator_id=eid, provider="fake", model="m", round=1,
                                      protocol_id=protocol.protocol_id, package_sha256="x", output=None,
                                      overall_score=total, scores=scores, ranking_score=None, warnings=[])


def evs(protocol, rows):
    return [ev(f"LLM{i + 1}", protocol, dict(zip(protocol.dimension_ids, r))) for i, r in enumerate(rows)]


# ------------------------------------------------------------------ protocol
def test_horizon_protocol_loads_and_derives(horizon):
    assert horizon.axis_noun_plural == "criteria" and horizon.dimension_ids == ["excellence", "impact", "implementation"]
    assert horizon.overall_span == 15 and horizon.outlier_points() == pytest.approx(3.0)
    assert horizon.score_spread_max() == pytest.approx(3.0)
    assert not horizon.integer_scores and horizon.has_criteria_rules and not horizon.has_weights
    assert horizon.provenance["status"] == "unverified_draft"


def test_research_protocol_unaffected(protocol):
    assert protocol.integer_scores and not protocol.has_criteria_rules
    assert protocol.overall_span == 9 and protocol.outlier_points() == 1.5 and protocol.score_spread_max() == 2.0 and protocol.axis_noun_plural == "dimensions"


def test_protocol_from_mapping_and_instance(horizon):
    again = load_protocol(raw(horizon))
    assert again.sha256() == horizon.sha256() and load_protocol(again) is again
    assert Protocol.model_validate(horizon.model_dump()).sha256() == horizon.sha256()


def _mutate(horizon, fn):
    d = copy.deepcopy(raw(horizon))
    fn(d)
    return d


@pytest.mark.parametrize("fn,match", [
    (lambda d: d["dimensions"][0].update(threshold=6), "outside the scale"),
    (lambda d: d["dimensions"][0].update(weight=0), "must be positive"),
    (lambda d: d["scale"].update(step=0.3), "whole number of steps"),
    (lambda d: d["scale"].update(step=0), "step must be positive"),
    (lambda d: d["scoring"].update(overall_threshold=16), "overall_threshold"),
    (lambda d: d["triggers"].update(outlier_points_from_median=3), "exactly one"),
    (lambda d: d["triggers"].pop("outlier_fraction_of_span"), "exactly one"),
    (lambda d: d["scoring"].update(axis_range_max_points=None, axis_outlier_points_from_median=None,
                                   threshold_straddle=False), "no per-axis rule"),
    (lambda d: [x.pop("threshold") for x in d["dimensions"]], "threshold_straddle needs"),
    (lambda d: d["prompts"].update(master="../x.md"), "plain .md"),
    (lambda d: d["dimensions"].append(dict(d["dimensions"][0])), "duplicate dimension ids"),
])
def test_invalid_protocols_rejected(horizon, fn, match):
    with pytest.raises(ValueError, match=match):
        load_protocol(_mutate(horizon, fn))


# ------------------------------------------------------------------ validators
def test_half_marks_accepted_and_ints_stay_ints(horizon, horizon_package):
    r = v.validate_evaluation(output(horizon, horizon_package, {"excellence": 3.5, "impact": 4, "implementation": 3}),
                              horizon, horizon_package)
    assert r.ok and r.overall == 10.5 and r.ranking is None
    assert isinstance(r.scores["impact"], int) and isinstance(r.scores["excellence"], float)


@pytest.mark.parametrize("bad", [3.3, 5.5, -0.5])
def test_off_step_or_out_of_range_rejected(horizon, horizon_package, bad):
    r = v.validate_evaluation(output(horizon, horizon_package, {"excellence": bad, "impact": 3, "implementation": 3}),
                              horizon, horizon_package)
    assert not r.ok


def test_research_rejects_fractional_scores(protocol, package):
    from tests.test_validators import make_output
    r = v.validate_evaluation(make_output(protocol, package, 7.5), protocol, package)
    assert not r.ok and any("multiple of" in e for e in r.errors)


def test_ranking_weight_applies_to_ranking_only(horizon, horizon_package):
    d = raw(horizon)
    d["dimensions"][1]["weight"] = 1.5                       # IA-style Impact weight
    p = load_protocol(d)
    r = v.validate_evaluation(output(p, horizon_package, {"excellence": 4, "impact": 4, "implementation": 4}),
                              p, horizon_package)
    assert r.overall == 12 and r.ranking == pytest.approx(4 + 6 + 4)


# ------------------------------------------------------------------ thresholds and indicative result
def test_threshold_status_meets_below_split(horizon):
    rows = [(4, 3, 3), (4, 3, 3.5), (3.5, 2.5, 3), (4, 2.5, 3), (3, 3, 3)]
    c = threshold_checks(evs(horizon, rows), horizon)
    assert c["excellence"].status == "meets" and c["excellence"].n_below == 0
    assert c["impact"].status == "split" and c["impact"].evaluators_below == ["LLM3", "LLM4"]
    assert c["impact"].median_meets
    low = threshold_checks(evs(horizon, [(2, 2, 2)] * 5), horizon)
    assert all(x.status == "below" and not x.median_meets for x in low.values())


def test_indicative_totals_and_note(horizon):
    es = evs(horizon, [(4, 3, 3), (3.5, 3, 3.5), (3, 3, 3), (4, 3, 3), (3, 3, 3)])
    res = indicative_result(es, horizon, threshold_checks(es, horizon))
    assert res.aggregation == "sum" and res.median_total == 10 and res.median_total_meets
    assert res.total_n_meeting == 3                          # totals 10, 10, 9, 10, 9 against threshold 10
    assert res.all_criteria_meet_by_median and "not" in res.note.lower()


def test_indicative_absent_for_research(protocol):
    assert indicative_result([], protocol, {}) is None


# ------------------------------------------------------------------ per-axis triggers
def test_axis_triggers(horizon):
    assert axis_triggers(evs(horizon, [(3.5, 3.5, 3.5)] * 5), horizon) == []
    at_limit = {h.trigger for h in axis_triggers(evs(horizon, [(3.5, 3.5, 3.5)] * 4 + [(3.5, 2, 3.5)]), horizon)}
    assert "A1" not in at_limit and "A3" in at_limit          # range 1.5 is not above 1.5; outlier 1.5 is "or more"
    hits = axis_triggers(evs(horizon, [(3.5, 3.5, 3.5)] * 4 + [(3.5, 1.5, 3.5)]), horizon)
    assert {"A1", "A2", "A3"} == {h.trigger for h in hits}


def test_straddle_rereviews_minority_side(horizon):
    hits = axis_triggers(evs(horizon, [(3.5, 3, 3.5)] * 4 + [(3.5, 2.5, 3.5)]), horizon)
    a2 = [h for h in hits if h.trigger == "A2"]
    assert len(a2) == 1 and a2[0].evaluators == ["LLM5"]


def test_no_axis_triggers_for_research(protocol):
    es = [ev(f"LLM{i}", protocol, {d: 5 for d in protocol.dimension_ids}) for i in range(1, 6)]
    assert axis_triggers(es, protocol) == []


# ------------------------------------------------------------------ prompts and schema
def test_prompt_content(horizon, horizon_package):
    p = build_evaluator_prompt(horizon, horizon_package)
    text = p.system + p.user
    assert "0.5" in text and "threshold" in text.lower() and "Criteria" in text
    assert "Clarity and pertinence of the objectives" in text


def test_wire_schema_number_vs_integer():
    def t(s):
        return s["$defs"]["DimensionAssessment"]["properties"]["score"]["type"]
    assert t(evaluator_wire_schema(True)) == "integer" and t(evaluator_wire_schema(False)) == "number"


# ------------------------------------------------------------------ end to end
async def test_horizon_run_valid_sealed_and_reported(horizon, horizon_package, make_profile, runs):
    res = await run_pipeline(horizon_package, horizon, make_profile(), runs, shuffle_seed=11, sleep=no_sleep)
    c = res.consensus
    assert c.status == "VALID" and verify_run(res.run_dir) == []
    assert set(c.thresholds) == set(horizon.dimension_ids) and c.indicative.aggregation == "sum"
    assert any(not float(s).is_integer() for e in res.evaluations.values() for s in e.scores.values())
    assert all(e.overall_score == pytest.approx(sum(e.scores.values())) for e in res.evaluations.values())
    md = (res.run_dir / "report/report.md").read_text(encoding="utf-8")
    assert "FRAMEWORK NOT VERIFIED" in " ".join(c.notes) and "threshold" in md.lower() and "Total" in md
    assert "Threshold" in (res.run_dir / "report/report.html").read_text(encoding="utf-8")
    assert c.icc is None                                   # three criteria: ICC not meaningful


async def test_horizon_replay_reproduces(horizon, horizon_package, make_profile, runs):
    prof = make_profile({"LLM5": {"bias": -1.5, "bias_round1_only": True}})
    orig = await run_pipeline(horizon_package, horizon, prof, runs, shuffle_seed=11, sleep=no_sleep)
    pkg, proto, cfg = load_run_inputs(orig.run_dir)
    providers = {e.id: ReplayProvider(orig.run_dir, e.id) for e in prof.evaluators}
    again = await run_pipeline(pkg, proto, prof, runs, shuffle_seed=cfg["shuffle_seed"], providers=providers,
                               sleep=no_sleep)
    a, b = orig.consensus.model_dump(mode="json"), again.consensus.model_dump(mode="json")
    for k in ["status", "overall", "thresholds", "indicative", "evaluator_overall", "triggers", "rounds_used"]:
        assert a[k] == b[k], k


async def test_horizon_outlier_triggers_review_cycle(horizon, horizon_package, make_profile, runs):
    prof = make_profile({"LLM5": {"bias": -1.5, "bias_round1_only": True}})
    res = await run_pipeline(horizon_package, horizon, prof, runs, shuffle_seed=11, sleep=no_sleep)
    evts = [json.loads(l) for l in (res.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    rr = [e for e in evts if e["type"] == "rereview"]
    assert res.consensus.rounds_used == 2 and len(rr) == 1
    assert res.evaluations["LLM5"].round == 2


async def test_zero_scores_render_without_error(horizon, horizon_package, make_profile, runs):
    prof = make_profile({f"LLM{i}": {"bias": -9} for i in range(1, 6)})      # every score clamps to 0
    res = await run_pipeline(horizon_package, horizon, prof, runs, shuffle_seed=11, sleep=no_sleep)
    assert (res.run_dir / "report/report.md").exists() and (res.run_dir / "report/report.html").exists()