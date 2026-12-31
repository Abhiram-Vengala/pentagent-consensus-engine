"""Proposals, profiles, scenarios, background runs, replay and the demo pack."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
from dataclasses import dataclass
from pathlib import Path

from . import potential, profiles as profile_registry
from .programmes import eic
from .programmes import registry as eic_registry
from . import db, engine, results
from .catalogue import Catalogue
from .errors import ApiError, not_found

log = logging.getLogger("casi")

ROOT = Path(__file__).resolve().parents[1]
KEY_VARS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")
SCENARIOS = ("agree", "disagree", "omission")
DISAGREE_BIAS = {"horizon-ria-v1.0": -1.5, "grant-v1.0": -3}


def _path(env: str, default: str) -> Path:
    path = Path(os.environ.get(env) or default)
    return path if path.is_absolute() else ROOT / path


@dataclass
class Settings:
    db_path: Path
    runs_dir: Path
    samples_dir: Path
    demo_dir: Path
    cors_origin: str
    data_dir: Path = ROOT / "data"
    offline: bool = False
    transport: object = None  # tests inject an httpx transport so nothing touches the network
    inline_jobs: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=_path("CASI_DB", "data/casi.db"),
            runs_dir=_path("CASI_RUNS_DIR", "runs"),
            samples_dir=ROOT / "data" / "sample_packages",
            demo_dir=ROOT / "demo_runs",
            cors_origin=os.environ.get("CASI_CORS_ORIGIN") or "http://localhost:5173",
            data_dir=_path("CASI_DATA_DIR", "data"),
            offline=os.environ.get("CASI_OFFLINE") == "1",
        )


def _redact(text: str) -> str:
    for var in set(KEY_VARS) | profile_registry.secret_vars():
        value = os.environ.get(var)
        if value:
            text = text.replace(value, "***")
    return text[:500]


SAME_AS_LAST = "same as the last run of this version"


def override_note(count: int) -> str:
    return f"Run started with {count} unresolved structure issue{'' if count == 1 else 's'}."


class Service:
    def __init__(self, settings: Settings, catalogue: Catalogue):
        self.settings = settings
        self.catalogue = catalogue
        self.semaphore = asyncio.Semaphore(1)  # one run at a time (free-tier rate limits)
        self.tasks: set[asyncio.Task] = set()
        self.casi = None  # the opportunity flow; set by the app at startup

    def connect(self):
        return db.connect(self.settings.db_path)

    # ---- samples and packages -------------------------------------------------

    def _sample_files(self) -> list[Path]:
        return sorted(self.settings.samples_dir.glob("*.json"))

    def samples(self) -> list[dict]:
        out = []
        for path in self._sample_files():
            data = results.read_json(path)
            out.append({"sample_id": path.stem, "title": data.get("title", path.stem),
                        "sections": len(data.get("sections", []))})
        return out

    def sample(self, sample_id: str) -> dict:
        path = next((p for p in self._sample_files() if p.stem == sample_id), None)
        if path is None:
            raise ApiError(400, "unknown_sample", f"Unknown sample '{sample_id}'.")
        return results.read_json(path)

    def build_package(self, data: dict):
        try:
            return engine.make_package(data)
        except Exception as exc:
            raise ApiError(400, "package_invalid", f"The package is not valid: {exc}"[:500]) from exc

    def check(self, package) -> dict:
        return engine.check_package(package)

    def checked_package(self, data: dict) -> tuple[object, dict]:
        package = self.build_package(data)
        report = self.check(package)
        if not report["ok"]:
            problems = "; ".join(str(p) for p in report["problems"])
            raise ApiError(400, "package_invalid", f"The package has problems: {problems}"[:500])
        return package, report

    # ---- proposals ------------------------------------------------------------

    def _insert_proposal(self, con, title: str, call: dict, topic_id: str,
                         destination_id: str, protocol_id: str) -> str:
        proposal_id = db.new_id("prop")
        con.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,?)",
                    (proposal_id, title, call["call_id"], topic_id, destination_id,
                     protocol_id, db.now()))
        return proposal_id

    def _insert_version(self, con, proposal_id: str, version: int, package, note: str | None) -> str:
        version_id = db.new_id("ver")
        con.execute("INSERT INTO proposal_versions VALUES (?,?,?,?,?,?,?)",
                    (version_id, proposal_id, version,
                     json.dumps(engine.to_plain(package), ensure_ascii=False),
                     package.sha256(), note, db.now()))
        return version_id

    def create_proposal(self, title: str, call_id: str, topic_id: str, destination_id: str,
                        sample_id: str | None, sections: list[dict] | None) -> dict:
        call = self.catalogue.selection(call_id, topic_id, destination_id)
        if bool(sample_id) == bool(sections):
            raise ApiError(400, "invalid_request", "Send either sample_id or sections, not both.")
        if not title.strip():
            raise ApiError(400, "invalid_request", "A title is required.")
        if sample_id:
            data = self.sample(sample_id)  # unchanged, so its hash matches recorded runs
        else:
            data = {"package_id": db.new_id("pkg"), "title": title.strip(),
                    "subject": call["title"], "sections": sections, "metadata": {}}
        package, report = self.checked_package(data)
        with self.connect() as con:
            proposal_id = self._insert_proposal(con, title.strip(), call, topic_id,
                                                destination_id, call["protocol_id"])
            version_id = self._insert_version(con, proposal_id, 1, package, None)
        return {"proposal_id": proposal_id, "version_id": version_id, "version": 1, "check": report}

    def add_version(self, proposal_id: str, sections: list[dict], note: str | None) -> dict:
        with self.connect() as con:
            if not db.row(con, "SELECT id FROM proposals WHERE id=?", (proposal_id,)):
                raise not_found("proposal", proposal_id)
            previous = db.row(con, "SELECT * FROM proposal_versions WHERE proposal_id=? "
                                   "ORDER BY version DESC LIMIT 1", (proposal_id,))
        data = json.loads(previous["package_json"])
        package, report = self.checked_package({**data, "sections": sections})
        before = self.build_package(data)
        if engine.to_plain(package)["sections"] == engine.to_plain(before)["sections"]:
            raise ApiError(409, "no_change", "The text is identical to the previous version.")
        number = previous["version"] + 1
        with self.connect() as con:
            version_id = self._insert_version(con, proposal_id, number, package, note)
        return {"version_id": version_id, "version": number, "check": report}

    def _proposal_view(self, con, proposal: dict, full: bool) -> dict:
        versions = db.rows(con, "SELECT * FROM proposal_versions WHERE proposal_id=? ORDER BY version",
                           (proposal["id"],))
        runs = db.rows(
            con, "SELECT r.id, r.version_id, v.version, r.profile, r.status, r.stage, r.error, "
                 "r.started_at, r.finished_at, s.recommendation, s.total_median "
                 "FROM runs r JOIN proposal_versions v ON v.id=r.version_id "
                 "LEFT JOIN run_results s ON s.run_id=r.id "
                 "WHERE v.proposal_id=? ORDER BY r.started_at DESC, r.rowid DESC", (proposal["id"],))
        for version in versions:
            package = json.loads(version.pop("package_json"))
            if full:
                version["sections"] = package["sections"]
                version["check"] = self.check(self.build_package(package))
        view = {**proposal,
                **{f"{k}_title": v for k, v in self.titles(proposal).items()},
                "flow": "documents" if self._from_documents(proposal["id"]) else "sample",
                "latest_version": versions[-1]["version"] if versions else None,
                "latest_run_status": runs[0]["status"] if runs else None}
        if full:
            return {"proposal": view, "versions": versions, "runs": runs}
        return {**view, "versions": versions, "runs": runs}

    def proposals(self) -> list[dict]:
        with self.connect() as con:
            found = db.rows(con, "SELECT * FROM proposals ORDER BY created_at DESC, rowid DESC")
            return [self._proposal_view(con, p, full=False) for p in found]

    def proposal(self, proposal_id: str) -> dict:
        with self.connect() as con:
            found = db.row(con, "SELECT * FROM proposals WHERE id=?", (proposal_id,))
            if not found:
                raise not_found("proposal", proposal_id)
            return self._proposal_view(con, found, full=True)

    def _version(self, version_id: str) -> dict:
        with self.connect() as con:
            found = db.row(
                con, "SELECT v.*, p.protocol_id FROM proposal_versions v "
                     "JOIN proposals p ON p.id=v.proposal_id WHERE v.id=?", (version_id,))
        if not found:
            raise not_found("version", version_id)
        return found

    # ---- opportunity-flow proposals --------------------------------------------

    def _from_documents(self, proposal_id: str) -> dict | None:
        return self.casi.context(proposal_id) if self.casi else None

    def titles(self, proposal: dict) -> dict:
        if self._from_documents(proposal["id"]):
            item = self.casi.opportunities.get(proposal["topic_id"])
            return {"call": item.call_title or item.call_id, "topic": f"{item.topic_id} {item.title}",
                    "destination": item.destination or "No destination"}
        return self.catalogue.titles(proposal["call_id"], proposal["topic_id"], proposal["destination_id"])

    def protocol_for(self, proposal_id: str, protocol_id: str):
        if self._from_documents(proposal_id):
            return self.casi.protocol_for(proposal_id)
        return engine.load_protocol(protocol_id)

    # ---- replay sources -------------------------------------------------------

    def replay_sources(self, version_id: str) -> list[dict]:
        """Sealed runs of exactly this text and framework, from history or demo_runs/."""
        version = self._version(version_id)
        protocol_hash = engine.protocol_sha256(
            self.protocol_for(version["proposal_id"], version["protocol_id"]))
        out = []
        with self.connect() as con:
            found = db.rows(
                con, "SELECT r.id, r.run_dir, r.profile, r.finished_at FROM runs r "
                     "JOIN proposal_versions v ON v.id=r.version_id "
                     "WHERE v.package_sha256=? AND r.protocol_sha256=? AND r.status='VALID' "
                     "AND r.profile != 'replay' AND r.profile != 'recorded' ORDER BY r.finished_at DESC",
                (version["package_sha256"], protocol_hash))
        for run in found:
            if Path(run["run_dir"]).is_dir():
                out.append({"source_run_id": run["id"],
                            "label": f"{run['profile']} run {run['id']}", "run_dir": run["run_dir"]})
        for folder in sorted(self.settings.demo_dir.glob("*")):
            if not (folder / "inputs").is_dir():
                continue
            try:
                recorded = engine.load_recorded(folder)
            except Exception as exc:
                log.warning("demo run %s could not be read: %s", folder.name, exc)
                continue
            if (recorded["package"].sha256() == version["package_sha256"]
                    and engine.protocol_sha256(recorded["protocol"]) == protocol_hash):
                out.append({"source_run_id": f"demo:{folder.name}",
                            "label": f"recorded demo run {folder.name}", "run_dir": str(folder)})
        return out

    # ---- runs -----------------------------------------------------------------

    def _build_profile(self, name: str, scenario: str, protocol_id: str):
        engine.load_env()
        profile = engine.load_profile(name)
        if profile_registry.is_live(name):
            missing = sorted(v for v in profile_registry.key_vars(name, profile) if not os.environ.get(v))
            if missing:
                raise ApiError(400, "missing_api_key",
                               f"This profile needs these variables to be set: {', '.join(missing)}.")
        elif scenario == "disagree":
            bias = DISAGREE_BIAS.get(protocol_id, -1.5)
            profile = engine.set_evaluator_options(
                profile, "LLM5", {"bias": bias, "bias_round1_only": True})
        elif scenario == "omission":
            profile = engine.set_evaluator_options(profile, "LLM1", {"chair_flags_omission": True})
        return profile

    def start_run(self, version_id: str, profile_name: str, scenario: str,
                  source_run_id: str | None, confirm_public: bool = False,
                  override: dict | None | str = SAME_AS_LAST) -> dict:
        if profile_name != "replay" and not profile_registry.known(profile_name):
            raise ApiError(400, "unknown_profile",
                           f"profile must be replay or one of: {', '.join(engine.profile_names())}.")
        if scenario not in SCENARIOS:
            raise ApiError(400, "unknown_scenario", "scenario must be agree, disagree or omission.")
        version = self._version(version_id)
        context = self._from_documents(version["proposal_id"])
        eic_checks = None
        if context and eic_registry.is_eic(context["topic_id"]):
            # also covers re-runs and replays: the stored tick and the call checks apply to every run
            eic_checks = self.casi.eic_checks(version["proposal_id"], version_id)
            self.casi.protocol_for(version["proposal_id"])
            confirm_public = True
        if override == SAME_AS_LAST:  # running the same text again keeps the note
            with self.connect() as con:
                override = db.row(con, "SELECT o.action_required, o.needs_review FROM runs r LEFT JOIN "
                                       "run_overrides o ON o.run_id=r.id WHERE r.version_id=? "
                                       "ORDER BY r.started_at DESC LIMIT 1", (version_id,))
            if override and override["action_required"] is None:
                override = None
        with self.connect() as con:
            if db.row(con, "SELECT id FROM runs WHERE version_id=? AND status IN ('QUEUED','RUNNING')",
                      (version_id,)):
                raise ApiError(409, "run_in_progress", "A run for this version is already in progress.")
        if profile_name == "replay":
            sources = self.replay_sources(version_id)
            source = next((s for s in sources
                           if source_run_id in (None, s["source_run_id"])), None)
            if source is None:
                raise ApiError(409, "no_replay_source",
                               "No sealed run matches this exact text and framework. "
                               "Use Fake or Free live models.")
            return self._keep_checks(self._queue_replay(version, Path(source["run_dir"]), "replay", override),
                                     eic_checks)
        protocol = self.protocol_for(version["proposal_id"], version["protocol_id"])
        profile = self._build_profile(profile_name, scenario, version["protocol_id"])
        if profile_registry.needs_confirm_public(profile) and not confirm_public:
            raise ApiError(409, "confirm_public_required",
                           "Development models may keep what you send. Confirm the text is synthetic "
                           "or already public.")
        package = self.build_package(json.loads(version["package_json"]))
        return self._keep_checks(
            self._queue(version, package, protocol, profile, profile_name,
                        seed=random.SystemRandom().randrange(1, 2**31), providers=None, override=override),
            eic_checks)

    def _keep_checks(self, started: dict, checks: dict | None) -> dict:
        if checks:
            with self.connect() as con:
                con.execute("INSERT OR REPLACE INTO eic_run_checks VALUES (?,?,?)",
                            (started["run_id"], json.dumps(checks), db.now()))
        return started

    def _queue_replay(self, version: dict, source: Path, profile_name: str,
                      override: dict | None = None) -> dict:
        recorded = engine.load_recorded(source)
        ids = [e["id"] for e in engine.profile_evaluators(recorded["profile"])]
        chair = engine.profile_chair_model(recorded["profile"])
        if chair:
            ids.append(chair["id"])
        providers = engine.replay_providers(source, ids)
        return self._queue(version, recorded["package"], recorded["protocol"],
                           engine.without_limits(recorded["profile"]),
                           profile_name, seed=recorded["shuffle_seed"], providers=providers, override=override)

    def _queue(self, version, package, protocol, profile, profile_name, *, seed, providers,
               override: dict | None = None) -> dict:
        run_id = db.new_id("run")
        run_dir = self.settings.runs_dir / run_id
        self.settings.runs_dir.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.execute(
                "INSERT INTO runs (id, version_id, protocol_id, protocol_sha256, profile, status, "
                "shuffle_seed, run_dir, started_at) VALUES (?,?,?,?,?,'QUEUED',?,?,?)",
                (run_id, version["id"], version["protocol_id"], engine.protocol_sha256(protocol),
                 profile_name, seed, str(run_dir), db.now()))
            if override:
                con.execute("INSERT INTO run_overrides VALUES (?,?,?,?)",
                            (run_id, override["action_required"], override["needs_review"], db.now()))
        task = asyncio.get_running_loop().create_task(
            self._execute(run_id, package, protocol, profile, seed, providers))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return {"run_id": run_id, "status": "QUEUED"}

    def _set_run(self, run_id: str, **fields) -> None:
        columns = ", ".join(f"{name}=?" for name in fields)
        with self.connect() as con:
            con.execute(f"UPDATE runs SET {columns} WHERE id=?", (*fields.values(), run_id))

    async def _watch(self, run_id: str, run_dir: Path) -> None:
        last = None
        while True:
            await asyncio.sleep(0.5)
            try:
                stage, _ = results.progress(results.read_events(run_dir))
                if stage != last:
                    self._set_run(run_id, stage=stage)
                    last = stage
            except Exception as exc:  # progress is best effort; the run must go on
                log.warning("could not read progress of %s: %s", run_id, exc)

    async def _execute(self, run_id, package, protocol, profile, seed, providers) -> None:
        try:
            async with self.semaphore:
                self._set_run(run_id, status="RUNNING")
                watcher = asyncio.create_task(self._watch(run_id, self.settings.runs_dir / run_id))
                try:
                    kwargs = {"run_id": run_id, "shuffle_seed": seed}
                    if providers is not None:
                        kwargs["providers"] = providers
                    outcome = await engine.run_pipeline(
                        package, protocol, profile, self.settings.runs_dir, **kwargs)
                finally:
                    watcher.cancel()
                self._store_result(run_id, Path(outcome.run_dir), protocol)
        except asyncio.CancelledError:
            self._set_run(run_id, status="FAILED", error="server stopped", finished_at=db.now())
            raise
        except Exception as exc:
            message = _redact(f"{type(exc).__name__}: {exc}")
            log.error("run %s failed: %s", run_id, message)
            self._set_run(run_id, status="FAILED", error=message, finished_at=db.now())

    def _store_result(self, run_id: str, run_dir: Path, protocol) -> None:
        consensus = results.read_json(run_dir / "consensus" / "consensus.json")
        chair_estimate = potential.take(consensus)  # also keeps that line out of what people read
        if chair_estimate:
            consensus["potential_estimate"] = chair_estimate
        framework = engine.framework_summary(protocol)
        evaluations = results.final_evaluations(run_dir)
        total = results.totals(consensus, framework, evaluations)
        axes = {c["id"] for c in framework["criteria"]}
        status = "VALID" if consensus.get("status") == "VALID" else "INVALID"
        recommendation = consensus.get("final_recommendation")
        if eic.is_eic_protocol(framework["protocol_id"]):  # arithmetic in code, not the Chair's choice
            reported = eic.report(engine.to_plain(protocol), evaluations, consensus, None)
            total = {"total_median": reported["total"], "total_mean": reported["total"]}
            recommendation = reported["outcome"]
        stage, _ = results.progress(results.read_events(run_dir))
        confidence = consensus.get("confidence")
        with self.connect() as con:
            con.execute(
                "INSERT INTO run_results VALUES (?,?,?,?,?,?,?,?)",
                (run_id, json.dumps(consensus, ensure_ascii=False),
                 recommendation if status == "VALID" else None,
                 total["total_median"], total["total_mean"],
                 None if confidence is None else str(confidence),
                 consensus.get("pcs"), consensus.get("rounds_used")))
            for eid, evaluation in evaluations.items():
                for axis, score in results.score_map(evaluation.get("scores"), axes).items():
                    con.execute("INSERT INTO run_scores VALUES (?,?,?,?,?)",
                                (run_id, eid, axis, evaluation.get("round", 1), score))
            con.execute("UPDATE runs SET status=?, stage=?, run_dir=?, finished_at=? WHERE id=?",
                        (status, stage, str(run_dir), db.now(), run_id))

    def run_row(self, run_id: str) -> dict:
        with self.connect() as con:
            found = db.row(
                con, "SELECT r.*, v.version, v.proposal_id FROM runs r "
                     "JOIN proposal_versions v ON v.id=r.version_id WHERE r.id=?", (run_id,))
        if not found:
            raise not_found("run", run_id)
        return found

    def _evaluators(self, run: dict) -> list[dict]:
        run_dir = Path(run["run_dir"])
        try:
            profile = engine._read_inputs_file(run_dir, "profile")
            if profile is None:
                if run["profile"] in ("replay", "recorded") or not profile_registry.known(run["profile"]):
                    return []
                profile = engine.load_profile(run["profile"])
            return [{k: e[k] for k in ("id", "provider", "model", "is_chair")}
                    for e in engine.profile_evaluators(profile)]
        except Exception as exc:
            log.warning("could not read evaluators of %s: %s", run["id"], exc)
            return []

    def _header(self, run: dict) -> dict:
        with self.connect() as con:
            proposal = db.row(con, "SELECT * FROM proposals WHERE id=?", (run["proposal_id"],))
            override = db.row(con, "SELECT action_required FROM run_overrides WHERE run_id=?", (run["id"],))
        return {
            "structure_note": override_note(override["action_required"]) if override else None,
            "run_id": run["id"], "status": run["status"], "profile": run["profile"],
            "recorded": run["profile"] == "recorded",
            "development": True,  # every profile in this demo is a development profile
            "error": run["error"], "version": run["version"], "version_id": run["version_id"],
            "proposal_id": run["proposal_id"], "protocol_id": run["protocol_id"],
            "proposal_title": proposal["title"],
            "flow": "documents" if self._from_documents(proposal["id"]) else "sample",
            **{f"{k}_title": v for k, v in self.titles(proposal).items()},
        }

    def run_status(self, run_id: str) -> dict:
        run = self.run_row(run_id)
        events = results.read_events(Path(run["run_dir"]))
        stage, round_no = results.progress(events)
        return {**self._header(run), "stage": stage or run["stage"], "round": round_no,
                "evaluators": self._evaluators(run), "events": events}

    def _finished(self, run_id: str) -> tuple[dict, dict]:
        run = self.run_row(run_id)
        with self.connect() as con:
            found = db.row(con, "SELECT consensus_json FROM run_results WHERE run_id=?", (run_id,))
        if not found:
            raise ApiError(409, "run_not_complete", f"Run {run_id} has no result (status {run['status']}).")
        return run, json.loads(found["consensus_json"])

    def run_result(self, run_id: str) -> dict:
        run, consensus = self._finished(run_id)
        used = engine._read_inputs_file(Path(run["run_dir"]), "protocol")  # what this run really used
        protocol = engine.load_protocol(used or run["protocol_id"])
        framework = engine.framework_summary(protocol)
        view = results.result_view(Path(run["run_dir"]), consensus, framework, self._evaluators(run))
        if eic.is_eic_protocol(framework["protocol_id"]):
            with self.connect() as con:
                kept = db.row(con, "SELECT checks_json FROM eic_run_checks WHERE run_id=?", (run_id,))
            reported = eic.report(engine.to_plain(protocol), results.final_evaluations(Path(run["run_dir"])),
                                  consensus, json.loads(kept["checks_json"]) if kept else None)
            view["programme_result"] = reported
            view["final_recommendation"] = reported["outcome"]
            view["indicative"] = {"total_median": reported["total"], "total_mean": reported["total"],
                                  "threshold": None}
            current = {c["axis_id"]: c["score"] for c in reported["criteria"]}
            total, weights = reported["total"], {c["axis_id"]: c["weight"] for c in reported["criteria"]}
        else:
            current = {c["axis_id"]: c["median"] for c in view["criteria"] if c["median"] is not None}
            total = view["indicative"]["total_median"]
            summed = "sum" in str(framework.get("aggregation") or "").lower()
            weights = {axis: 1.0 if summed else 1.0 / len(current) for axis in current}
        view["potential"] = potential.estimate(consensus.get("potential_estimate") or {}, current, total,
                                               framework["scale"], weights) if run["status"] == "VALID" else None
        casi = getattr(self, "casi", None)
        view["identity"] = casi.proposal_identity(run["version_id"]) if casi else None
        return {**self._header(run), "framework": framework, **view,
                "cost": profile_registry.run_cost(Path(run["run_dir"])),
                "traceability": self._traceability(engine.to_plain(protocol))}

    @staticmethod
    def _traceability(protocol: dict) -> dict | None:
        """Framework status, sources and hashes, for protocols built from official documents."""
        provenance = protocol.get("provenance") or {}
        if "sources" not in provenance:
            return None
        return {"status": provenance["status"], "framework_id": provenance.get("framework_id"),
                "topic_id": provenance.get("topic_id"), "topic_sha256": provenance.get("topic_sha256"),
                "sources": json.loads(provenance["sources"]),
                "warnings": json.loads(provenance.get("checks") or "{}").get("warnings", []),
                "rules": [json.loads(r) for r in dict.fromkeys(
                    ref for d in protocol["dimensions"] for ref in d.get("source_refs", []))
                    if r.startswith("{")]}

    def report_html(self, run_id: str) -> str:
        run = self.run_row(run_id)
        path = Path(run["run_dir"]) / "report" / "report.html"
        if not path.exists():
            raise ApiError(404, "no_report", "This run has no report.")
        page = path.read_text(encoding="utf-8")
        page = potential.strip_report(page)
        note = self._header(run)["structure_note"]
        if note:  # added when shown; the sealed file on disk is not changed
            page = re.sub(r"<body[^>]*>", lambda m: f"{m.group(0)}<p><strong>{note}</strong></p>", page, count=1)
        return page

    def verify(self, run_id: str) -> dict:
        run, _ = self._finished(run_id)
        problems = engine.verify_run(Path(run["run_dir"]))
        return {"intact": not problems, "problems": problems}

    # ---- demo pack ------------------------------------------------------------

    def load_demo_pack(self) -> dict:
        folders = [self.settings.demo_dir / "v1", self.settings.demo_dir / "v2"]
        if not all((f / "inputs").is_dir() for f in folders):
            raise ApiError(409, "demo_pack_missing",
                           "No recorded demo pack. Copy two sealed run folders to "
                           "demo_runs/v1 and demo_runs/v2.")
        recorded = [engine.load_recorded(f) for f in folders]
        hashes = {engine.protocol_sha256(r["protocol"]) for r in recorded}
        if len(hashes) != 1:
            raise ApiError(409, "protocols_differ", "The two recorded runs use different frameworks.")
        protocol_id = engine.to_plain(recorded[0]["protocol"])["protocol_id"]
        call = next((c for c in self.catalogue.data["calls"]
                     if c.get("protocol_id") == protocol_id), None)
        if call is None:
            raise ApiError(409, "unknown_call", f"No catalogue call uses protocol {protocol_id}.")
        with self.connect() as con:
            proposal_id = self._insert_proposal(
                con, f"{recorded[0]['package'].title} (recorded demo)", call,
                call["topics"][0]["topic_id"], call["destinations"][0]["destination_id"], protocol_id)
            version_ids = [self._insert_version(con, proposal_id, i, r["package"], "Recorded demo pack")
                           for i, r in enumerate(recorded, start=1)]
        run_ids = [self._queue_replay(self._version(vid), folder, "recorded")["run_id"]
                   for vid, folder in zip(version_ids, folders)]
        return {"proposal_id": proposal_id, "run_ids": run_ids}
