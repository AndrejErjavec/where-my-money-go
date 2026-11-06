-- A display name belongs to one saved transaction, never its matching identity.
ALTER TABLE transactions ADD COLUMN display_name TEXT
    CHECK (display_name IS NULL OR (length(trim(display_name)) BETWEEN 1 AND 200));
ALTER TABLE transactions ADD COLUMN name_revision INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(name_revision) = 'integer' AND name_revision >= 0);
