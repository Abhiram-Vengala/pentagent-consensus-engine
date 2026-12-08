"""The research track (12 dimensions, 1-10 integer scale) must not change when the engine gains Horizon features.

tests/golden/research_baseline_v1_0.json was captured from the v1.0 engine (fake profile, run_id=run_golden,
shuffle_seed=11). Any difference here means research behaviour changed.
"""
import hashlib
import json
from pathlib import Path

import pytest

from pentagent.config import Profile, load_profile
from pentagent.orchestration.runner import run_pipeline
from pentagent.prompts import build_evaluator_prompt, prompt_hashes

GOLDEN = json.loads((Path(__file__).parent / "golden/research_baseline_v1_0.json").read_text(encoding="utf-8"))
CASES = {
    "plain": {},
    "outlier_rereview": {"LLM5": {"bias": -3, "bias_round1_only": True}},
    "t4_omission": {"LLM1": {"chair_flags_omission": True}},
}


async def no_sleep(_):
    return None


def test_pinned_inputs_unchanged(protocol, package):
    assert protocol.sha256() == GOLDEN["protocol_sha256"]
    assert package.sha256() == GOLDEN["package_sha256"]
    assert prompt_hashes() == GOLDEN["prompt_sha256"]
    assert build_evaluator_prompt(protocol, package).fingerprint() == GOLDEN["evaluator_prompt_fingerprint"]


@pytest.mark.parametrize("case", list(CASES))
async def test_research_run_matches_v1_0(case, protocol, package, tmp_path):
    prof = load_profile("fake").model_dump()
    for e in prof["evaluators"]:
        e["options"] = {**e["options"], **CASES[case].get(e["id"], {})}
    res = await run_pipeline(package, protocol, Profile.model_validate(prof), tmp_path, run_id="run_golden",
                             shuffle_seed=11, sleep=no_sleep)
    want = GOLDEN["runs"][case]
    got = json.loads(res.consensus.model_dump_json())
    for k, v in want["consensus"].items():
        assert got[k] == v, k
    for name in ("report.md", "report.html"):
        # Windows writes text files with \r\n; the reference checksums were taken with \n, so ignore line endings
        raw = (res.run_dir / "report" / name).read_bytes().replace(b"\r\n", b"\n")
        sha = hashlib.sha256(raw).hexdigest()
        assert sha == want["report_" + name.split(".")[1] + "_sha256"], name
    assert sorted(p.name for p in (res.run_dir / "evaluations").glob("*.json")) == want["evaluation_files"]
    assert got["thresholds"] == {} and got["indicative"] is None