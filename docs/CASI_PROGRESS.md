# CASI compatibility rebuild: progress

Starting point: commit 12bfde2 on main, 192 tests passing, frontend builds (Linux, Python 3.13, Node 22).

| Stage | Content | Status | Tests |
|---|---|---|---|
| 0 | Baseline and debug tool | done | 193 |
| 1 | Layout-aware extraction | done | 206 + 1 optional |
| 2 | Template schema and parsing | done | 210 + 1 optional |
| 3 | Matching | done | 217 + 1 optional |
| 4 | Validators and report | done | 221 + 1 optional |
| 5 | Manual mapping | done | 224 + 1 optional, frontend builds |
| 6 | Model suggestions (off by default) | done | 228 + 1 optional; simulated responses only |
| 7 | Fixtures, docs, delivery | done | 229 + 1 optional, frontend builds |

Decisions taken (the defaults): D1 pypdf only; D2 build, off by default; D3 difflib, no RapidFuzz.

## Before (old check on the real 45-page draft)

The exact wording of the official template could not be fetched here, so the template was a synthetic
stand-in with the headings and the 3.1g / 3.1h sentences supplied for this work.

- 45 pages, 90 "headings", 0 tables.
- Result `action_required`: 3 action items (tables 3.1b, 3.1g, 3.1h), 50 warnings.
- False: "1 Excellence" shown as "Enhanced security" (page 8); 1.1 reported out of order; footnotes and
  list items reported as extra headings; 3.1b reported missing.

## Deviations from the brief (and why)

- Stage 2: for a numbered **section**, a phrase such as "where relevant" only makes it conditional when the
  sentence is about the section itself. Read over the whole instruction text it would mark mandatory
  sections (for example Methodology) as conditional and hide a truly missing one. **Tables** are classified
  from their whole span, as the brief asks.

## After (Stage 4 check on the same draft and stand-in template)

`needs_review`: 0 action, 2 review (tables 3.1g and 3.1h, each with the quoted sentence), 0 warnings,
15 items passed. All sections except the optional 2.3 matched, exactly, on pages 1, 4, 13, 25, 34, 43.

## CASI tests changed on purpose (Stage 4)

The gate now follows the brief: "action required" cannot be ticked past, "needs review" must be
acknowledged, and an uncountable Word page limit is "needs review".

- `tests/test_upload_api.py`: `test_end_to_end_...`, `test_gate_needs_acknowledgement_...`,
  `test_missing_template_can_be_uploaded_by_hand`
- `tests/test_mesh.py`: `test_mesh_without_key_or_confirmation_is_refused`,
  `test_dev_free_still_asks_for_its_own_keys`

Stage 5 note: the draft versions the brief calls `{vid}` are the uploaded draft documents (evaluation
versions only exist after a run). No new permission checks exist beyond the Origin check: the app has no login.

## Stage 7

A contents list at the start of a draft no longer takes the place of the real headings (tie-break in
`api/compat/match.py`, with a test). Long labels wrap on phone screens. Test fixtures use made-up text only.

Not verified: the real official template wording (stand-in only), Windows 11, Node 20, Python below 3.13,
other call types on real drafts, the live Mesh service.
