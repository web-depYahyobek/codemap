"""SQLite schema (SCHEMA_VERSION 1). CONTRACT: change only via the lead.

storage/ may add indexes freely; adding/removing/renaming columns or tables needs the lead.
All paths are posix and relative to projects.root_path. JSON columns hold UTF-8 JSON text.
Secret values are never stored anywhere: findings keep only kind + path + line.
"""

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id                 INTEGER PRIMARY KEY,
    root_path          TEXT NOT NULL UNIQUE,   -- absolute, resolved path
    display_name       TEXT NOT NULL,
    detected_languages TEXT NOT NULL DEFAULT '[]',  -- JSON list of Language values
    created_at         TEXT NOT NULL,          -- ISO-8601 UTC
    last_scanned_at    TEXT
);

CREATE TABLE IF NOT EXISTS scans (
    id              INTEGER PRIMARY KEY,
    project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    started_at      TEXT NOT NULL,
    completed_at    TEXT,
    scanner_version TEXT NOT NULL,
    status          TEXT NOT NULL,             -- running | completed | failed
    full_rescan     INTEGER NOT NULL DEFAULT 0,
    summary         TEXT,                      -- JSON ScanSummary (docs/graph-schema.md)
    warnings        TEXT NOT NULL DEFAULT '[]',-- JSON list of strings, never file content
    error           TEXT
);

CREATE TABLE IF NOT EXISTS files (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    language      TEXT,
    line_count    INTEGER NOT NULL DEFAULT 0,
    size_bytes    INTEGER NOT NULL DEFAULT 0,
    content_hash  TEXT NOT NULL DEFAULT '',
    scan_status   TEXT NOT NULL,               -- FileStatus value
    skip_reason   TEXT,
    is_generated  INTEGER NOT NULL DEFAULT 0,
    is_sensitive  INTEGER NOT NULL DEFAULT 0,
    package       TEXT,
    has_main      INTEGER NOT NULL DEFAULT 0,
    error_nodes   INTEGER NOT NULL DEFAULT 0,
    UNIQUE (project_id, path)
);

CREATE TABLE IF NOT EXISTS directories (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path       TEXT NOT NULL,                  -- "." is the root
    UNIQUE (project_id, path)
);

CREATE TABLE IF NOT EXISTS symbols (
    id             INTEGER PRIMARY KEY,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_id        INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    node_id        TEXT NOT NULL,              -- sym:<path>#<qualified_name>@<start_line>
    name           TEXT NOT NULL,
    kind           TEXT NOT NULL,              -- SymbolKind value
    qualified_name TEXT NOT NULL,
    start_line     INTEGER NOT NULL,
    end_line       INTEGER NOT NULL,
    parent_node_id TEXT,                       -- enclosing symbol node id, NULL at top level
    bases          TEXT NOT NULL DEFAULT '[]', -- JSON list of raw base names
    visibility     TEXT,
    signature      TEXT,
    UNIQUE (project_id, node_id)
);

CREATE TABLE IF NOT EXISTS imports (
    id               INTEGER PRIMARY KEY,
    project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_id          INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    module           TEXT NOT NULL,
    names            TEXT NOT NULL DEFAULT '[]',
    alias            TEXT,
    kind             TEXT NOT NULL,
    line             INTEGER NOT NULL,
    end_line         INTEGER NOT NULL,
    is_relative      INTEGER NOT NULL DEFAULT 0,
    level            INTEGER NOT NULL DEFAULT 0,
    is_system        INTEGER NOT NULL DEFAULT 0,
    resolved_node_id TEXT,                     -- file:... or mod:... after resolution
    confidence       TEXT                      -- parsed | heuristic, NULL if unresolved
);

CREATE TABLE IF NOT EXISTS calls (
    id                    INTEGER PRIMARY KEY,
    project_id            INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_id               INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name                  TEXT NOT NULL,
    receiver              TEXT,
    caller_qualified_name TEXT,
    line                  INTEGER NOT NULL
);

-- Normalized graph: every UI feature and export reads these two tables.
CREATE TABLE IF NOT EXISTS nodes (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    id         TEXT NOT NULL,                  -- see codemap.core.models.ids
    kind       TEXT NOT NULL,                  -- NodeKind value
    label      TEXT NOT NULL,
    path       TEXT,
    language   TEXT,
    parent_id  TEXT,
    attrs      TEXT NOT NULL DEFAULT '{}',     -- JSON (symbol_kind, range, external, ...)
    PRIMARY KEY (project_id, id)
);

CREATE TABLE IF NOT EXISTS edges (
    id             INTEGER PRIMARY KEY,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_id      TEXT NOT NULL,
    target_id      TEXT NOT NULL,
    kind           TEXT NOT NULL,              -- EdgeKind value
    confidence     TEXT NOT NULL,              -- Confidence value
    evidence_file  TEXT NOT NULL,
    evidence_start INTEGER,
    evidence_end   INTEGER,
    detail         TEXT,
    weight         INTEGER NOT NULL DEFAULT 1,
    UNIQUE (project_id, source_id, target_id, kind)
);

CREATE TABLE IF NOT EXISTS node_metrics (
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    node_id        TEXT NOT NULL,
    fan_in         INTEGER NOT NULL DEFAULT 0,
    fan_out        INTEGER NOT NULL DEFAULT 0,
    is_entry_point INTEGER NOT NULL DEFAULT 0,
    entry_reason   TEXT,
    is_unused      INTEGER NOT NULL DEFAULT 0,
    in_cycle       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, node_id)
);

CREATE TABLE IF NOT EXISTS findings (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    category      TEXT NOT NULL,               -- secret | cycle | unused_file | parse_error | large_file
    kind          TEXT,                        -- e.g. SecretFinding.kind
    severity_hint TEXT NOT NULL,               -- info | warning | high
    path          TEXT,
    line          INTEGER,
    description   TEXT NOT NULL,               -- human text, NEVER contains secret values
    confidence    TEXT NOT NULL                -- parsed | heuristic
);

CREATE INDEX IF NOT EXISTS ix_edges_source ON edges(project_id, source_id);
CREATE INDEX IF NOT EXISTS ix_edges_target ON edges(project_id, target_id);
CREATE INDEX IF NOT EXISTS ix_symbols_name ON symbols(project_id, name);
CREATE INDEX IF NOT EXISTS ix_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS ix_imports_file ON imports(file_id);
CREATE INDEX IF NOT EXISTS ix_calls_file ON calls(file_id);
CREATE INDEX IF NOT EXISTS ix_nodes_parent ON nodes(project_id, parent_id);
"""
