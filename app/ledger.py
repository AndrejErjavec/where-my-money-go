from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app.import_rules import (
    FINGERPRINT_VERSION,
    NORMALIZATION_VERSION,
    PARSER_VERSION,
    PLACEHOLDER_COUNTERPARTY_KEYS,
    ImportResult,
    PreparedTransaction,
    plan_import,
)
from app.migrations.runner import migrate

LOCAL_OWNER_ID = "local"
DEFAULT_ACCOUNT_ID = "default"


class LedgerStore:
    """SQLite ledger storage; ingestion and categorization are separate operations.

    The caller supplies the shared database path explicitly. The additive ledger
    API constructs this store; legacy CSV endpoints retain their workflow. Local owner
    IDs describe storage scope, not authentication or permission to access it.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            migrate(db, "ledger")

    def connect(self) -> sqlite3.Connection:
        """Return a connection the caller must close; callers own write transactions."""
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def ingest(
        self,
        *,
        owner_id: str,
        account_id: str | None,
        file_hash: str,
        rows: Sequence[PreparedTransaction],
        decisions: Mapping[int, str | None],
    ) -> ImportResult:
        """Save a fully validated import, serializing duplicate checks and writes.

        With no account_id the account is detected from the file's RAČUN: an
        account with that number, else the first account that has no number yet,
        else a new account. A new account is saved only together with its import.

        Prepared rows come from import_service, not directly from HTTP input.
        An unresolved overlap returns a preview without persisting any rows.
        """
        if not rows:
            raise ValueError("An import must contain transactions.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            numbers = {row.transaction.account_number for row in rows}
            if len(numbers) != 1:
                raise ValueError("All rows must belong to the same RAČUN.")
            account_number = next(iter(numbers))
            account_created = False
            if account_id is None:
                found = (
                    db.execute(
                        "SELECT id FROM accounts WHERE owner_id=? AND account_number=?",
                        (owner_id, account_number),
                    ).fetchone()
                    or db.execute(
                        """SELECT id FROM accounts WHERE owner_id=? AND account_number IS NULL
                    ORDER BY created_at,id LIMIT 1""",
                        (owner_id,),
                    ).fetchone()
                )
                account_created = found is None
                account_id = uuid4().hex if found is None else found["id"]
            account = db.execute(
                "SELECT account_number FROM accounts WHERE owner_id=? AND id=?",
                (owner_id, account_id),
            ).fetchone()
            if account is None and not account_created:
                raise ValueError("Account not found in the current owner scope.")
            if (
                account is not None
                and account["account_number"] is not None
                and account["account_number"] != account_number
            ):
                raise ValueError("CSV RAČUN does not match the selected account.")
            if db.execute(
                "SELECT 1 FROM accounts WHERE owner_id=? AND account_number=? AND id!=?",
                (owner_id, account_number, account_id),
            ).fetchone():
                raise ValueError("CSV RAČUN already belongs to another account in this scope.")
            existing = db.execute(
                "SELECT id,status,row_count FROM imports WHERE owner_id=? AND account_id=? AND file_hash=?",
                (owner_id, account_id, file_hash),
            ).fetchone()
            if existing:
                if existing["status"] != "completed":
                    raise ValueError("An incomplete import already exists for this file.")
                return ImportResult(
                    "completed",
                    existing["id"],
                    existing["row_count"],
                    reused_count=existing["row_count"],
                    already_imported=True,
                    account_id=account_id,
                )
            candidates: dict[str, tuple[str, ...]] = {}
            review_fingerprints: set[str] = set()
            placeholder_ids: set[str] = set()
            placeholder_marks = ",".join("?" * len(PLACEHOLDER_COUNTERPARTY_KEYS))
            for row in rows:
                if row.fingerprint in candidates:
                    continue
                transaction = row.transaction
                matches = db.execute(
                    """SELECT id,transaction_date FROM transactions WHERE owner_id=? AND account_id=?
                        AND source='imported' AND (
                        (fingerprint_version=? AND fingerprint IN (?,?)) OR
                        (transaction_date IS NULL AND direction=? AND amount_minor=? AND currency=?
                         AND description_key=? AND counterparty_key=? AND normalization_version=?))
                        ORDER BY id""",
                    (
                        owner_id,
                        account_id,
                        FINGERPRINT_VERSION,
                        row.fingerprint,
                        row.previous_fingerprint or row.fingerprint,
                        transaction.direction,
                        transaction.amount_minor,
                        transaction.currency,
                        row.description_key,
                        row.counterparty_key,
                        NORMALIZATION_VERSION,
                    ),
                ).fetchall()
                found = [match["id"] for match in matches]
                if row.counterparty_key and row.counterparty_key not in (
                    PLACEHOLDER_COUNTERPARTY_KEYS
                ):
                    # A pending payment imported earlier carries a placeholder counterparty;
                    # the executed one is the same transaction. Exact matches are used first.
                    pending = db.execute(
                        f"""SELECT id FROM transactions WHERE owner_id=? AND account_id=?
                            AND source='imported' AND transaction_date=? AND direction=?
                            AND amount_minor=? AND currency=? AND description_key=?
                            AND normalization_version=?
                            AND counterparty_key IN ({placeholder_marks}) ORDER BY id""",
                        (
                            owner_id,
                            account_id,
                            transaction.transaction_date.isoformat(),
                            transaction.direction,
                            transaction.amount_minor,
                            transaction.currency,
                            row.description_key,
                            NORMALIZATION_VERSION,
                            *PLACEHOLDER_COUNTERPARTY_KEYS,
                        ),
                    ).fetchall()
                    placeholder_ids.update(match["id"] for match in pending)
                    found.extend(match["id"] for match in pending)
                candidates[row.fingerprint] = tuple(found)
                if any(match["transaction_date"] is None for match in matches):
                    review_fingerprints.add(row.fingerprint)
            conflicts, targets = plan_import(
                rows, candidates, decisions, review_fingerprints=frozenset(review_fingerprints)
            )
            if conflicts:
                return ImportResult(
                    "needs_review", None, len(rows), conflicts=conflicts, account_id=account_id
                )
            # A deleted imported transaction stays deleted: each tombstone absorbs one surplus
            # incoming occurrence of its fingerprint, unless the user explicitly asked for a new row.
            tombstones = {
                fingerprint: db.execute(
                    """SELECT COUNT(*) FROM deleted_transactions WHERE owner_id=? AND account_id=?
                    AND fingerprint_version=? AND fingerprint IN (?,?)""",
                    (
                        owner_id,
                        account_id,
                        FINGERPRINT_VERSION,
                        fingerprint,
                        previous or fingerprint,
                    ),
                ).fetchone()[0]
                for fingerprint, previous in {
                    (row.fingerprint, row.previous_fingerprint) for row in rows
                }
            }
            if account_created:
                db.execute(
                    "INSERT INTO accounts(id,owner_id,name,currency,account_number) VALUES (?,?,?,'EUR',?)",
                    (account_id, owner_id, f"Account {account_number}", account_number),
                )
            db.execute(
                "UPDATE accounts SET account_number=? WHERE owner_id=? AND id=? AND account_number IS NULL",
                (account_number, owner_id, account_id),
            )
            import_id = uuid4().hex
            db.execute(
                """INSERT INTO imports
                (id,owner_id,account_id,file_hash,parser_version,status,row_count)
                VALUES (?,?,?,?,?,'needs_review',?)""",
                (import_id, owner_id, account_id, file_hash, PARSER_VERSION, len(rows)),
            )
            inserted_count = 0
            skipped_deleted_count = 0
            for row in rows:
                transaction = row.transaction
                transaction_id = targets[transaction.row_number]
                if (
                    transaction_id is None
                    and transaction.row_number not in decisions
                    and tombstones[row.fingerprint] > 0
                ):
                    tombstones[row.fingerprint] -= 1
                    skipped_deleted_count += 1
                    continue
                if transaction_id is None:
                    transaction_id = uuid4().hex
                    db.execute(
                        """INSERT INTO transactions
                        (id,owner_id,account_id,booking_date,transaction_date,direction,amount_minor,currency,
                         namen,description_key,counterparty,counterparty_key,normalization_version,
                         fingerprint,fingerprint_version,original_amount)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            transaction_id,
                            owner_id,
                            account_id,
                            transaction.booking_date.isoformat()
                            if transaction.booking_date
                            else None,
                            transaction.transaction_date.isoformat(),
                            transaction.direction,
                            transaction.amount_minor,
                            transaction.currency,
                            transaction.namen,
                            row.description_key,
                            transaction.counterparty,
                            row.counterparty_key,
                            NORMALIZATION_VERSION,
                            row.fingerprint,
                            FINGERPRINT_VERSION,
                            transaction.original_amount,
                        ),
                    )
                    inserted_count += 1
                elif transaction_id in placeholder_ids:
                    # The executed payment replaces the pending placeholder; the fingerprint
                    # follows so later overlapping exports match this row exactly.
                    db.execute(
                        f"""UPDATE transactions SET counterparty=?,counterparty_key=?,
                            fingerprint=?,fingerprint_version=?
                            WHERE owner_id=? AND account_id=? AND id=?
                            AND counterparty_key IN ({placeholder_marks})""",
                        (
                            transaction.counterparty,
                            row.counterparty_key,
                            row.fingerprint,
                            FINGERPRINT_VERSION,
                            owner_id,
                            account_id,
                            transaction_id,
                            *PLACEHOLDER_COUNTERPARTY_KEYS,
                        ),
                    )
                db.execute(
                    """INSERT INTO import_rows
                    (import_id,row_number,owner_id,account_id,transaction_id,status,
                     fingerprint,fingerprint_version,occurrence_index)
                    VALUES (?,?,?,?,?,'linked',?,?,?)""",
                    (
                        import_id,
                        transaction.row_number,
                        owner_id,
                        account_id,
                        transaction_id,
                        row.fingerprint,
                        FINGERPRINT_VERSION,
                        row.occurrence_index,
                    ),
                )
            db.execute(
                """UPDATE imports SET status='completed',
                completed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=? AND owner_id=? AND account_id=?""",
                (import_id, owner_id, account_id),
            )
            return ImportResult(
                "completed",
                import_id,
                len(rows),
                inserted_count=inserted_count,
                reused_count=len(rows) - inserted_count - skipped_deleted_count,
                skipped_deleted_count=skipped_deleted_count,
                account_id=account_id,
                account_created=account_created,
            )
