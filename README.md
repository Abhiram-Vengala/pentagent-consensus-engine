# Pentagent engine (CASI Phase 1)

Standalone multi-agent consensus engine: 5 independent LLM evaluations -> deterministic statistics ->
trigger rules -> anonymised Chair deliberation -> consensus report + sealed, hash-chained audit record.
No UI, no Horizon Europe logic (those are Phases 2-3). See the project docs for the blueprint.

## Quick start ($0, no API keys)
    pip install -e ".[dev]"            # or: export PYTHONPATH=src
    pytest                              # 63 tests, no network
    python -m pentagent validate-package data/sample_packages/synthetic_grant_01.json
    python -m pentagent run data/sample_packages/synthetic_grant_01.json --profile fake
    python -m pentagent verify runs/<run_id>      # tamper check
    python -m pentagent replay runs/<run_id>      # re-run from stored responses, 0 API calls

## Funding programmes (CASI web app)
Horizon Europe, plus EIC Pathfinder Open 2025, 2026 and the first stage of 2027. See `docs/CASI_APP.md`.

## Profiles
- `profiles/fake.yaml`      deterministic fake providers (tests, daily development)
- `profiles/dev-free.yaml`  free-tier slate (Gemini / Groq / Mistral / OpenRouter). Needs keys in `.env`
                            (copy `.env.example`). Adapters are NOT yet run live; model IDs must be verified.
- `profiles/prod.yaml`      to be created when switching to paid models (see Dev_vs_Production_Change_Log)
Runs under a development profile are stamped "DEVELOPMENT RUN - NOT VALID FOR PROTOCOL VALIDATION".

## Layout
    protocols/   versioned protocol bundle (dimensions, thresholds, ddof, trigger rules, recommendation order)
    prompts/     versioned prompt files, content-hashed into every audit record
    src/pentagent/
      schemas.py        wire models (LLM output) + stored models
      consensus/        stats.py (CV, PCS, PCI, DCI, ICC), triggers.py, engine.py   <- pure, deterministic
      validation/       business rules + verbatim evidence-quote check + package pre-checks/injection scan
      providers/        base, fake, replay, openai_compat (Groq/Mistral/OpenRouter/xAI/OpenAI), gemini, ratelimit
      agents/           caller.py (retry/repair/audit policy), manager.py (parallel evaluators, Chair)
      orchestration/    runner.py state machine
      audit/            store.py (append-only files, hash-chained events, sealed MANIFEST)
      reports/          Markdown + HTML renderers
      cli.py
    tests/       unit, property (hypothesis), fault-injection, independence, replay, tamper tests

## Design rules enforced in code (and tested)
- Overall scores are computed in code; the LLM's self-reported score is only cross-checked.
- Chair sees anonymised, shuffled evaluations and cannot change scores.
- Evaluators never see each other's output; repairs only mention the evaluator's own errors.
- Fewer than 5 valid evaluations -> consensus INVALID (RFC 6.3.6). Max one review cycle.
- Every call (including failures) is recorded; sealed runs are tamper-evident and replayable.

## Engine v1.1 (CASI Phase 2 groundwork)

Backward compatible: `grant-v1.0` runs are byte-identical to v1.0 (pinned by `tests/test_research_regression.py`).

- Protocols may set a stepped scale (`step: 0.5`), per-axis `threshold`, `weight`, `aspects`, `source_refs`, a `scoring` block
  (sum or mean, overall threshold, per-axis triggers A1-A3), their own prompt files, `axis_noun` and `provenance`.
- Thresholds and weights are applied by code, never by an LLM. Results appear as `thresholds` and `indicative`
  in the consensus result and report, labelled as not an official evaluation result.
- A protocol can be built from a mapping (`load_protocol(dict)`), so one can be generated per call.
- Seed protocol `protocols/horizon-ria-v1.0.yaml` (RIA, three criteria, 0-5 in half marks, thresholds 3 and 10) with a
  synthetic package. **It is an unverified draft**: the scale descriptors for marks 1-4 and the wording of the
  assessment aspects must be checked against the call's official documents before any real use. Reports say so.
- Free-tier or development models: synthetic or public data only.