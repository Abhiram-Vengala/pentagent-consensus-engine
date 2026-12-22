"""The only module that imports the Pentagent engine.

Names the spec places in a known module are looked up there first. For names whose
module the spec does not give (load_profile, Profile, load_run_inputs,
ReplayProvider) the installed ``pentagent`` package is searched.
Run ``python check_engine.py`` to see where each one was found.
"""
from __future__ import annotations

import asyncio
import dataclasses
import functools
import hashlib
import importlib
import json
import pkgutil
from pathlib import Path
from typing import Any

_PREFERRED: dict[str, tuple[str, ...]] = {
    "run_pipeline": ("pentagent.orchestration.runner",),
    "InformationPackage": ("pentagent.schemas",),
    "Section": ("pentagent.schemas",),
    "check_package": ("pentagent.validation.package",),
    "load_protocol": ("pentagent.protocol",),
    "verify_run": ("pentagent.audit.store",),
    "load_env": ("pentagent.envfile",),
    "load_profile": ("pentagent.profile", "pentagent.profiles", "pentagent.config",
                     "pentagent.providers"),
    "Profile": ("pentagent.profile", "pentagent.profiles", "pentagent.config",
                "pentagent.schemas", "pentagent.providers"),
    "load_run_inputs": ("pentagent.orchestration.replay", "pentagent.orchestration.runner",
                        "pentagent.audit.store", "pentagent.providers.replay"),
    "ReplayProvider": ("pentagent.providers.replay", "pentagent.providers",
                       "pentagent.orchestration.replay"),
}


@functools.lru_cache(maxsize=None)
def get(name: str) -> Any:
    for module_name in _PREFERRED.get(name, ()):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, name):
            return getattr(module, name)
    package = importlib.import_module("pentagent")
    for info in pkgutil.walk_packages(package.__path__, "pentagent."):
        if info.name.endswith("__main__"):
            continue
        try:
            module = importlib.import_module(info.name)
        except Exception:  # an unrelated optional module must not stop the search
            continue
        if hasattr(module, name):
            return getattr(module, name)
    raise ImportError(f"'{name}' was not found anywhere in the pentagent package")


def to_plain(value: Any) -> Any:
    """Turn engine objects (Pydantic, dataclass, Path...) into JSON-ready data."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return to_plain(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_plain(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    return value


def make_package(data: dict) -> Any:
    return get("InformationPackage").model_validate(data)


def check_package(package: Any) -> dict:
    report = get("check_package")(package)
    data = to_plain(report)
    data["ok"] = bool(getattr(report, "ok", not data.get("problems")))  # a property on the engine type
    return data


# The project folder is found from this file, not from where the engine package is installed: with a
# normal (non-editable) pip install the engine lives in .venv\\Lib\\site-packages and its own idea of
# "home" points there, so profiles/ and protocols/ would not be found.
ROOT = Path(__file__).resolve().parents[1]


def anchor_to_project() -> None:
    """Point the engine's folder constants at this project (profiles/, protocols/, prompts/, .env).

    The engine computes them from where its package is installed, which is wrong after a normal pip
    install (they end up inside .venv\\Lib). This sets module attributes at run time; engine files on
    disk are not touched. It does nothing when the engine already sits in this project (editable install).
    """
    for name in ("pentagent.protocol", "pentagent.config", "pentagent.prompts", "pentagent.envfile"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        if hasattr(module, "HOME") and Path(module.HOME) != ROOT and (ROOT / "prompts").is_dir():
            module.HOME = ROOT
        if name == "pentagent.prompts" and (ROOT / "prompts").is_dir():
            module.PROMPT_DIR = ROOT / "prompts"


def _project_file(folder: str, name: Any) -> Any:
    if isinstance(name, str) and "/" not in name and "\\" not in name:
        candidate = ROOT / folder / (name if name.endswith((".yaml", ".yml")) else name + ".yaml")
        if candidate.exists():
            return candidate
    return name


def load_protocol(name: Any) -> Any:
    anchor_to_project()
    return get("load_protocol")(_project_file("protocols", name))


def protocol_sha256(protocol: Any) -> str:
    attr = getattr(protocol, "sha256", None)
    if callable(attr):
        return attr()
    if isinstance(attr, str):
        return attr
    canonical = json.dumps(to_plain(protocol), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def framework_summary(protocol: Any) -> dict:
    data = to_plain(protocol)
    scale = data.get("scale") or {}
    scoring = data.get("scoring") or {}
    noun = data.get("axis_noun") or "criterion"
    plural = data.get("axis_noun_plural") or getattr(protocol, "axis_noun_plural", None)
    if not isinstance(plural, str):
        plural = "criteria" if noun.lower() == "criterion" else f"{noun}s"
    threshold = scoring.get("overall_threshold", data.get("overall_threshold"))
    provenance = data.get("provenance") or {}
    return {
        "protocol_id": data.get("protocol_id"),
        "axis_noun_plural": plural,
        "scale": {k: scale.get(k) for k in ("min", "max", "step")},
        "overall_threshold": threshold,
        "aggregation": scoring.get("aggregation", data.get("aggregation")),
        "criteria": [
            {k: d.get(k) for k in ("id", "name", "threshold", "weight")}
            for d in data.get("dimensions", [])
        ],
        "provenance": {"status": provenance.get("status")},
    }


def load_env() -> None:
    anchor_to_project()
    get("load_env")(ROOT / ".env")


def load_profile(name: str) -> Any:
    anchor_to_project()
    return get("load_profile")(_project_file("profiles", name))


def profile_names() -> list[str]:
    """Names of the profile files in the engine's profiles/ folder (the file name without .yaml)."""
    root = ROOT
    return sorted(p.stem for p in (root / "profiles").glob("*.yaml"))


