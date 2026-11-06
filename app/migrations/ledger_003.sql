ALTER TABLE transactions ADD COLUMN is_internal_transfer INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(is_internal_transfer)='integer' AND is_internal_transfer IN (0,1));
ALTER TABLE transactions ADD COLUMN transfer_revision INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(transfer_revision)='integer' AND transfer_revision >= 0);
CREATE TABLE transfer_changes (
    batch_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    previous_value INTEGER NOT NULL CHECK (previous_value IN (0,1)),
    new_value INTEGER NOT NULL CHECK (new_value IN (0,1)),
    revision INTEGER NOT NULL CHECK (typeof(revision)='integer' AND revision > 0),
    undo_of TEXT UNIQUE REFERENCES transfer_changes(batch_id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    FOREIGN KEY (owner_id, account_id, transaction_id)
        REFERENCES transactions(owner_id, account_id, id),
    UNIQUE (owner_id, transaction_id, revision),
    CHECK (previous_value != new_value)
);
