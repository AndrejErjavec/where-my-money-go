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
