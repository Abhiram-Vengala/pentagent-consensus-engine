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
