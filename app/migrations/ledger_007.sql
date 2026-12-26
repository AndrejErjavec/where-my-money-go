-- Money that came back for a purchase. A row either links the incoming transaction that carried the
-- money back, or records a typed amount (cash, or a line that was never imported). The purchase then
-- counts as its amount minus these rows, and a linked incoming transaction counts that much less as
-- income. Original amounts are never changed.
ALTER TABLE transactions ADD COLUMN returns_revision INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(returns_revision)='integer' AND returns_revision >= 0);
CREATE TABLE transaction_returns (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    return_account_id TEXT,
    return_transaction_id TEXT,
    amount_minor INTEGER NOT NULL CHECK (typeof(amount_minor)='integer' AND amount_minor > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    FOREIGN KEY (owner_id, account_id, transaction_id)
        REFERENCES transactions(owner_id, account_id, id),
    FOREIGN KEY (owner_id, return_account_id, return_transaction_id)
        REFERENCES transactions(owner_id, account_id, id),
    CHECK ((return_account_id IS NULL) = (return_transaction_id IS NULL)),
    CHECK (return_transaction_id IS NULL OR return_transaction_id != transaction_id),
    UNIQUE (owner_id, transaction_id, return_transaction_id)
);
CREATE INDEX transaction_returns_source ON transaction_returns(owner_id, return_transaction_id);
