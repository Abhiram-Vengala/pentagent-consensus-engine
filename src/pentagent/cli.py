"""CLI: pentagent validate-package | run | verify | replay | check-protocol"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer

from pentagent.audit.store import verify_run
from pentagent.config import Profile, load_profile
from pentagent.envfile import load_env
from pentagent.orchestration.runner import load_run_inputs, run_pipeline
from pentagent.protocol import HOME, load_protocol
from pentagent.providers.replay import ReplayProvider
from pentagent.schemas import InformationPackage
from pentagent.validation.package import check_package

app = typer.Typer(add_completion=False, help="Pentagent consensus engine (CASI Phase 1)")


def _load_pkg(path: Path) -> InformationPackage:
    return InformationPackage.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


@app.command("check-protocol")
def check_protocol(protocol: str = "grant-v1.0") -> None:
    """Load and validate a protocol bundle."""
    p = load_protocol(protocol)
    typer.echo(f"{p.protocol_id} v{p.protocol_version}: {len(p.dimensions)} {p.axis_noun_plural}, sha256 {p.sha256()[:12]}")
    if p.has_criteria_rules:
        sc = p.scale
        typer.echo(f"  scale {sc.min:g}-{sc.max:g} step {sc.step:g} | overall = {p.scoring.aggregation}"
                   + (f" | overall threshold {p.scoring.overall_threshold:g}" if p.scoring.overall_threshold is not None else ""))
        for d in p.dimensions:
            thr = f"threshold {d.threshold:g}" if d.threshold is not None else "no threshold"
            typer.echo(f"  - {d.id}: {thr}, weight {d.weight:g}, {len(d.aspects)} aspects")
    if p.provenance:
        typer.echo("  provenance: " + ", ".join(f"{k}={v}" for k, v in p.provenance.items() if k == "status"))


@app.command("validate-package")
def validate_package(package: Path) -> None:
    """Hash, size, token estimate and prompt-injection scan."""
    rep = check_package(_load_pkg(package))
    typer.echo(f"sha256 {rep.sha256[:16]} | {rep.sections} sections | {rep.chars} chars | ~{rep.est_tokens} tokens")
    for p in rep.problems:
        typer.echo(f"PROBLEM: {p}")
    for h in rep.injection_hits:
        typer.echo(f"WARNING possible instruction in package: '{h}'")
    raise typer.Exit(0 if rep.ok else 1)


@app.command()
def run(
    package: Path,
    protocol: str = typer.Option("grant-v1.0"),
    profile: str = typer.Option("fake", help="profiles/<name>.yaml (fake | dev-free | prod)"),
    runs_dir: Path = typer.Option(HOME / "runs"),
) -> None:
    """Run the full Pentagent pipeline and seal an audit record."""
    load_env()
    pkg = _load_pkg(package)
    rep = check_package(pkg)
    if not rep.ok:
        typer.echo("package problems: " + "; ".join(rep.problems))
        raise typer.Exit(1)
    for h in rep.injection_hits:
        typer.echo(f"WARNING possible instruction in package: '{h}'")
    res = asyncio.run(run_pipeline(pkg, load_protocol(protocol), load_profile(profile), runs_dir))
    c = res.consensus
    typer.echo(f"run {res.run_id}: {c.status}")
    if c.status == "VALID":
        typer.echo(
            f"mean {c.overall.mean:.2f} | SD {c.overall.sd:.2f} | CV {c.overall.cv:.1%} | PCS {c.pcs:.2f} | "
            f"confidence {c.confidence} | cycles {c.rounds_used - 1} | recommendation: {c.final_recommendation}"
        )
        for dim, t in c.thresholds.items():
            typer.echo(f"threshold {dim}: median {t.median:g} vs {t.threshold:g} -> {t.status} "
                       f"({t.n_meeting} at or above, {t.n_below} below)")
        if c.indicative and c.indicative.overall_threshold is not None:
            ind = c.indicative
            typer.echo(f"total: median {ind.median_total:g} vs {ind.overall_threshold:g} "
                       f"({'meets' if ind.median_total_meets else 'below'}) - indicative, not an official result")
    else:
        for r in c.invalid_reasons:
            typer.echo(f"INVALID: {r}")
    typer.echo(f"report: {res.run_dir / 'report' / 'report.html'}")
    if c.is_development:
        typer.echo("NOTE: development profile - not valid for protocol validation.")


@app.command()
def verify(run_dir: Path) -> None:
    """Check a sealed run for tampering."""
    problems = verify_run(run_dir)
    if problems:
        for p in problems:
            typer.echo(f"TAMPER/INTEGRITY: {p}")
        raise typer.Exit(1)
    typer.echo("sealed run intact")


@app.command()
def replay(run_dir: Path, runs_dir: Path = typer.Option(HOME / "runs")) -> None:
    """Re-run the pipeline from stored responses (zero API calls) and compare results."""
    pkg, proto, cfg = load_run_inputs(run_dir)
    profile = Profile.model_validate(json.loads((Path(run_dir) / "inputs/profile.json").read_text(encoding="utf-8")))
    providers = {e.id: ReplayProvider(run_dir, e.id) for e in profile.model_configs()}

    async def _no_sleep(_: float) -> None:
        return None

    res = asyncio.run(
        run_pipeline(pkg, proto, profile, runs_dir, shuffle_seed=cfg["shuffle_seed"], providers=providers,
                     sleep=_no_sleep)
    )
    original = json.loads((Path(run_dir) / "consensus/consensus.json").read_text(encoding="utf-8"))
    new = json.loads(res.consensus.model_dump_json())
    keys = ["status", "overall", "pcs", "pci", "confidence", "final_recommendation", "evaluator_overall",
            "per_dimension", "triggers", "rounds_used"]
    diffs = [k for k in keys if original.get(k) != new.get(k)]
    if diffs:
        typer.echo(f"REPLAY MISMATCH in: {', '.join(diffs)}")
        raise typer.Exit(1)
    typer.echo(f"replay identical on {len(keys)} result fields (new run {res.run_id}, 0 API calls)")


if __name__ == "__main__":
    app()
