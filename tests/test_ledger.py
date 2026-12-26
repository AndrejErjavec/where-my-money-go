import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.cache import CategoryCache
from app.csv_service import parse_transactions
from app.import_service import import_csv
from app.ledger import DEFAULT_ACCOUNT_ID, LOCAL_OWNER_ID, LedgerStore
from app.migrations.runner import MIGRATIONS
from app.review import ReviewStore, group_id


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cache.sqlite3"
        self.store = LedgerStore(self.path)

    def insert_transaction(self, db, **changes):
        fields = dict(
            id="tx",
            owner_id=LOCAL_OWNER_ID,
            account_id=DEFAULT_ACCOUNT_ID,
            booking_date="2026-04-22",
            direction="expense",
            amount_minor=29,
            currency="EUR",
            namen="  Živila REST 2  ",
            description_key="živila rest 2",
            counterparty="Merchant",
            counterparty_key="merchant",
            normalization_version=1,
            fingerprint="synthetic-fingerprint",
            fingerprint_version=1,
            original_amount="0,29",
        )
        fields.update(changes)
        db.execute(
            f"INSERT INTO transactions ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
            tuple(fields.values()),
        )

    def insert_import(self, db, **changes):
        fields = dict(
            id="import",
            owner_id=LOCAL_OWNER_ID,
            account_id=DEFAULT_ACCOUNT_ID,
            file_hash="a" * 64,
            parser_version=1,
            status="completed",
            row_count=1,
            completed_at="2026-10-15T10:00:00Z",
        )
        fields.update(changes)
        db.execute(
            f"INSERT INTO imports ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
            tuple(fields.values()),
        )

    def insert_row(self, db, **changes):
        fields = dict(
            import_id="import",
            row_number=2,
            owner_id=LOCAL_OWNER_ID,
            account_id=DEFAULT_ACCOUNT_ID,
            transaction_id="tx",
            status="linked",
            fingerprint="synthetic-fingerprint",
            fingerprint_version=1,
            occurrence_index=1,
        )
        fields.update(changes)
        db.execute(
            f"INSERT INTO import_rows ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
            tuple(fields.values()),
        )

    def test_v1_upgrade_preserves_booking_dates_provenance_and_unknown_value_dates(self):
        path = Path(self.temp.name) / "v1.sqlite3"
        with patch.dict(MIGRATIONS, ledger=MIGRATIONS["ledger"][:1]):
            legacy = LedgerStore(path)
        with closing(legacy.connect()) as db, db:
            self.insert_transaction(db)
            self.insert_import(db)
            self.insert_row(db)
            original = dict(db.execute("SELECT * FROM transactions").fetchone())
            links = [tuple(row) for row in db.execute("SELECT * FROM import_rows")]
        backup = Path(self.temp.name) / "v1-backup.sqlite3"
        with closing(legacy.connect()) as source, closing(sqlite3.connect(backup)) as target:
            source.backup(target)
        migrated = LedgerStore(path)
        with closing(migrated.connect()) as db:
            row = dict(db.execute("SELECT * FROM transactions").fetchone())
            self.assertIsNone(row.pop("transaction_date"))
            self.assertEqual(row.pop("is_internal_transfer"), 0)
            self.assertEqual(row.pop("transfer_revision"), 0)
            self.assertIsNone(row.pop("display_name"))
            self.assertEqual(row.pop("name_revision"), 0)
            self.assertEqual(row.pop("source"), "imported")
            self.assertIsNone(row.pop("deleted_at"))
            self.assertEqual(row.pop("returns_revision"), 0)
            self.assertEqual(row, original)
            self.assertEqual([tuple(row) for row in db.execute("SELECT * FROM import_rows")], links)
            self.assertIsNone(db.execute("SELECT account_number FROM accounts").fetchone()[0])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        restored = LedgerStore(backup)
        with closing(restored.connect()) as db:
            self.assertEqual(
                db.execute("SELECT booking_date,transaction_date FROM transactions").fetchone()[0],
                original["booking_date"],
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        # Unknown historical value dates must trigger review rather than duplicate insertion.
        raw = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\nTEST-ACCOUNT;9.4.2026;;0,29;  Živila REST 2  ;EUR;Merchant\n".encode()
        result = import_csv(migrated, raw, owner_id="local", account_id="default")
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.conflicts[0].transaction_ids, ("tx",))
        with closing(migrated.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM transactions").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT account_number FROM accounts").fetchone()[0])

    def test_defaults_are_created_once_and_reopening_preserves_account_edits(self):
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE accounts SET name='My account' WHERE id=?", (DEFAULT_ACCOUNT_ID,))
        reopened = LedgerStore(self.path)
        with closing(reopened.connect()) as db:
            self.assertEqual(db.execute("SELECT id FROM owners").fetchall()[0][0], LOCAL_OWNER_ID)
            self.assertEqual(
                [
                    tuple(row)
                    for row in db.execute("SELECT id,owner_id,name,currency FROM accounts")
                ],
                [(DEFAULT_ACCOUNT_ID, LOCAL_OWNER_ID, "My account", "EUR")],
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM schema_migrations WHERE component='ledger'"
                ).fetchone()[0],
                7,
            )
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_parsed_money_text_and_import_links_survive_reopening(self):
        raw = "RAČUN;DATUM VALUTE;DATUM KNJIŽENJA;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\nTEST-ACCOUNT;22.04.2026;23.04.2026;;0,29;  Živila REST 2  ;EUR;Merchant\n".encode()
        transaction = parse_transactions(raw)[0]
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(
                db,
                booking_date=transaction.booking_date.isoformat(),
                transaction_date=transaction.transaction_date.isoformat(),
                direction=transaction.direction,
                amount_minor=transaction.amount_minor,
                currency=transaction.currency,
                namen=transaction.namen,
                counterparty=transaction.counterparty,
                original_amount=transaction.original_amount,
            )
            self.insert_import(db)
            self.insert_row(db, row_number=transaction.row_number)
        with closing(LedgerStore(self.path).connect()) as db:
            row = db.execute("SELECT * FROM transactions").fetchone()
            self.assertEqual(row["amount_minor"], 29)
            self.assertEqual(row["namen"], "  Živila REST 2  ")
            self.assertEqual(row["booking_date"], "2026-04-23")
            self.assertEqual(row["transaction_date"], "2026-04-22")
            self.assertEqual(row["original_amount"], "0,29")
            self.assertTrue(row["created_at"].endswith("Z"))
            self.assertEqual(
                db.execute("SELECT transaction_id FROM import_rows").fetchone()[0], "tx"
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_exact_integer_limits_and_negative_sign_are_preserved(self):
        with closing(self.store.connect()) as db, db:
            for index, amount in enumerate((-(2**63), -1234, 0, 2**63 - 1)):
                self.insert_transaction(db, id=f"tx-{index}", amount_minor=amount)
            self.assertEqual(
                [
                    row[0]
                    for row in db.execute(
                        "SELECT amount_minor FROM transactions ORDER BY amount_minor"
                    )
                ],
                [-(2**63), -1234, 0, 2**63 - 1],
            )

    def test_invalid_transaction_values_fail_constraints(self):
        with closing(self.store.connect()) as db:
            for changes in (
                dict(owner_id="other"),
                dict(account_id="missing"),
                dict(amount_minor=1.25),
                dict(currency="USD"),
                dict(direction="both"),
                dict(namen=""),
                dict(booking_date="22.04.2026"),
                dict(normalization_version=0),
                dict(counterparty=None, counterparty_key="merchant"),
                dict(counterparty="Merchant", counterparty_key=""),
            ):
                with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                    self.insert_transaction(db, **changes)
                db.rollback()

    def test_missing_counterparty_has_an_explicit_empty_key(self):
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(db, counterparty=None, counterparty_key="")
            self.assertEqual(
                tuple(
                    db.execute("SELECT counterparty,counterparty_key FROM transactions").fetchone()
                ),
                (None, ""),
            )

    def test_duplicate_financial_fields_are_allowed_and_occurrences_are_distinct(self):
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(db)
            self.insert_transaction(db, id="tx-2")
            self.insert_import(db, row_count=2)
            self.insert_row(db)
            self.insert_row(db, row_number=3, transaction_id="tx-2", occurrence_index=2)
            self.assertEqual(db.execute("SELECT count(*) FROM transactions").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM import_rows").fetchone()[0], 2)
            with self.assertRaises(sqlite3.IntegrityError):
                self.insert_row(db, row_number=4, occurrence_index=2)

    def test_same_file_hash_is_unique_within_account_but_not_across_accounts(self):
        with closing(self.store.connect()) as db, db:
            self.insert_import(db)
            with self.assertRaises(sqlite3.IntegrityError):
                self.insert_import(db, id="duplicate")
            db.execute(
                "INSERT INTO accounts (id,owner_id,name,currency) VALUES ('second','local','Second','EUR')"
            )
            self.insert_import(db, id="other-account", account_id="second")
            self.assertEqual(db.execute("SELECT count(*) FROM imports").fetchone()[0], 2)

    def test_overlapping_imports_can_link_to_the_same_transaction(self):
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(db)
            self.insert_import(db)
            self.insert_import(db, id="overlap", file_hash="b" * 64)
            self.insert_row(db)
            self.insert_row(db, import_id="overlap")
            self.assertEqual(db.execute("SELECT count(*) FROM transactions").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT count(*) FROM import_rows WHERE transaction_id='tx'").fetchone()[
                    0
                ],
                2,
            )

    def test_links_cannot_cross_owner_or_account_or_reference_missing_records(self):
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts (id,owner_id,name,currency) VALUES ('other-account','other','Other','EUR')"
            )
            self.insert_transaction(db)
            self.insert_transaction(db, id="other-tx", owner_id="other", account_id="other-account")
            self.insert_import(db)
            for changes in (
                dict(transaction_id="other-tx"),
                dict(transaction_id="missing"),
                dict(import_id="missing"),
                dict(owner_id="other"),
                dict(account_id="other-account"),
            ):
                with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                    self.insert_row(db, **changes)
            with self.assertRaises(sqlite3.IntegrityError):
                self.insert_transaction(
                    db, id="cross-owner", owner_id="local", account_id="other-account"
                )

    def test_unresolved_rows_cannot_pretend_to_be_linked_and_bad_imports_fail(self):
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(db)
            self.insert_import(db)
            self.insert_row(db, transaction_id=None, status="needs_review")
            for changes in (
                dict(row_number=3, transaction_id=None),
                dict(row_number=3, status="needs_review"),
                dict(row_number=1),
            ):
                with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                    self.insert_row(db, **changes)
            for changes in (
                dict(file_hash="bad"),
                dict(row_count=0),
                dict(parser_version=0),
                dict(completed_at=None),
                dict(status="needs_review"),
            ):
                with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                    self.insert_import(db, id="bad", **changes)

    def test_deletion_cannot_silently_cascade_through_ledger(self):
        with closing(self.store.connect()) as db, db:
            self.insert_transaction(db)
            self.insert_import(db)
            self.insert_row(db)
            for statement in (
                "DELETE FROM transactions",
                "DELETE FROM imports",
                "DELETE FROM accounts",
                "DELETE FROM owners",
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)

    def test_migration_preserves_existing_cache_review_revisions_and_undo(self):
        path = Path(self.temp.name) / "existing.sqlite3"
        cache = CategoryCache(path)
        cache.confirm({"SHOP": "Unknown"})
        cache.store_ai({"CAFE": "Food"}, "taxonomy")
        review = ReviewStore(cache)
        review.import_csv(b"DOBRO;BREME;NAMEN;recipient\n;1;SHOP;Merchant\n", "synthetic.csv")
        batch = review.save(
            [dict(id=group_id("SHOP", "expense", "Merchant"), category="Food", revision=0)],
            {"Food", "Unknown"},
        )
        with closing(sqlite3.connect(path)) as db:
            before = list(db.iterdump())
        LedgerStore(path)
        with closing(sqlite3.connect(path)) as db:
            after = list(db.iterdump())
            for line in before:
                # The runner adds only the ledger's own history record.
                self.assertIn(line, after)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM transactions").fetchone()[0], 0)
        self.assertEqual(review.undo(batch["batch_id"]), {"undone": 1})
        self.assertEqual(cache.lookup(["CAFE"], "taxonomy", {"Food"}), {"CAFE": "Food"})

    def test_ledger_migration_failure_is_atomic_and_retryable(self):
        path = Path(self.temp.name) / "failure.sqlite3"
        cache = CategoryCache(path)
        cache.confirm({"SHOP": "Unknown"})
        bad = Path(self.temp.name) / "ledger_002.sql"
        bad.write_text("INSERT INTO missing_table VALUES (1);\n")
        with patch.dict(MIGRATIONS, ledger=(*MIGRATIONS["ledger"], bad)):
            with self.assertRaises(sqlite3.OperationalError):
                LedgerStore(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertIsNone(
                db.execute("SELECT name FROM sqlite_master WHERE name='owners'").fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM schema_migrations WHERE component='ledger'"
                ).fetchone()[0],
                0,
            )
        LedgerStore(path)
        self.assertEqual(cache.lookup(["SHOP"], "unused", {"Unknown"}), {"SHOP": "Unknown"})
