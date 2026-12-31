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

## How the compatibility check works

The check is plain code, not a model. It never changes scores and never drops text from your draft.
It compares your draft with the official Part B template of the chosen topic:

1. **Reading the draft.** In a `.docx` file, Word's heading styles are used. In a PDF, fonts and positions are
   used to separate headings from footnotes, page headers, lists and body text, and to split a heading from a
   sentence that starts on the same line. **A `.docx` file is read more accurately**; a PDF is needed to count
   pages.
2. **Reading the template.** Each section and table is mandatory, optional or conditional. "Optional" and
   "conditional" are used only when the template's own sentence says so, and that sentence is shown.
3. **Matching.** Headings are matched in document order, by title first. A matching number alone is accepted only
   when the headings around it agree.

### The four statuses

| Status | Meaning | Evaluation |
|---|---|---|
| Passed | Nothing found | allowed |
| Warning | Different wording or order, template instructions left in | allowed |
| Needs your review | CASI cannot be sure: conditional table, uncertain match, Word page count, unknown page limit | allowed after you tick that you reviewed them |
| Action needed | A mandatory section or table is missing or empty, the PDF is over the page limit, or the draft is unreadable | **blocked** |

A wrong "Action needed" for a section can be fixed with "Which heading in your draft is this?". For a table,
make sure its caption starts with its label (for example `Table 3.1b`).

### Correcting a match

Choose the heading under the item, or under "Sections and matches". The choice is stored for that exact draft
file and template, and used again on the next check. Optional, conditional and uncertain sections can also be
marked as not applying to you.

### Model suggestions (optional, off)

Set `CASI_SEMANTIC_MATCH=1` in `.env` (it needs `MESH_API_KEY`). A button then appears that, after your
confirmation, sends **only section and heading titles** to one Mesh model. A suggestion is shown as "Needs your
review" and does nothing until you accept it. **Tested with simulated responses only.**

### Looking into a result

    python tools/compat_debug.py your_draft.pdf data\sources\<the stored template file>

It prints the headings found, the lines rejected and why, what each template item requires, and each matching
decision. It prints headings and short line starts, so read it before sharing it.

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
- [ ] A complete synthetic draft can be evaluated after review; one without Impact is blocked.
- [ ] A free-model run is not possible without the synthetic-or-public confirmation.
- [ ] The run's `runs/<id>/inputs/protocol.json` is the framework built from the call.
- [ ] With `$env:CASI_OFFLINE = "1"` the stored topic still works.
- [ ] After restarting the API, the application, draft, check and result are still there.

## Known limitations

- The EU portal search service and the download addresses are not a documented interface.
- Reading criteria, aspects and topics depends on the layout of the PDFs.
- The check can still misread a layout. Use "Which heading in your draft is this?" or a `.docx` file.
- Tables drawn in a PDF are mostly recognised by their captions, not their contents.
- Whether a conditional table applies (for example the 15% equipment rule) is never decided for you.
- Page limits are only checked for PDF drafts.
- Score descriptors are not verified against the official evaluation form.
- Call-specific rules (for example award exceptions) are shown, not applied.
- Part A, administrative eligibility, supporting annexes and the "Improve" step are not included.
- Accuracy compared with human evaluators has not been measured.

## EIC Pathfinder Open: 2025, 2026 and the first stage of 2027

| Call | Proposal | Criteria: pass mark, weight | Pages | Reviewers combined by | Extra documents |
|---|---|---|---|---|---|
| `HORIZON-EIC-2025-PATHFINDEROPEN-01` | full, sections 1-3 | Excellence 4, 60%; Impact 3.5, 20%; Implementation 3, 20% | 20 | median | none |
| `HORIZON-EIC-2026-PATHFINDEROPEN-01` | full, sections 1-3 | Excellence 4, 50%; Impact 3.5, 30%; Implementation 3, 20% | 22 | average | detailed budget table |
| `HORIZON-EIC-2027-PATHFINDEROPEN-01` | stage 1, sections 1-2 | Excellence 4, 60%; Impact 4, 40% | 10 | average | letters of commitment |

Every other identifier starting with `HORIZON-EIC` is refused; none is scored with Horizon rules. The 2025 and
2026 IDs are also recognised without the final `-01`.

**Screens.** The upload screen carries a first-pass note and a confidentiality and disclaimer statement (no
tick box). The confirmation screen asks nothing extra for any call. Letters of commitment, budget tables and the
number of organisations are not requested; other mandatory conditions are assumed to be met, and the only
eligibility line a result can show is pages left out over the page limit. The Part B must be a PDF. The result
and both downloadable reports show the proposal name and acronym when the first pages state them
(`Acronym`, `Proposal title`).

**What models see.** Pages before the Excellence heading (a Portal PDF's administrative forms) and a trailing
receipt page are not sent, and e-mail addresses are removed. Names written inside Part B are sent.

**Rules.** `data/programmes/eic/pathfinder-open-*.yaml` holds each call's criteria, pass marks, weights, page
limit, minimum consortium and deadline, with a page and quotation from that year's Work Programme. They were
checked against **text copies**. Check them against an official PDF with:

    python -m api.programmes.check path\to\EIC-Work-Programme-2026.pdf 2026

(leave out the year for 2027). Changes to a Work Programme are not detected automatically.

**Score.** Five evaluators score each criterion. Code combines the five (table above) and takes the weighted
sum. Each pass mark applies to that criterion's own figure. The Chair deliberates and writes; it gives no
number and does not decide the outcome. The real process also has an evaluation committee that can change the
score; this app does not imitate it. The 0-5 anchor wording in the prompts is Pentagent's own. Half-point steps
are stated by the Work Programme for 2027 only; for 2025 and 2026 they are this app's choice.

**Eligibility.** Letters and budget tables are counted, never read and never sent to a model. A missing document
does not stop the run; the result says so. A full set never means "eligible". Countries are not checked. The
page limit is measured from the Excellence heading to the end of the last limited section; a heading such as
"Annex" or "4. Ethics" ends section 3. Pages over the limit are not assessed. If the headings are not found, the
result says the limit was not checked. The 2025 and 2026 deadlines have passed, so those results are practice.

**Not available.** The official Part B templates, the 2027 second stage, other EIC schemes, the
section-by-section improve screen for EIC runs.

**Confidential material.** Do not upload confidential applications, financial files or IP files. Files are
stored unencrypted on this computer, and the proposal text goes to development model services that may keep it.

## Estimated potential score

The result page shows one extra figure: the total the Chair estimates the proposal could reach if the
weaknesses fixable by revising the text were fixed. The Chair gives it inside its existing answer (no extra
model call), per criterion; code applies the weights, never goes above the scale or below the current score,
and shows nothing when the Chair gave none. It is a model's estimate, not a validated prediction.
