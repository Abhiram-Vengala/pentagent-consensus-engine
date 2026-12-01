import json
from pathlib import Path

import pytest

from pentagent.audit.store import verify_run
from pentagent.orchestration.runner import load_run_inputs, run_pipeline
from pentagent.providers.replay import ReplayProvider


async def no_sleep(_):
    return None


async def go(package, protocol, profile, runs, **kw):
    return await run_pipeline(package, protocol, profile, runs, shuffle_seed=11, sleep=no_sleep, **kw)


def events(res):
    return [json.loads(l) for l in (res.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]


async def test_happy_path_valid_and_sealed(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    c = res.consensus
    assert c.status == "VALID" and c.rounds_used == 1 and c.is_development
    assert len(res.evaluations) == 5 and c.final_recommendation in protocol.recommendations
    assert verify_run(res.run_dir) == []
    assert "DEVELOPMENT RUN" in (res.run_dir / "report/report.md").read_text(encoding="utf-8")
    assert "DEVELOPMENT RUN" in (res.run_dir / "report/report.html").read_text(encoding="utf-8")


async def test_scores_in_result_equal_stored_evaluations_chair_cannot_change_them(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    for ev_file in (res.run_dir / "evaluations").glob("*.json"):
        ev = json.loads(ev_file.read_text(encoding="utf-8"))
        assert res.consensus.evaluator_overall[ev["evaluator_id"]] == ev["overall_score"]
        assert ev["overall_score"] == pytest.approx(sum(ev["scores"].values()) / 12)


async def test_independence_identical_requests_and_no_cross_leak(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    rd = [e for e in events(res) if e["type"] == "round_start"][0]["data"]
    assert len(set(rd["fingerprints"].values())) == 1 and rd["package_sha256"] == package.sha256()
    chair_label_markers = ("Evaluator A", "<evaluation label")
    for f in sorted((res.run_dir / "calls").glob("*.json"))[:5]:     # the five round-1 evaluator calls
        rec = json.loads(f.read_text(encoding="utf-8"))
        assert rec["meta"]["kind"] == "evaluator"
    for f in (res.run_dir / "prompts_used").glob("*.json"):
        p = json.loads(f.read_text(encoding="utf-8"))
        if p["schema_name"] == "EvaluatorOutput":
            assert not any(m in p["user"] for m in chair_label_markers)
            assert "principal_strengths" not in p["user"]            # no other evaluator output in the prompt


async def test_chair_input_is_anonymised(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    chair_prompt = next(json.loads(f.read_text(encoding="utf-8")) for f in (res.run_dir / "prompts_used").glob("*.json")
                        if json.loads(f.read_text(encoding="utf-8"))["schema_name"] == "ChairOutput")
    for eid in ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]:
        assert eid not in chair_prompt["user"]
    assert set(res.consensus.label_map) == {f"Evaluator {c}" for c in "ABCDE"}
    assert sorted(res.consensus.label_map.values()) == ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]


async def test_shuffle_is_seeded_and_changes_with_seed(package, protocol, make_profile, runs):
    a = await run_pipeline(package, protocol, make_profile(), runs, shuffle_seed=1, sleep=no_sleep)
    b = await run_pipeline(package, protocol, make_profile(), runs, shuffle_seed=2, sleep=no_sleep)
    c = await run_pipeline(package, protocol, make_profile(), runs, shuffle_seed=1, sleep=no_sleep)
    assert a.consensus.label_map == c.consensus.label_map != b.consensus.label_map


@pytest.mark.parametrize("mode", ["invalid_json_once", "skip_dimension_once", "truncated_once", "rate_limit_once"])
async def test_recoverable_faults_are_repaired_or_retried(package, protocol, make_profile, runs, mode):
    res = await go(package, protocol, make_profile({"LLM3": {"fail_mode": mode}}), runs)
    assert res.consensus.status == "VALID"
    calls = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((res.run_dir / "calls").glob("*.json"))]
    llm3 = [c for c in calls if c["meta"]["evaluator_id"] == "LLM3"]
    assert len(llm3) == 2 and llm3[0]["record"]["outcome"] != "ok" and llm3[1]["record"]["outcome"] == "ok"
    if mode != "rate_limit_once":
        assert llm3[1]["repair"] is True       # repair note only references this evaluator's own errors


async def test_repair_note_contains_no_other_evaluator_data(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile({"LLM3": {"fail_mode": "skip_dimension_once"}}), runs)
    prompts = [json.loads(f.read_text(encoding="utf-8")) for f in (res.run_dir / "prompts_used").glob("*.json")]
    assert all("LLM2" not in p["user"] and "LLM4" not in p["user"] for p in prompts if p["schema_name"] == "EvaluatorOutput")


@pytest.mark.parametrize("mode", ["always_fail", "always_invalid", "refusal_once"])
async def test_unrecoverable_evaluator_makes_consensus_invalid(package, protocol, make_profile, runs, mode):
    res = await go(package, protocol, make_profile({"LLM4": {"fail_mode": mode}}), runs)
    assert res.consensus.status == "INVALID" and any("LLM4" in r for r in res.consensus.invalid_reasons)
    assert res.consensus.final_recommendation is None
    assert verify_run(res.run_dir) == []
    assert "Consensus INVALID" in (res.run_dir / "report/report.md").read_text(encoding="utf-8")
    assert "INVALID" in (res.run_dir / "report/report.html").read_text(encoding="utf-8")


async def test_outlier_triggers_one_review_cycle_and_keeps_originals(package, protocol, make_profile, runs):
    prof = make_profile({"LLM5": {"bias": -3, "bias_round1_only": True}})
    res = await go(package, protocol, prof, runs)
    c = res.consensus
    assert c.rounds_used == 2
    first = [e for e in events(res) if e["type"] == "rereview"][0]["data"]
    assert "LLM5" in first["targets"]
    files = sorted(p.name for p in (res.run_dir / "evaluations").glob("*LLM5*"))
    assert len(files) == 2 and any("r1" in f for f in files) and any("r2" in f for f in files)
    assert res.evaluations["LLM5"].round == 2


async def test_review_cycles_are_capped(package, protocol, make_profile, runs):
    prof = make_profile({"LLM5": {"bias": -3}})        # outlier persists in every round
    res = await go(package, protocol, prof, runs)
    assert res.consensus.rounds_used == 2               # exactly one extra cycle, never more
    assert res.consensus.triggers and any("Statistical triggers remain" in n for n in res.consensus.notes)


async def test_t4_chair_omission_triggers_targeted_reevaluation(package, protocol, make_profile, runs):
    prof = make_profile({"LLM1": {"chair_flags_omission": True}})
    res = await go(package, protocol, prof, runs)
    ev = events(res)
    t4 = [e for e in ev if e["type"] == "rereview" and e["data"].get("trigger") == "T4"]
    assert len(t4) == 1 and len(t4[0]["data"]["targets"]) == 1
    assert sum(1 for e in ev if e["type"] == "chair_start") == 2
    target = t4[0]["data"]["targets"][0]
    note_prompts = [json.loads(f.read_text(encoding="utf-8")) for f in (res.run_dir / "prompts_used").glob("*.json")]
    assert any("REVIEW NOTE" in p["user"] for p in note_prompts)
    assert res.evaluations[target].round == 2


async def test_fabricated_quotes_lower_reliability(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile({"LLM2": {"fabricate_quotes": True}}), runs)
    assert res.evaluations["LLM2"].verified_quotes == 0
    assert res.evaluations["LLM2"].reliability.ers < res.evaluations["LLM1"].reliability.ers


async def test_package_identity_is_enforced(package, protocol, make_profile, runs):
    from pentagent.consensus.engine import compute_metrics
    res = await go(package, protocol, make_profile(), runs)
    evs = list(res.evaluations.values())
    evs[0] = evs[0].model_copy(update={"package_sha256": "deadbeef"})
    m = compute_metrics(evs, protocol, run_id="x", profile="p", is_development=True,
                        package_sha256=package.sha256(), rounds_used=1)
    assert m.status == "INVALID" and "identical package" in m.invalid_reasons[0]
    m2 = compute_metrics(evs[:4], protocol, run_id="x", profile="p", is_development=True,
                         package_sha256=package.sha256(), rounds_used=1)
    assert m2.status == "INVALID"


async def test_replay_reproduces_result_with_zero_live_calls(package, protocol, make_profile, runs):
    prof = make_profile({"LLM3": {"fail_mode": "invalid_json_once"}, "LLM5": {"bias": -3, "bias_round1_only": True}})
    orig = await go(package, protocol, prof, runs)
    pkg, proto, cfg = load_run_inputs(orig.run_dir)
    providers = {e.id: ReplayProvider(orig.run_dir, e.id) for e in prof.evaluators}
    again = await run_pipeline(pkg, proto, prof, runs, shuffle_seed=cfg["shuffle_seed"], providers=providers, sleep=no_sleep)
    a, b = orig.consensus.model_dump(mode="json"), again.consensus.model_dump(mode="json")
    for k in ["status", "overall", "pcs", "confidence", "final_recommendation", "evaluator_overall",
              "per_dimension", "triggers", "rounds_used", "label_map"]:
        assert a[k] == b[k], k


async def test_tampering_is_detected(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    assert verify_run(res.run_dir) == []
    ev = next((res.run_dir / "evaluations").glob("*.json"))
    ev.write_text(ev.read_text(encoding="utf-8").replace('"overall_score"', '"overall_score" ', 1))
    assert any("modified file" in p for p in verify_run(res.run_dir))


async def test_event_chain_tamper_detected(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    p = res.run_dir / "events.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    rec = json.loads(lines[1]); rec["data"]["tampered"] = True; lines[1] = json.dumps(rec, sort_keys=True)
    p.write_text("\n".join(lines) + "\n")
    probs = verify_run(res.run_dir)
    assert any("event chain broken" in x or "modified file" in x for x in probs)


async def test_audit_records_versions_and_hashes(package, protocol, make_profile, runs):
    res = await go(package, protocol, make_profile(), runs)
    frozen = next(e for e in events(res) if e["type"] == "frozen")["data"]
    assert frozen["package_sha256"] == package.sha256() and frozen["protocol_sha256"] == protocol.sha256()
    assert set(frozen["prompt_sha256"]) == {"master_v1.0.md", "grant_v1.0.md", "chair_v1.0.md"}


def test_profile_requires_exactly_five_evaluators(make_profile):
    from pentagent.config import Profile
    data = make_profile().model_dump()
    data["evaluators"] = data["evaluators"][:4]
    with pytest.raises(ValueError, match="exactly 5"):
        Profile.model_validate(data)
