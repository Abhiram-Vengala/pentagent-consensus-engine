"""Pre-flight check of a profile's models. Run from the repo root:

    python check_models.py                 # profile dev-free
    python check_models.py --only LLM4     # one evaluator (saves free-tier requests)
    python check_models.py dev-free --max-tokens 2000

It sends ONE tiny structured-output request per evaluator through the engine's own adapters, so a wrong
model id (404), a missing key, a rate limit or a model that cannot return schema-valid JSON shows up
BEFORE a real run. It prints no keys. Each call counts toward free-tier limits (Gemini: ~20 per day
for gemini-3.5-flash), so do not run it in a loop.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

for src in (Path(__file__).resolve().parent / "src", Path.cwd() / "src"):
    if src.is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))

from pentagent.config import load_profile  # noqa: E402
from pentagent.envfile import load_env  # noqa: E402
from pentagent.providers.base import LLMRequest, ProviderError  # noqa: E402
from pentagent.providers.factory import build_provider  # noqa: E402

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "word": {"type": "string"}},
    "required": ["ok", "word"],
    "additionalProperties": False,
}


def clean(text: str, keys: list[str]) -> str:
    for key in keys:
        if key:
            text = text.replace(key, "***")
    return " ".join(text.split())[:220]


async def check(cfg, max_tokens: int, keys: list[str]) -> tuple[str, str]:
    if cfg.provider == "fake":
        return "SKIP", "fake provider, nothing to check"
    if cfg.api_key_env and not os.environ.get(cfg.api_key_env):
        return "FAIL", f"environment variable {cfg.api_key_env} is empty (put it in .env)"
    req = LLMRequest(
        system="You return only JSON that matches the schema.",
        user='Return {"ok": true, "word": "ready"}.',
        schema_name="preflight", schema=SCHEMA, max_tokens=max_tokens,
        temperature=cfg.temperature, seed=cfg.seed,
    )
    started = time.monotonic()
    try:
        response = await build_provider(cfg).complete(req)
    except ProviderError as exc:
        return "FAIL", clean(str(exc), keys) + (" (temporary: try again in a minute)" if exc.retryable else "")
    except Exception as exc:  # noqa: BLE001
        return "FAIL", clean(f"{type(exc).__name__}: {exc}", keys)
    seconds = time.monotonic() - started
    if response.stop_reason in {"length", "max_tokens", "MAX_TOKENS"}:
        return "WARN", f"truncated at max_tokens ({seconds:.0f}s): a reasoning model may need a larger max_tokens"
    try:
        data = json.loads(response.text)
    except ValueError:
        return "FAIL", "answered, but not valid JSON: " + clean(response.text, keys)[:120]
    if not isinstance(data, dict) or data.get("ok") is not True:
        return "WARN", "valid JSON but not the requested shape: " + clean(response.text, keys)[:120]
    return "ok", f"{seconds:.1f}s, served by {response.resolved_model or cfg.model}"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", nargs="?", default="dev-free")
    parser.add_argument("--only", help="check one evaluator id, for example LLM4")
    parser.add_argument("--max-tokens", type=int, default=1500)
    args = parser.parse_args()
    load_env()
    profile = load_profile(args.profile)
    evaluators = [e for e in profile.evaluators if not args.only or e.id == args.only]
    if not evaluators:
        print(f"No evaluator '{args.only}' in profile {profile.profile}.")
        return 2
    keys = [os.environ.get(e.api_key_env or "", "") for e in profile.evaluators]
    print(f"Profile {profile.profile}: {len(evaluators)} evaluator(s)\n")
    results = []
    for cfg in evaluators:  # one at a time: gentle on free-tier rate limits
        status, detail = await check(cfg, args.max_tokens, keys)
        results.append(status)
        print(f"{status:<5} {cfg.id}  {cfg.provider}:{cfg.model}\n      {detail}")
    bad = results.count("FAIL")
    print(f"\n{'READY' if bad == 0 else 'NOT READY'}: {bad} failed, {results.count('WARN')} warning(s).")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))