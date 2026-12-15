# CASI demo backend

> The full application (choose a call, upload a draft, evaluate) is described in
> [docs/CASI_APP.md](docs/CASI_APP.md). The sample-proposal and demo-pack screens below now need
> `VITE_DEV_TOOLS=1`.

FastAPI + SQLite wrapper around the Pentagent engine. New files only: nothing in
`src/pentagent` or the existing tests is changed.

## Install (PowerShell, from the engine repo root, virtual environment active)

Unzip `casi-backend.zip` into the repo root (next to `src/`, `profiles/`, `data/`), then:

    pip install -e .
    pip install -r requirements-api.txt
    python check_engine.py

**Run `check_engine.py` first.** The wrapper was written from the documented engine facts and
tested against a stand-in, not against your engine. Every line should say `ok`.
If any says `PROBLEM`, send the whole output back.

    pytest -q
    uvicorn api.main:app --reload --port 8000

API page for debugging: http://localhost:8000/docs

Frontend (second terminal): unzip `casi-frontend.zip` into the repo root, then
`cd frontend`, `npm ci`, `npm run dev`, and open http://localhost:5173.

## Add to .gitignore

    data/casi.db*
    frontend/node_modules/
    frontend/dist/
    runs/

(`install_demo.py` appends these for you.)

## install_demo.py

An alternative to unzipping the backend: `python install_demo.py` in the repo root writes
every backend file and prints `written` or `PROBLEM` for each. It replaces files of the
same name.

## Settings (environment variables)

| Name | Default |
|---|---|
| CASI_DB | data/casi.db |
| CASI_RUNS_DIR | runs |
| CASI_CORS_ORIGIN | http://localhost:5173 |

Free live models need GEMINI_API_KEY, GROQ_API_KEY and OPENROUTER_API_KEY. Synthetic or public
text only.

## Demo pack

Record two live runs, copy their folders to `demo_runs/v1` and `demo_runs/v2`, then use
"Load demo pack". No recorded runs are included.

## Choices made where the spec was silent

- A second run of a version that is already queued or running is refused (409 `run_in_progress`);
  runs of other versions wait their turn.
- Added `api/engine.py` (all engine imports), `api/results.py` (reads run folders), `api/errors.py`.
- Added routes `GET /api/samples/{id}` and `GET /api/versions/{id}/replay-sources`; the UI needs them.
- React Router 7 and Vite 6: both run on Node 20.9.0 and `npm audit` reported no findings.