def validate_profile(data: dict) -> Any:
    return get("Profile").model_validate(data)


def profile_evaluators(profile: Any) -> list[dict]:
    """[{id, provider, model, is_chair, api_key_env}] for the five evaluators."""
    data = to_plain(profile)
    raw = data.get("evaluators") or []
    if isinstance(raw, dict):
        raw = [{"id": key, **value} for key, value in raw.items()]
    chair = data.get("chair") or data.get("chair_id") or "LLM1"
    if isinstance(chair, dict):
        chair = chair.get("id", "LLM1")
    result = []
    for item in raw:
        eid = item.get("id") or item.get("evaluator_id")
        result.append({
            "id": eid,
            "provider": item.get("provider"),
            "model": item.get("model") or item.get("model_id"),
            "is_chair": eid == chair,
            "api_key_env": item.get("api_key_env"),
        })
    return result


def profile_chair_model(profile: Any) -> dict | None:
    """The separate Chair model ({id, provider, model, api_key_env, options}) when the profile has one."""
    item = to_plain(profile).get("chair_model")
    if not item:
        return None
    return {"id": item.get("id"), "provider": item.get("provider"), "model": item.get("model"),
            "api_key_env": item.get("api_key_env"), "options": item.get("options") or {}}


def set_evaluator_options(profile: Any, evaluator_id: str, options: dict) -> Any:
    data = to_plain(profile)
    evaluators = data.get("evaluators")
    if isinstance(evaluators, dict):
        target = evaluators.get(evaluator_id)
    else:
        target = next((e for e in evaluators or []
                       if (e.get("id") or e.get("evaluator_id")) == evaluator_id), None)
    if target is None:
        raise ValueError(f"profile has no evaluator {evaluator_id}")
    target["options"] = {**(target.get("options") or {}), **options}
    return validate_profile(data)


async def run_pipeline(package, protocol, profile, runs_root: Path, **kwargs):
    anchor_to_project()
    return await get("run_pipeline")(package, protocol, profile, runs_root, **kwargs)


def verify_run(run_dir: Path) -> list[str]:
    return [str(problem) for problem in get("verify_run")(run_dir)]


def _read_inputs_file(run_dir: Path, stem: str) -> dict | None:
    for suffix in (".json", ".yaml", ".yml"):
        path = run_dir / "inputs" / f"{stem}{suffix}"
        if path.exists():
            text = path.read_text(encoding="utf-8")
            if suffix == ".json":
                return json.loads(text)
            import yaml
            return yaml.safe_load(text)
    return None


def load_recorded(run_dir: Path) -> dict:
    """package, protocol, profile and shuffle_seed of a sealed run."""
    loaded = get("load_run_inputs")(run_dir)
    if isinstance(loaded, dict):
        package, protocol = loaded["package"], loaded["protocol"]
        config = loaded.get("config") or loaded.get("run_config") or {}
    else:
        package, protocol, config = loaded[0], loaded[1], loaded[2]
    config = to_plain(config)
    if isinstance(package, dict):
        package = make_package(package)
    if isinstance(protocol, (dict, str)):
        protocol = load_protocol(protocol)
    profile = config.get("profile")
    if not isinstance(profile, dict):
        profile = _read_inputs_file(run_dir, "profile")
    if profile is None:
        raise ValueError("the recorded run has no readable profile in inputs/")
    seed = config.get("shuffle_seed")
    if seed is None:
        seed = (_read_inputs_file(run_dir, "run_config") or {}).get("shuffle_seed")
    return {"package": package, "protocol": protocol,
            "profile": validate_profile(profile), "shuffle_seed": seed}


def without_limits(profile: Any) -> Any:
    """For replay only: no provider is called, so rate limits and backoff would only stall the demo."""
    data = to_plain(profile)
    data["backoff_base_s"] = 0.0
    for evaluator in [*data["evaluators"], *([data["chair_model"]] if data.get("chair_model") else [])]:
        evaluator["rpm"] = evaluator["tpm"] = None
    return validate_profile(data)


def replay_providers(run_dir: Path, evaluator_ids: list[str]) -> dict:
    provider = get("ReplayProvider")
    return {eid: provider(run_dir, eid) for eid in evaluator_ids}

def complete_text(profile: Any, system: str, user: str, schema: dict, *, max_tokens: int = 1500,
                  provider: Any = None) -> tuple[str, dict]:
    """One answer from the profile's first evaluator (the chair if it has one), through the engine's own
    provider layer. Returns (answer text, usage). ``provider`` lets a test stand in for a live model."""
    anchor_to_project()
    evaluators = list(profile.evaluators)
    chosen = next((e for e in evaluators if e.id == "LLM1"), evaluators[0])
    adapter = provider or get("build_provider")(chosen)
    request = get("LLMRequest")(system=system, user=user, schema_name="revision_wording", schema=schema,
                                max_tokens=max_tokens)
    reply = asyncio.run(adapter.complete(request))
    return reply.text, {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                        "model": reply.resolved_model or chosen.model}
