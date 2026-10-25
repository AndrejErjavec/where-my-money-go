ALTER TABLE accounts ADD COLUMN account_number TEXT CHECK (account_number IS NULL OR length(trim(account_number)) > 0);
CREATE UNIQUE INDEX accounts_owner_number ON accounts(owner_id, account_number);
CREATE TABLE transactions_next (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(id)) > 0),
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    booking_date TEXT CHECK (
        booking_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    transaction_date TEXT CHECK (transaction_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    direction TEXT NOT NULL CHECK (direction IN ('income', 'expense')),
    amount_minor INTEGER NOT NULL CHECK (typeof(amount_minor) = 'integer'),
    currency TEXT NOT NULL CHECK (currency = 'EUR'),
    namen TEXT NOT NULL CHECK (length(trim(namen)) > 0),
    description_key TEXT NOT NULL CHECK (length(trim(description_key)) > 0),
    counterparty TEXT,
    counterparty_key TEXT NOT NULL,
    normalization_version INTEGER NOT NULL CHECK (
        typeof(normalization_version) = 'integer' AND normalization_version > 0
    ),
    fingerprint TEXT NOT NULL CHECK (length(fingerprint) > 0),
    fingerprint_version INTEGER NOT NULL CHECK (
        typeof(fingerprint_version) = 'integer' AND fingerprint_version > 0
    ),
    original_amount TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (booking_date IS NOT NULL OR transaction_date IS NOT NULL),
    UNIQUE (owner_id, account_id, id),
    FOREIGN KEY (owner_id, account_id, currency) REFERENCES accounts(owner_id, id, currency),
    CHECK ((counterparty IS NULL AND counterparty_key = '') OR
           (counterparty IS NOT NULL AND length(trim(counterparty)) > 0 AND
            length(counterparty_key) > 0))
);
INSERT INTO transactions_next (id,owner_id,account_id,booking_date,direction,amount_minor,currency,namen,description_key,counterparty,counterparty_key,normalization_version,fingerprint,fingerprint_version,original_amount,created_at) SELECT id,owner_id,account_id,booking_date,direction,amount_minor,currency,namen,description_key,counterparty,counterparty_key,normalization_version,fingerprint,fingerprint_version,original_amount,created_at FROM transactions;
CREATE TABLE import_rows_next (
    import_id TEXT NOT NULL,
    row_number INTEGER NOT NULL CHECK (typeof(row_number) = 'integer' AND row_number >= 2),
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    transaction_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('linked', 'needs_review')),
    fingerprint TEXT NOT NULL CHECK (length(fingerprint) > 0),
    fingerprint_version INTEGER NOT NULL CHECK (
        typeof(fingerprint_version) = 'integer' AND fingerprint_version > 0
    ),
    occurrence_index INTEGER NOT NULL CHECK (
        typeof(occurrence_index) = 'integer' AND occurrence_index > 0
    ),
    PRIMARY KEY (import_id, row_number),
    FOREIGN KEY (owner_id, account_id, import_id) REFERENCES imports(owner_id, account_id, id),
    FOREIGN KEY (owner_id, account_id, transaction_id) REFERENCES transactions_next(owner_id, account_id, id),
    UNIQUE (import_id, fingerprint_version, fingerprint, occurrence_index),
    CHECK ((status = 'linked' AND transaction_id IS NOT NULL) OR
           (status = 'needs_review' AND transaction_id IS NULL))
);
INSERT INTO import_rows_next SELECT * FROM import_rows;
DROP TABLE import_rows;
DROP TABLE transactions;
ALTER TABLE transactions_next RENAME TO transactions;
ALTER TABLE import_rows_next RENAME TO import_rows;
CREATE INDEX transactions_account_date ON transactions(owner_id, account_id, transaction_date, id);
CREATE INDEX transactions_fingerprint ON transactions(owner_id, account_id, fingerprint_version, fingerprint);
CREATE INDEX transactions_context ON transactions(owner_id, normalization_version, description_key, direction, counterparty_key);
CREATE INDEX import_rows_transaction ON import_rows(owner_id, account_id, transaction_id);
