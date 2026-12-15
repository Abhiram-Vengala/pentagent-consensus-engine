# CASI application: install, run, check

Choose a Horizon Europe topic, let CASI fetch its rules, upload your Part B draft, pass the
structure check, and evaluate it with the Pentagent engine. Results are indicative, not an official
evaluation.

## Install (Windows 11, PowerShell, Python 3.11+, Node 20)

From the repository root:

    python install_AE.py                       # only if you received the installer
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -e ".[dev]"
    pip install -r requirements-api.txt
    python -m pytest -q
    cd frontend
    npm ci
    npm run build
    cd ..

If PowerShell refuses to run `Activate.ps1`:
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`.

## Run

Window 1, repository root, virtual environment active:

    uvicorn api.main:app --port 8000

Window 2:

    cd frontend
    npm run dev

Open http://localhost:5173 (not 127.0.0.1, which the API refuses).

The API has no login. Keep it on this computer (do not start it with `--host 0.0.0.0`).

## Check the live sources first

The automatic download and reading of the official documents has only been tested on synthetic
documents. Run this once on your computer:

    python tools/live_check.py HORIZON-CL3-2026-02-CS-ECCC-01

It writes `live_check_report.txt`. Compare every quoted number, aspect and template section with the
PDFs. If something failed or is wrong, that report is what is needed to fix it.
`python tools/probe_sedia.py` records what the portal search service really returns.

## When a source cannot be fetched

- Work programme: after a failed search, the first screen offers an upload.
- General Annexes: the confirm screen offers an upload.
- Part B template: the proposal screen offers an upload. The public template is for information;
  the binding one is in the submission system.

An uploaded file takes priority over a download for the same period, and is labelled
"Uploaded by you". Upload again to replace it.

## Mesh basic models (development)

The "Mesh basic (development)" choice sends the draft to five low-cost models through one
OpenAI-compatible endpoint (`https://api.meshapi.ai/v1`), using one key:

1. Put `MESH_API_KEY=...` in `.env` (never in the frontend, never committed).
2. Run `python tools/mesh_check.py`. It checks the key, the five model IDs and their prices, and makes one
   tiny call per model (a fraction of a cent). Add `--no-calls` to only read the free model listing.
3. Start the app and choose "Mesh basic (development)". The app asks you to confirm that the text is
   synthetic or already public, because Mesh's data-retention terms have not been checked.

The models are listed in `profiles/mesh-basic.yaml` (qwen3.8-flash, glm-5.3-flash, deepseek-v4.1-flash,
gpt-6-luna, claude-haiku-5.5 as chair-independent fifth evaluator). The prices in that file come from the
`/v1/models` listing of 2026-12-14 and drive the "Estimated model cost" line on the result screen, which is
computed from the token counts of each call and is an estimate, not an invoice. To change models or add a tier
(mixed, premium), copy the file and edit it: any `profiles/*.yaml` appears in the menu. No code changes.

Status: tested with simulated responses only. Run `tools/mesh_check.py` before trusting it.

## Free live models (older profile)

Set `GEMINI_API_KEY`, `GROQ_API_KEY` and `OPENROUTER_API_KEY` (environment or `.env`, never in the
frontend). Only synthetic or already public text may be sent; the app asks you to confirm that.
A full Part B can exceed free-tier token limits. This profile is hidden from the menu unless `VITE_DEV_TOOLS=1`.

## Settings

See `.env.casi.example`. The frontend settings are in `frontend/.env.example`
(`VITE_DEV_TOOLS=1` shows the sample proposals and the demo pack).

## Data

`data/casi.db`, `data/sources/` (official documents by SHA-256), `data/opportunities/snapshot/`,
`data/uploads/` (your drafts), `runs/` (sealed runs, which contain the proposal text). All stay on
your computer and are not committed by git.

## Acceptance checklist

- [ ] `python -m pytest -q` passes and `npm run build` succeeds.
- [ ] `tools/live_check.py` ends with a READY job, and its quotes match the PDFs.
- [ ] Topic ID, portal URL and call ID `HORIZON-CL3-2026-02-CS-ECCC` lead to the same topic.
- [ ] The framework card shows the three criteria, thresholds 3 and 10, scale, stage, sources,
      "Auto-extracted, not yet verified", and quotes on the verification screen.
- [ ] The rules panel shows the topic's award exception.
- [ ] The template was fetched, or its upload slot with a link is shown.
- [ ] A complete synthetic draft passes; one without Impact is flagged and blocked until confirmed.
- [ ] A free-model run is not possible without the synthetic-or-public confirmation.
- [ ] The run's `runs/<id>/inputs/protocol.json` is the framework built from the call.
- [ ] With `$env:CASI_OFFLINE = "1"` the stored topic still works.
- [ ] After restarting the API, the application, draft, check and result are still there.

## Known limitations

- The EU portal search service and the download addresses are not a documented interface.
- Reading criteria, aspects and topics depends on the layout of the PDFs.
- Template reading can report a section as missing although it is there. Check the list of
  expected sections.
- Page limits are only checked for PDF drafts.
- Score descriptors are not verified against the official evaluation form.
- Call-specific rules (for example award exceptions) are shown, not applied.
- Part A, administrative eligibility, supporting annexes and the "Improve" step are not included.
- Accuracy compared with human evaluators has not been measured.
