CREATE TABLE owners (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(id)) > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE TABLE accounts (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(id)) > 0),
    owner_id TEXT NOT NULL REFERENCES owners(id),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    currency TEXT NOT NULL CHECK (currency = 'EUR'),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (owner_id, id),
    UNIQUE (owner_id, id, currency)
);
CREATE TABLE transactions (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(id)) > 0),
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    booking_date TEXT NOT NULL CHECK (
        booking_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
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
    UNIQUE (owner_id, account_id, id),
    FOREIGN KEY (owner_id, account_id, currency) REFERENCES accounts(owner_id, id, currency),
    CHECK ((counterparty IS NULL AND counterparty_key = '') OR
           (counterparty IS NOT NULL AND length(trim(counterparty)) > 0 AND
            length(counterparty_key) > 0))
);
CREATE INDEX transactions_account_date ON transactions(owner_id, account_id, booking_date, id);
CREATE INDEX transactions_fingerprint ON transactions(owner_id, account_id, fingerprint_version, fingerprint);
CREATE INDEX transactions_context ON transactions(owner_id, normalization_version, description_key, direction, counterparty_key);
CREATE TABLE imports (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(id)) > 0),
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    file_hash TEXT NOT NULL CHECK (
        length(file_hash) = 64 AND file_hash NOT GLOB '*[^0-9a-f]*'
    ),
    parser_version INTEGER NOT NULL CHECK (typeof(parser_version) = 'integer' AND parser_version > 0),
    status TEXT NOT NULL CHECK (status IN ('needs_review', 'completed')),
    row_count INTEGER NOT NULL CHECK (typeof(row_count) = 'integer' AND row_count > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    completed_at TEXT,
    UNIQUE (owner_id, account_id, file_hash),
    UNIQUE (owner_id, account_id, id),
    FOREIGN KEY (owner_id, account_id) REFERENCES accounts(owner_id, id),
    CHECK ((status = 'completed' AND completed_at IS NOT NULL) OR
           (status = 'needs_review' AND completed_at IS NULL))
);
CREATE TABLE import_rows (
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
    FOREIGN KEY (owner_id, account_id, transaction_id) REFERENCES transactions(owner_id, account_id, id),
    UNIQUE (import_id, fingerprint_version, fingerprint, occurrence_index),
    CHECK ((status = 'linked' AND transaction_id IS NOT NULL) OR
           (status = 'needs_review' AND transaction_id IS NULL))
);
CREATE INDEX import_rows_transaction ON import_rows(owner_id, account_id, transaction_id);
INSERT INTO owners (id) VALUES ('local');
INSERT INTO accounts (id, owner_id, name, currency) VALUES ('default', 'local', 'Main account', 'EUR');
