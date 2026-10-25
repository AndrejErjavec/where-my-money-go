CREATE TABLE transaction_overrides (
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    reviewed INTEGER NOT NULL CHECK (reviewed IN (0,1)),
    revision INTEGER NOT NULL CHECK (typeof(revision)='integer' AND revision > 0),
    PRIMARY KEY (owner_id, taxonomy_id, transaction_id),
    FOREIGN KEY (owner_id, account_id, transaction_id) REFERENCES transactions(owner_id, account_id, id),
    FOREIGN KEY (owner_id, taxonomy_id, category_id) REFERENCES categories(owner_id, taxonomy_id, id)
);
CREATE TABLE legacy_decision_categories (
    owner_id TEXT NOT NULL CHECK (owner_id='local'),
    taxonomy_id TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('exact_rule','description_rule')),
    source_id TEXT NOT NULL,
    source_revision TEXT NOT NULL,
    source_category TEXT NOT NULL,
    category_id TEXT NOT NULL,
    PRIMARY KEY (owner_id, taxonomy_id, source, source_id, source_revision, source_category),
    FOREIGN KEY (owner_id, taxonomy_id, category_id) REFERENCES categories(owner_id, taxonomy_id, id)
);
CREATE TABLE transaction_tags (
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('override','exact_rule','description_rule','ai','unknown')),
    reviewed INTEGER NOT NULL CHECK (reviewed IN (0,1)),
    source_id TEXT,
    source_revision TEXT,
    model TEXT,
    prompt_version TEXT,
    normalization_version INTEGER,
    revision INTEGER NOT NULL CHECK (typeof(revision)='integer' AND revision > 0),
    resolved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (owner_id, taxonomy_id, transaction_id),
    FOREIGN KEY (owner_id, account_id, transaction_id) REFERENCES transactions(owner_id, account_id, id),
    FOREIGN KEY (owner_id, taxonomy_id, version_id, category_id) REFERENCES taxonomy_version_categories(owner_id, taxonomy_id, version_id, category_id),
    CHECK ((source='ai' AND source_id IS NOT NULL AND model IS NOT NULL AND prompt_version IS NOT NULL AND normalization_version IS NOT NULL) OR
           (source!='ai' AND model IS NULL AND prompt_version IS NULL AND normalization_version IS NULL))
);
CREATE INDEX transaction_tags_category ON transaction_tags(owner_id, taxonomy_id, category_id, transaction_id);
CREATE INDEX transaction_tags_account ON transaction_tags(owner_id, account_id, transaction_id);
