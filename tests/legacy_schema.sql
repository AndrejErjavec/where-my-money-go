-- Frozen pre-runner schema, independent of future migration files.
CREATE TABLE IF NOT EXISTS confirmed_categories (
    description_key TEXT PRIMARY KEY,
    namen TEXT NOT NULL,
    category TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ai_categories (
    taxonomy_hash TEXT NOT NULL,
    description_key TEXT NOT NULL,
    namen TEXT NOT NULL,
    category TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (taxonomy_hash, description_key)
);
CREATE TABLE IF NOT EXISTS transaction_context (
    description_key TEXT NOT NULL,
    type TEXT NOT NULL,
    recipient TEXT NOT NULL,
    PRIMARY KEY (description_key, type, recipient)
);
CREATE TABLE IF NOT EXISTS review_imports (
    id TEXT PRIMARY KEY, filename TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    row_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS review_groups (
    id TEXT PRIMARY KEY, namen TEXT NOT NULL, description_key TEXT NOT NULL,
    direction TEXT NOT NULL, recipient TEXT NOT NULL, recipient_key TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_observations (
    import_id TEXT NOT NULL REFERENCES review_imports(id),
    row_index INTEGER NOT NULL, group_id TEXT NOT NULL REFERENCES review_groups(id),
    namen TEXT NOT NULL, recipient TEXT NOT NULL, imported_tag TEXT NOT NULL,
    PRIMARY KEY (import_id, row_index)
);
CREATE INDEX IF NOT EXISTS observations_group ON review_observations(group_id);
CREATE TABLE IF NOT EXISTS review_rules (
    group_id TEXT PRIMARY KEY REFERENCES review_groups(id),
    category TEXT, reviewed INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS review_batches (
    id TEXT PRIMARY KEY, changes TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=1;
