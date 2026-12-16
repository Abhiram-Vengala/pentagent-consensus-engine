"""Live smoke test of the Mesh API and the mesh-basic profile. Needs your MESH_API_KEY.

    python tools/mesh_check.py                  # key, model IDs, prices, one small call per model
    python tools/mesh_check.py --no-calls       # only the free /v1/models listing (no tokens spent)
    python tools/mesh_check.py --profile mesh-basic

Writes mesh_check_report.txt. The key is read from the environment or .env and is never written to the
report. The small test calls send a fixed public sentence, not a proposal, and cost a fraction of a cent.
A pass shows that the key, model IDs, JSON mode and token counts work; it does not test a full evaluation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import engine  # noqa: E402

PROMPT = ("Reply with JSON only: {\"ok\": true, \"word\": \"<one common English word>\"}. "
          "This is a connectivity test with no confidential content.")


def _num(value) -> float | None:
    """The live listing sends prices as strings such as "0.15000000"."""
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _price_of(row: dict) -> tuple[float | None, float | None]:
    p = row.get("pricing") or {}
    return _num(p.get("prompt_usd_per_1m")), _num(p.get("completion_usd_per_1m"))


def _same(a: tuple, b: tuple) -> bool:
    return all(x is not None and y is not None and abs(x - y) < 1e-9 for x, y in zip(a, b))


def main(argv: list[str], transport: httpx.BaseTransport | None = None, out: Path | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="mesh-basic")
    ap.add_argument("--no-calls", action="store_true")
    args = ap.parse_args(argv)
    out = out or Path("mesh_check_report.txt")
    lines: list[str] = []

    def say(text: str) -> None:
        print(text)
        lines.append(text)

    engine.load_env()
    profile = engine.load_profile(args.profile)
    evaluators = engine.to_plain(profile)["evaluators"]
    base = evaluators[0].get("base_url") or "https://api.meshapi.ai/v1"
    key_var = evaluators[0]["api_key_env"]
    key = os.environ.get(key_var, "")
    say(f"Profile {args.profile}; endpoint {base}; key variable {key_var}: {'set' if key else 'NOT SET'}")
    if not key and transport is None:
        say("PROBLEM: set the key in .env or the environment and run again.")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 2
    headers = {"Authorization": f"Bearer {key}"}
    problems = 0
    with httpx.Client(timeout=120, transport=transport, headers=headers) as client:
        try:
            r = client.get(f"{base}/models")
        except httpx.HTTPError as exc:
            say(f"PROBLEM: could not reach {base}/models: {type(exc).__name__}")
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 2
        if r.status_code in (401, 403):
            say(f"PROBLEM: the key was refused ({r.status_code}).")
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 2
        if r.status_code != 200:
            say(f"PROBLEM: /models answered {r.status_code}.")
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 2
        try:
            data = r.json()
        except ValueError:
            say("PROBLEM: /models did not return JSON.")
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 2
        # The live endpoint returns a bare list; other OpenAI-compatible servers wrap it in "data".
        rows = data if isinstance(data, list) else (data.get("data") or data.get("models") or [])
        listing = {m["id"]: m for m in rows if isinstance(m, dict) and "id" in m}
        say(f"Model listing: {len(listing)} models.")
        for e in evaluators:
            row = listing.get(e["model"])
            if row is None:
                say(f"PROBLEM {e['id']}: {e['model']} is not in the listing; pick another ID in the profile.")
                problems += 1
                continue
            live_in, live_out = _price_of(row)
            saved = (_num((e.get("options") or {}).get("price_in")),
                     _num((e.get("options") or {}).get("price_out")))
            note = "prices match" if _same((live_in, live_out), saved) else \
                f"PRICE DIFFERS: listing {live_in}/{live_out}, profile {saved[0]}/{saved[1]} (per 1M tokens)"
            if "DIFFERS" in note:
                problems += 1
            say(f"{e['id']} {e['model']}: listed; {note}")
        if args.no_calls:
            say("Test calls skipped (--no-calls).")
        else:
            total = 0.0
            for e in evaluators:
                body = {"model": e["model"], "max_tokens": 200,
                        "messages": [{"role": "user", "content": PROMPT}],
                        "response_format": {"type": "json_object"}}
                t0 = time.monotonic()
                try:
                    rr = client.post(f"{base}/chat/completions", json=body)
                except httpx.HTTPError as exc:
                    say(f"PROBLEM {e['id']}: call failed ({type(exc).__name__}).")
                    problems += 1
                    continue
                if rr.status_code != 200:
                    say(f"PROBLEM {e['id']} {e['model']}: HTTP {rr.status_code} {rr.text[:200]}")
                    problems += 1
                    continue
                d = rr.json()
                usage = d.get("usage") or {}
                text = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                try:
                    json.loads(text)
                    parsed = "valid JSON"
                except ValueError:
                    parsed = "NOT valid JSON (the repair loop would be needed)"
                    problems += 1
                o = e.get("options") or {}
                cost = (usage.get("prompt_tokens", 0) * o.get("price_in", 0)
                        + usage.get("completion_tokens", 0) * o.get("price_out", 0)) / 1e6
                total += cost
                say(f"{e['id']} {e['model']}: {parsed}; tokens in {usage.get('prompt_tokens')}, "
                    f"out {usage.get('completion_tokens')}; resolved model {d.get('model')}; "
                    f"{time.monotonic() - t0:.1f}s; about ${cost:.6f}")
            say(f"Test calls cost about ${total:.5f} in total.")
    say("RESULT: " + ("PROBLEMS FOUND, see lines marked PROBLEM." if problems else "all checks passed."))
    say("Not covered: a full 57k-token evaluation, rate limits under load, data retention terms.")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))