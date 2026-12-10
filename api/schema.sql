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
