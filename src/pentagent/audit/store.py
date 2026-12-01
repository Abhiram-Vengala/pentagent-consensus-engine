"""Append-only, hash-chained audit store (one folder per run) with a sealed manifest.

runs/<run_id>/
  inputs/package.json  inputs/protocol.json  inputs/profile.json  inputs/prompts/*.md
  events.jsonl                     hash-chained event log
  calls/NNNN_<evaluator>.json      every request/response/error, in order
  evaluations/<evaluation_id>.json one file per validated evaluation (never overwritten)
  consensus/metrics.json chair.json consensus.json
  report/report.{md,html}
  MANIFEST.json                    sha256 of every file + event-chain head (written by seal())
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from pentagent.schemas import canonical_json, sha256_text

GENESIS = "0" * 64


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RunStore:
    def __init__(self, root: Path, run_id: str):
        self.run_id = run_id
        self.dir = Path(root) / run_id
        self.dir.mkdir(parents=True, exist_ok=False)
        self._head = GENESIS
        self._seq = 0
        self._call_seq = 0

    # ------------------------------------------------------------------ files
    def write(self, rel: str, content: str | dict | list) -> Path:
        p = self.dir / rel
        if p.exists():
            raise FileExistsError(f"audit file already exists (append-only): {rel}")
        p.parent.mkdir(parents=True, exist_ok=True)
        text = content if isinstance(content, str) else json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False)
        p.write_text(text, encoding="utf-8")
        return p

    def write_or_replace(self, rel: str, content: str | dict | list) -> Path:
        """For derived artefacts (reports/metrics) that are recomputed before sealing."""
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        text = content if isinstance(content, str) else json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False)
        p.write_text(text, encoding="utf-8")
        return p

    def next_call_seq(self) -> int:
        self._call_seq += 1
        return self._call_seq

    # ------------------------------------------------------------------ events
    def event(self, type_: str, **data) -> None:
        self._seq += 1
        rec = {"seq": self._seq, "ts": now(), "type": type_, "data": data, "prev": self._head}
        rec["hash"] = sha256_text(canonical_json({k: v for k, v in rec.items() if k != "hash"}))
        self._head = rec["hash"]
        with (self.dir / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------------ seal / verify
    def seal(self) -> dict:
        files = {}
        for p in sorted(self.dir.rglob("*")):
            if p.is_file() and p.name != "MANIFEST.json":
                files[str(p.relative_to(self.dir))] = sha256_text(p.read_text(encoding="utf-8"))
        manifest = {"run_id": self.run_id, "sealed_at": now(), "event_head": self._head, "files": files}
        manifest["root_hash"] = sha256_text(canonical_json({"head": self._head, "files": files}))
        (self.dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        return manifest


def verify_run(run_dir: Path) -> list[str]:
    """Return a list of integrity problems (empty = sealed run is intact)."""
    run_dir = Path(run_dir)
    problems: list[str] = []
    mf = run_dir / "MANIFEST.json"
    if not mf.exists():
        return ["MANIFEST.json missing (run not sealed)"]
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    actual = {}
    for p in sorted(run_dir.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json":
            actual[str(p.relative_to(run_dir))] = sha256_text(p.read_text(encoding="utf-8"))
    for rel, h in manifest["files"].items():
        if rel not in actual:
            problems.append(f"missing file: {rel}")
        elif actual[rel] != h:
            problems.append(f"modified file: {rel}")
    for rel in actual:
        if rel not in manifest["files"]:
            problems.append(f"unexpected file: {rel}")
    prev = GENESIS
    ev = run_dir / "events.jsonl"
    if ev.exists():
        for line in ev.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            body = {k: v for k, v in rec.items() if k != "hash"}
            if rec["prev"] != prev or sha256_text(canonical_json(body)) != rec["hash"]:
                problems.append(f"event chain broken at seq {rec['seq']}")
                break
            prev = rec["hash"]
        if prev != manifest["event_head"]:
            problems.append("event head does not match manifest")
    return problems
