"""Model profiles: which ones exist, which need a key, and what a run cost.

Nothing here is hardcoded to one provider. A profile is a YAML file in ``profiles/``; it is *live*
when it is not ``fake``. A live profile with ``is_development: true`` always needs the
"synthetic or already public text" confirmation.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from . import engine

log = logging.getLogger("casi.profiles")

LOCAL = ("fake",)          # no network, made-up scores
LEGACY_KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")  # dev-free needs all three
LABELS = {"fake": "Fake models (no network)", "dev-free": "Free live models (Gemini, Groq, OpenRouter)",
          "mesh-basic": "Mesh basic (development)"}


def known(name: str) -> bool:
    return name in engine.profile_names()


def is_live(name: str) -> bool:
    return name not in LOCAL


def key_vars(name: str, profile) -> set[str]:
    wanted = {e["api_key_env"] for e in engine.profile_evaluators(profile) if e["api_key_env"]}
    chair = engine.profile_chair_model(profile)
    if chair and chair["api_key_env"]:
        wanted.add(chair["api_key_env"])
    if name == "dev-free":
        wanted |= set(LEGACY_KEYS)
    return wanted


def secret_vars() -> set[str]:
    """Every key variable any profile names, for redacting error text."""
    found = set(LEGACY_KEYS) | {"MESH_API_KEY"}
    for name in engine.profile_names():
        try:
            found |= key_vars(name, engine.load_profile(name))
        except Exception:
            continue
    return found


def _options(evaluator: dict) -> dict:
    return evaluator.get("options") or {}


def listing() -> list[dict]:
    """One row per profile file, for the profile menu. Keys are reported as set or not, never shown."""
    engine.load_env()
    out = []
    for name in engine.profile_names():
        try:
            profile = engine.load_profile(name)
            plain = engine.to_plain(profile)
        except Exception as exc:
            log.warning("profile %s could not be read: %s", name, exc)
            continue
        evaluators = plain.get("evaluators") or []
        if isinstance(evaluators, dict):
            evaluators = [{"id": k, **v} for k, v in evaluators.items()]
        keys = sorted(key_vars(name, profile))
        out.append({
            "name": name, "label": LABELS.get(name, name), "live": is_live(name),
            "development": bool(plain.get("is_development")),
            "models": [{"id": e.get("id"), "model": e.get("model")} for e in evaluators],
            "chair": ({"id": plain["chair_model"].get("id"), "model": plain["chair_model"].get("model")}
                      if plain.get("chair_model") else None),
            "key_vars": keys, "missing_keys": [k for k in keys if not os.environ.get(k)],
            "priced": all(("price_in" in (e.get("options") or {})) for e in evaluators) and bool(evaluators),
        })
    return out


def run_cost(run_dir: Path) -> dict | None:
    """Estimated cost of a finished run: token counts from calls/*.json times the prices saved in the
    profile. Returns None for runs without prices. It is an estimate, not an invoice."""
    try:
        profile = engine._read_inputs_file(run_dir, "profile")
    except Exception:
        return None
    if not profile:
        return None
    prices = {}
    for e in [*(profile.get("evaluators") or []), *([profile["chair_model"]] if profile.get("chair_model") else [])]:
        opts = e.get("options") or {}
        if "price_in" in opts and "price_out" in opts:
            prices[e.get("model")] = (float(opts["price_in"]), float(opts["price_out"]))
    if not prices:
        return None
    total, tin, tout, unpriced, calls = 0.0, 0, 0, 0, 0
    for path in sorted((run_dir / "calls").glob("*.json")):
        try:
            rec = json.loads(path.read_text(encoding="utf-8")).get("record") or {}
        except ValueError:
            continue
        i, o = rec.get("input_tokens"), rec.get("output_tokens")
        price = prices.get(rec.get("requested_model"))
        calls += 1
        if i is None or o is None or price is None:
            unpriced += 1
            continue
        tin, tout = tin + i, tout + o
        total += i * price[0] / 1e6 + o * price[1] / 1e6
    return {"usd": round(total, 4), "input_tokens": tin, "output_tokens": tout, "calls": calls,
            "calls_without_cost": unpriced,
            "note": "Estimate from token counts and the prices saved in the profile; not an invoice."}


def needs_confirm_public(profile) -> bool:
    """True for a live development profile: free or test tiers may keep or train on what is sent."""
    plain = engine.to_plain(profile)
    return bool(plain.get("is_development")) and not all(
        (e.get("provider") == "fake") for e in [*(plain.get("evaluators") or []),
                                                *([plain["chair_model"]] if plain.get("chair_model") else [])])
