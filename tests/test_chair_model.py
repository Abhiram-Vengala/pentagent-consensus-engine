"""A separate Chair model: it only chairs, never scores, and the five evaluators stay as they are."""
from __future__ import annotations

import json

import pytest

from api import engine, profiles
from pentagent.audit.store import verify_run
from pentagent.config import Profile, load_profile
from pentagent.orchestration.runner import load_run_inputs, run_pipeline
from pentagent.providers.replay import ReplayProvider


async def no_sleep(_):
    return None


def with_chair(**over):
    data = load_profile("fake").model_dump()
    data["chair"] = "CHAIR"
    data["chair_model"] = {"id": "CHAIR", "provider": "fake", "model": "fake-chair-mid", "options": {}, **over}
    return Profile.model_validate(data)


def test_profile_rules():
    p = with_chair()
    assert p.chair_config().model == "fake-chair-mid" and [e.id for e in p.evaluators] == ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]
    assert [m.id for m in p.model_configs()][-1] == "CHAIR" and len(p.model_configs()) == 6
    base = load_profile("fake")                                   # unchanged behaviour without chair_model
    assert base.chair == "LLM1" and base.chair_model is None and len(base.model_configs()) == 5
    data = base.model_dump()
    data["chair_model"] = {"id": "LLM2", "provider": "fake", "model": "x"}
    data["chair"] = "LLM2"
    with pytest.raises(ValueError, match="differ"):
        Profile.model_validate(data)
    data["chair_model"]["id"], data["chair"] = "CHAIR", "LLM1"
    with pytest.raises(ValueError, match="id of chair_model"):
        Profile.model_validate(data)
    data = base.model_dump()
    data["chair"] = "NOPE"
    with pytest.raises(ValueError, match="one of the evaluators"):
        Profile.model_validate(data)
    data = with_chair().model_dump()
    data["evaluators"] = data["evaluators"][:4]
    with pytest.raises(ValueError, match="exactly 5"):
        Profile.model_validate(data)


async def test_separate_chair_chairs_but_does_not_score(horizon, horizon_package, runs):
    res = await run_pipeline(horizon_package, horizon, with_chair(), runs, shuffle_seed=11, sleep=no_sleep)
    assert res.consensus.status == "VALID" and verify_run(res.run_dir) == []
    assert sorted(res.evaluations) == ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]      # the chair is not a scorer
    assert len(res.consensus.evaluator_overall) == 5 and res.consensus.chair is not None
    calls = [json.loads(p.read_text(encoding="utf-8")) for p in (res.run_dir / "calls").glob("*.json")]
    chair_calls = [c["record"] for c in calls if c["record"].get("kind") == "chair" or c["record"].get("evaluator_id") == "CHAIR"]
    assert chair_calls and all(c["requested_model"] == "fake-chair-mid" for c in chair_calls)
    scorer_models = {c["record"]["requested_model"] for c in calls if c["record"].get("evaluator_id") != "CHAIR"}
    assert "fake-chair-mid" not in scorer_models
    saved = json.loads((res.run_dir / "inputs/profile.json").read_text(encoding="utf-8"))
    assert saved["chair_model"]["id"] == "CHAIR" and saved["chair"] == "CHAIR"


async def test_replay_with_a_separate_chair(horizon, horizon_package, runs):
    prof = with_chair()
    orig = await run_pipeline(horizon_package, horizon, prof, runs, shuffle_seed=11, sleep=no_sleep)
    pkg, proto, cfg = load_run_inputs(orig.run_dir)
    providers = {e.id: ReplayProvider(orig.run_dir, e.id) for e in prof.model_configs()}
    again = await run_pipeline(pkg, proto, prof, runs, shuffle_seed=cfg["shuffle_seed"], providers=providers, sleep=no_sleep)
    a, b = orig.consensus.model_dump(mode="json"), again.consensus.model_dump(mode="json")
    for key in ["status", "overall", "thresholds", "evaluator_overall"]:
        assert a[key] == b[key], key


def test_api_helpers_know_the_chair_model():
    p = with_chair(api_key_env="CHAIR_KEY_FOR_TEST", options={"price_in": 3.0, "price_out": 15.0})
    assert [e["id"] for e in engine.profile_evaluators(p)] == ["LLM1", "LLM2", "LLM3", "LLM4", "LLM5"]
    assert not any(e["is_chair"] for e in engine.profile_evaluators(p))
    assert engine.profile_chair_model(p)["model"] == "fake-chair-mid"
    assert engine.profile_chair_model(load_profile("fake")) is None
    assert "CHAIR_KEY_FOR_TEST" in profiles.key_vars("x", p)
    limited = engine.to_plain(engine.without_limits(with_chair(rpm=5, tpm=9)))
    assert limited["chair_model"]["rpm"] is None and limited["chair_model"]["tpm"] is None
    assert profiles.needs_confirm_public(p) is False      # every model is fake


def test_mesh_profile_with_a_chair_is_valid_and_keys_are_named():
    p = load_profile("mesh-basic")
    assert len(p.evaluators) == 5 and p.chair_model is not None and p.chair_model.id == "CHAIR"
    assert p.chair_model.api_key_env == "MESH_API_KEY" and p.chair_model.model not in {e.model for e in p.evaluators}
