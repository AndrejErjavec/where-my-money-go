CREATE TABLE ledger_review_batches (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL,
    taxonomy_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0 CHECK (undone IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (owner_id,id),
    FOREIGN KEY (owner_id,taxonomy_id,version_id)
        REFERENCES taxonomy_versions(owner_id,taxonomy_id,id)
);
CREATE TABLE ledger_review_changes (
    id TEXT PRIMARY KEY NOT NULL,
    batch_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('rule','transaction')),
    group_id TEXT NOT NULL,
    account_id TEXT,
    transaction_id TEXT,
    before_category TEXT,
    before_reviewed INTEGER CHECK (before_reviewed IN (0,1)),
    after_rule_revision INTEGER,
    after_tag_revision INTEGER,
    transfer_change_id TEXT REFERENCES transfer_changes(batch_id),
    FOREIGN KEY (owner_id,batch_id) REFERENCES ledger_review_batches(owner_id,id),
    FOREIGN KEY (owner_id,account_id,transaction_id) REFERENCES transactions(owner_id,account_id,id),
    CHECK ((kind='rule' AND transaction_id IS NULL AND account_id IS NULL
            AND after_rule_revision > 0 AND before_reviewed IS NOT NULL)
        OR (kind='transaction' AND transaction_id IS NOT NULL AND account_id IS NOT NULL
            AND (after_tag_revision IS NOT NULL OR transfer_change_id IS NOT NULL)))
);
CREATE INDEX ledger_review_changes_batch ON ledger_review_changes(owner_id,batch_id);
