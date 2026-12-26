"""One-off repair: stored negative BREME expenses become income.

Run it deliberately; the application never runs it on its own.

    python -m app.negative_breme_repair --database PATH          # report only
    python -m app.negative_breme_repair --database PATH --apply  # back up, then change
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.import_rules import FINGERPRINT_VERSION
from app.import_service import transaction_fingerprint


@dataclass(frozen=True)
class RepairReport:
    found: int
    # Left as they are because returns are recorded against them.
    skipped_with_returns: int
    changed: int
    # Categories that came from an expense rule, kept on the transaction itself.
    categories_kept: int
    backup: Path | None


class RepairError(RuntimeError):
    """The database cannot be repaired safely."""


# Imported expenses with a negative amount can only have come from a negative BREME.
_AFFECTED = """SELECT t.*,EXISTS(SELECT 1 FROM transaction_returns r
    WHERE r.owner_id=t.owner_id AND r.transaction_id=t.id) AS has_returns
    FROM transactions t WHERE t.source='imported' AND t.direction='expense' AND t.amount_minor<0"""


def _tables(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _affected(db: sqlite3.Connection) -> list[sqlite3.Row]:
    if not {"transactions", "transaction_returns"} <= _tables(db):
        raise RepairError(
            "This database is not on the current ledger schema. Start the app once, then retry."
        )
    return db.execute(_AFFECTED).fetchall()


def _back_up(db: sqlite3.Connection, database: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = database.with_name(f"{database.name}.before-negative-breme-{stamp}")
    # Create the file first so that it is never readable by other users.
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(target)) as copy:
        db.backup(copy)
        healthy = copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        query = "SELECT COUNT(*) FROM transactions"
        if not healthy or copy.execute(query).fetchone()[0] != db.execute(query).fetchone()[0]:
            raise RepairError("The backup could not be verified; nothing was changed.")
    return target


def _keep_rule_category(db: sqlite3.Connection, row: sqlite3.Row) -> int:
    """An expense rule no longer matches an income; keep its category on this transaction."""
    if not {"transaction_tags", "review_rules"} <= _tables(db):
        return 0
    tags = db.execute(
        """SELECT g.* FROM transaction_tags g
        JOIN review_rules rr ON rr.group_id=g.source_id AND CAST(rr.revision AS TEXT)=g.source_revision
        WHERE g.owner_id=? AND g.transaction_id=? AND g.source='exact_rule'
        AND NOT EXISTS (SELECT 1 FROM transaction_overrides o WHERE o.owner_id=g.owner_id
            AND o.taxonomy_id=g.taxonomy_id AND o.transaction_id=g.transaction_id)""",
        (row["owner_id"], row["id"]),
    ).fetchall()
    for tag in tags:
        identity = (tag["owner_id"], tag["taxonomy_id"], tag["transaction_id"])
        db.execute(
            """INSERT INTO transaction_overrides
            (owner_id,account_id,transaction_id,taxonomy_id,category_id,reviewed,revision)
            VALUES (?,?,?,?,?,?,1)""",
            (
                tag["owner_id"],
                tag["account_id"],
                tag["transaction_id"],
                tag["taxonomy_id"],
                tag["category_id"],
                tag["reviewed"],
            ),
        )
        db.execute(
            """UPDATE transaction_tags SET source='override',source_id=transaction_id,
            source_revision='1',revision=revision+1
            WHERE owner_id=? AND taxonomy_id=? AND transaction_id=?""",
            identity,
        )
    return len(tags)


def _flip(db: sqlite3.Connection, row: sqlite3.Row) -> None:
    amount_minor = -row["amount_minor"]
    fingerprint = row["fingerprint"]
    if row["transaction_date"] and row["fingerprint_version"] == FINGERPRINT_VERSION:
        fingerprint = transaction_fingerprint(
            date.fromisoformat(row["transaction_date"]),
            "income",
            amount_minor,
            row["currency"],
            row["description_key"],
            row["counterparty_key"],
        )
    db.execute(
        "UPDATE transactions SET direction='income',amount_minor=?,fingerprint=? "
        "WHERE owner_id=? AND id=?",
        (amount_minor, fingerprint, row["owner_id"], row["id"]),
    )


def repair(database: Path, *, apply: bool = False) -> RepairReport:
    if not database.is_file():
        raise RepairError(f"No database at {database}.")
    mode = "rw" if apply else "ro"
    uri = f"{database.resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True, timeout=10, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        rows = _affected(db)
        blocked = sum(row["has_returns"] for row in rows)
        if not apply or len(rows) == blocked:
            return RepairReport(len(rows), blocked, 0, 0, None)
        backup = _back_up(db, database)
        db.execute("BEGIN IMMEDIATE")
        try:
            rows = _affected(db)
            changed = kept = 0
            for row in rows:
                if row["has_returns"]:
                    continue
                kept += _keep_rule_category(db, row)
                _flip(db, row)
                changed += 1
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        return RepairReport(len(rows), len(rows) - changed, changed, kept, backup)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="change the data after a backup")
    options = parser.parse_args()
    try:
        report = repair(options.database, apply=options.apply)
    except (RepairError, sqlite3.Error) as exc:
        raise SystemExit(f"Repair stopped: {exc}") from exc
    print(f"Negative BREME transactions stored as expenses: {report.found}")
    print(f"Skipped because returns are recorded against them: {report.skipped_with_returns}")
    if not options.apply:
        print("Nothing was changed. Run again with --apply to make them income.")
        return
    print(f"Changed to income: {report.changed}")
    print(f"Rule categories kept on the transaction: {report.categories_kept}")
    if report.backup:
        print(f"Backup: {report.backup}")


if __name__ == "__main__":
    main()
