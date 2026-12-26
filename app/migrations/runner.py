from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Literal

Component = Literal["cache", "review", "ledger", "tags"]
MIGRATIONS = {
    "tags": tuple(
        Path(__file__).with_name(f"tags_{version:03}.sql") for version in (1, 2, 3, 4, 5, 6)
    ),
    "cache": (Path(__file__).with_name("cache_001.sql"),),
    "review": (Path(__file__).with_name("review_001.sql"),),
    "ledger": (
        Path(__file__).with_name("ledger_001.sql"),
        Path(__file__).with_name("ledger_002.sql"),
        Path(__file__).with_name("ledger_003.sql"),
        Path(__file__).with_name("ledger_004.sql"),
        Path(__file__).with_name("ledger_005.sql"),
        Path(__file__).with_name("ledger_006.sql"),
        Path(__file__).with_name("ledger_007.sql"),
    ),
}


class MigrationError(RuntimeError):
    """The database or migration history is incompatible with this application."""


def _statements(script: str) -> list[str]:
    statements = []
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            statements.append(pending)
            pending = ""
    if pending.strip():
        raise MigrationError("Migration has an incomplete SQL statement.")
    return statements


def migrate(db: sqlite3.Connection, component: Component) -> None:
    """Apply an ordered component history atomically, including its version records.

    Cache and review remain independently initialized, as before. The historical
    user_version=1 identifies review-v1, not a cache migration number; leave it
    intact and track each component in schema_migrations instead.
    """
    if db.in_transaction:
        raise MigrationError("Migrations require a connection without an active transaction.")
    scripts = [path.read_text(encoding="utf-8") for path in MIGRATIONS[component]]
    checksums = [hashlib.sha256(script.encode()).hexdigest() for script in scripts]
    # A write reservation serializes initializers before they inspect history.
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
            raise MigrationError("Unsupported legacy database version.")
        db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            component TEXT NOT NULL,
            version INTEGER NOT NULL,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (component, version)
        )""")
        applied = db.execute(
            "SELECT version, checksum FROM schema_migrations WHERE component=? ORDER BY version",
            (component,),
        ).fetchall()
        for expected, row in enumerate(applied, start=1):
            version, checksum = row
            if version != expected or version > len(scripts):
                raise MigrationError("Unsupported or non-contiguous migration history.")
            if checksum != checksums[version - 1]:
                raise MigrationError(
                    f"Applied {component} migration {version:03d} "
                    f"({MIGRATIONS[component][version - 1].name}) has changed."
                )
        for index in range(len(applied), len(scripts)):
            for statement in _statements(scripts[index]):
                db.execute(statement)
            db.execute(
                "INSERT INTO schema_migrations (component, version, checksum) VALUES (?, ?, ?)",
                (component, index + 1, checksums[index]),
            )
        db.commit()
    except BaseException:
        db.rollback()
        raise
