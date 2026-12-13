-- How a record entered the ledger. Values are validated by the application so a
-- later origin does not require rebuilding this table.
ALTER TABLE transactions ADD COLUMN source TEXT NOT NULL DEFAULT 'imported'
    CHECK (length(trim(source)) > 0);
-- Only manual entries can be deleted; the row is retained so its history survives.
ALTER TABLE transactions ADD COLUMN deleted_at TEXT;
