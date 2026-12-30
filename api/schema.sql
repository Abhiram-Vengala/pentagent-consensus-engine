CREATE TABLE IF NOT EXISTS proposals (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    call_id        TEXT NOT NULL,
    topic_id       TEXT NOT NULL,
    destination_id TEXT NOT NULL,
    protocol_id    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proposal_versions (
    id             TEXT PRIMARY KEY,
    proposal_id    TEXT NOT NULL REFERENCES proposals(id),
    version        INTEGER NOT NULL,
    package_json   TEXT NOT NULL,
    package_sha256 TEXT NOT NULL,
    note           TEXT,
    created_at     TEXT NOT NULL,
    UNIQUE (proposal_id, version)
);

CREATE TABLE IF NOT EXISTS runs (
    id              TEXT PRIMARY KEY,
    version_id      TEXT NOT NULL REFERENCES proposal_versions(id),
    protocol_id     TEXT NOT NULL,
    protocol_sha256 TEXT NOT NULL,
    profile         TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('QUEUED','RUNNING','VALID','INVALID','FAILED')),
    stage           TEXT,
    shuffle_seed    INTEGER,
    run_dir         TEXT NOT NULL,
    error           TEXT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT
);

CREATE TABLE IF NOT EXISTS run_results (
    run_id         TEXT PRIMARY KEY REFERENCES runs(id),
    consensus_json TEXT NOT NULL,
    recommendation TEXT,
    total_median   REAL,
    total_mean     REAL,
    confidence     TEXT,
    pcs            REAL,
    rounds_used    INTEGER
);

CREATE TABLE IF NOT EXISTS run_scores (
    run_id       TEXT NOT NULL REFERENCES runs(id),
    evaluator_id TEXT NOT NULL,
    axis_id      TEXT NOT NULL,
    round        INTEGER NOT NULL,
    score        REAL,
    PRIMARY KEY (run_id, evaluator_id, axis_id, round)
);

-- Stages A to E. Existing tables above are unchanged, so older databases keep working.
CREATE TABLE IF NOT EXISTS rule_sources (
    sha256 TEXT NOT NULL, kind TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL, period TEXT,
    size INTEGER NOT NULL, retrieved_at TEXT NOT NULL, stored_path TEXT NOT NULL, origin TEXT NOT NULL,
    PRIMARY KEY (sha256, kind, url)
);
CREATE TABLE IF NOT EXISTS opportunities (
    topic_id TEXT PRIMARY KEY, cluster TEXT, call_id TEXT, destination TEXT, action_type TEXT,
    title TEXT, data_json TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS frameworks (
    id TEXT PRIMARY KEY, key TEXT NOT NULL UNIQUE, protocol_id TEXT NOT NULL, protocol_json TEXT NOT NULL,
    record_json TEXT NOT NULL, status TEXT NOT NULL, verified_by TEXT, verified_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules_jobs (
    id TEXT PRIMARY KEY, topic_id TEXT NOT NULL, stage TEXT NOT NULL, state TEXT NOT NULL,
    steps_json TEXT NOT NULL, error TEXT, framework_id TEXT, result_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposal_context (
    proposal_id TEXT PRIMARY KEY REFERENCES proposals(id), topic_id TEXT NOT NULL, stage TEXT NOT NULL,
    job_id TEXT, framework_id TEXT
);
-- EIC only: what the user told us about the consortium, and the code checks frozen for each run.
CREATE TABLE IF NOT EXISTS eic_details (
    proposal_id TEXT PRIMARY KEY REFERENCES proposals(id), organisations INTEGER NOT NULL,
    public_confirmed INTEGER NOT NULL, letter_ids_json TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eic_run_checks (
    run_id TEXT PRIMARY KEY, checks_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES proposals(id), version_no INTEGER NOT NULL,
    role TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, mime TEXT NOT NULL,
    stored_path TEXT NOT NULL, status TEXT NOT NULL, warnings_json TEXT NOT NULL, extracted_json TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS compat_reports (
    id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES proposals(id), draft_id TEXT NOT NULL,
    template_sha256 TEXT NOT NULL, framework_id TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS version_links (
    version_id TEXT PRIMARY KEY REFERENCES proposal_versions(id), draft_id TEXT NOT NULL,
    report_id TEXT NOT NULL, acknowledged INTEGER NOT NULL
);

-- The user's own corrections to the compatibility check. version_id is the uploaded draft (documents.id).
-- draft_block_index NULL means "marked not applicable".
CREATE TABLE IF NOT EXISTS compat_mappings (
    id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES proposals(id), version_id TEXT NOT NULL,
    document_sha256 TEXT NOT NULL, template_sha256 TEXT NOT NULL, template_section TEXT NOT NULL,
    draft_block_index INTEGER, draft_heading_text TEXT, source TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL,
    UNIQUE (document_sha256, template_sha256, template_section)
);
CREATE TABLE IF NOT EXISTS semantic_cache (
    template_sha256 TEXT NOT NULL, heading_text TEXT NOT NULL, model TEXT NOT NULL, answer_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (template_sha256, heading_text, model)
);

-- The Improve step: one plan per finished run, built from the saved results, plus the user's progress.
-- New tables only; older databases get them the next time the server starts.
CREATE TABLE IF NOT EXISTS improve_plans (
    run_id TEXT PRIMARY KEY REFERENCES runs(id), proposal_id TEXT NOT NULL, plan_json TEXT NOT NULL,
    built_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS improve_items (
    run_id TEXT NOT NULL REFERENCES runs(id), item_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open','done','skipped')), note TEXT, updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, item_id)
);
CREATE TABLE IF NOT EXISTS improve_suggestions (
    run_id TEXT NOT NULL REFERENCES runs(id), item_id TEXT NOT NULL, suggestion_json TEXT NOT NULL,
    created_at TEXT NOT NULL, PRIMARY KEY (run_id, item_id)
);

-- Runs started although the structure check had blocking items (the user chose "Evaluate anyway").
CREATE TABLE IF NOT EXISTS run_overrides (
    run_id TEXT PRIMARY KEY REFERENCES runs(id), action_required INTEGER NOT NULL,
    needs_review INTEGER NOT NULL, created_at TEXT NOT NULL
);
