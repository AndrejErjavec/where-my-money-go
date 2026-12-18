-- Remembers that an imported transaction was deleted so that a later overlapping export does not
-- recreate it. One row per deleted transaction; it keeps only the one-way import fingerprint, none
-- of the transaction's text, amount or decisions. Identical legitimate rows share a fingerprint, so
-- the import consumes one tombstone per incoming surplus occurrence.
CREATE TABLE deleted_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    fingerprint_version INTEGER NOT NULL CHECK (
        typeof(fingerprint_version) = 'integer' AND fingerprint_version > 0
    ),
    fingerprint TEXT NOT NULL CHECK (length(fingerprint) > 0),
    deleted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    FOREIGN KEY (owner_id, account_id) REFERENCES accounts(owner_id, id)
);
CREATE INDEX deleted_transactions_fingerprint
    ON deleted_transactions(owner_id, account_id, fingerprint_version, fingerprint);
