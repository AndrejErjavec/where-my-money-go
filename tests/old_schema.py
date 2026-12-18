from contextlib import closing, contextmanager

COLUMNS = ("source", "deleted_at")


@contextmanager
def writable_by_current_code(ledger):
    """Let today's services seed a historical schema, then remove the added columns and table."""
    with closing(ledger.connect()) as db:
        db.execute("ALTER TABLE transactions ADD COLUMN source TEXT NOT NULL DEFAULT 'imported'")
        db.execute("ALTER TABLE transactions ADD COLUMN deleted_at TEXT")
        db.execute("""CREATE TABLE deleted_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL, account_id TEXT NOT NULL,
            fingerprint_version INTEGER NOT NULL, fingerprint TEXT NOT NULL, deleted_at TEXT)""")
    yield
    with closing(ledger.connect()) as db:
        db.execute("DROP TABLE deleted_transactions")
        for column in COLUMNS:
            db.execute(f"ALTER TABLE transactions DROP COLUMN {column}")
