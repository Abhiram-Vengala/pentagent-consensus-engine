"""Check that the API wrapper fits your real engine. Run from the repo root:

    python check_engine.py

It uses the fake profile only, in a temporary folder. If any line says PROBLEM,
send the whole output back so the wrapper can be adjusted. It prints no keys.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import tempfile
from pathlib import Path

from api import engine, results
from api.catalogue import Catalogue
from api.service import Settings

problems = 0


def report(ok: bool, label: str, detail: str = "") -> None:
    global problems
    problems += 0 if ok else 1
    print(f"{'ok     ' if ok else 'PROBLEM'}  {label}  {detail}")


def shape(value, depth=0):
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()} if depth < 3 else "{...}"
    if isinstance(value, list):
        return [shape(value[0], depth + 1)] if value else []
    return type(value).__name__


async def main() -> None:
    for name in engine._PREFERRED:
        try:
            obj = engine.get(name)
            report(True, f"found {name}", f"in {obj.__module__}")
        except Exception as exc:
            report(False, f"find {name}", str(exc))
    for name in ("run_pipeline", "load_run_inputs", "ReplayProvider", "load_profile"):
        try:
            print(f"         {name}{inspect.signature(engine.get(name))}")
        except Exception:
            pass

    catalogue = Catalogue()
    settings = Settings.from_env()
    for call in (c for c in catalogue.data["calls"] if c["status"] == "available"):
        print(f"\n== {call['protocol_id']} ==")
        sample = settings.samples_dir / f"{call['default_sample_id']}.json"
        report(sample.exists(), "sample package", str(sample))
        if not sample.exists():
            continue
        package = engine.make_package(results.read_json(sample))
        protocol = engine.load_protocol(call["protocol_id"])
        framework = catalogue.frameworks[call["protocol_id"]]
        profile = engine.load_profile("fake")
        meta = engine.profile_evaluators(profile)
        report(len(meta) == 5 and all(m["id"] and m["provider"] for m in meta), "profile evaluators")
        profile = engine.set_evaluator_options(profile, "LLM5", {"bias": -1.5, "bias_round1_only": True})
        with tempfile.TemporaryDirectory() as tmp:
            out = await engine.run_pipeline(package, protocol, profile, Path(tmp),
                                            run_id="run_check", shuffle_seed=7)
            run_dir = Path(out.run_dir)
            consensus = results.read_json(run_dir / "consensus" / "consensus.json")
            view = results.result_view(run_dir, consensus, framework, meta)
            report(consensus.get("status") == "VALID", "run status", str(consensus.get("status")))
            report(bool(results.read_events(run_dir)), "events.jsonl")
            report(all(len(c["scores"]) == 5 and None not in c["scores"].values()
                       for c in view["criteria"]), "scores read for 5 evaluators")
            has_thresholds = any(c["threshold"] is not None for c in view["criteria"])
            if has_thresholds:
                report(all(c["status"] in ("meets", "below", "split") for c in view["criteria"]),
                       "threshold status", str([c["status"] for c in view["criteria"]]))
            report(all(c["justification"] for e in view["evaluators"] for c in e["criteria"]),
                   "justifications read")
            report(any(c["evidence"] for e in view["evaluators"] for c in e["criteria"]),
                   "evidence read")
            report(any(view["chair"][k] for k in view["chair"] if k != "other"), "chair fields read")
            report(view["indicative"]["total_median"] is not None, "indicative total",
                   str(view["indicative"]))
            report(not engine.verify_run(run_dir), "verify_run intact")
            try:
                recorded = engine.load_recorded(run_dir)
                ids = [m["id"] for m in meta]
                replay = await engine.run_pipeline(
                    recorded["package"], recorded["protocol"], recorded["profile"], Path(tmp),
                    run_id="run_replay", shuffle_seed=recorded["shuffle_seed"],
                    providers=engine.replay_providers(run_dir, ids))
                report(not engine.verify_run(Path(replay.run_dir)), "replay")
            except Exception as exc:
                report(False, "replay", f"{type(exc).__name__}: {exc}")
            print("consensus.json shape:", json.dumps(shape(consensus)))
            first = sorted((run_dir / "evaluations").glob("*.json"))[0]
            print("evaluation shape:", json.dumps(shape(results.read_json(first))))

    print(f"\n{problems} problem(s).")


if __name__ == "__main__":
    asyncio.run(main())
