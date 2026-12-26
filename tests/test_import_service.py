import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

from app.csv_service import CsvValidationError
from app.import_service import import_csv
from app.ledger import LedgerStore

HEADER = "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"
SHOP = "TEST-ACCOUNT;22.04.2026;;0,29;SHOP;EUR;Merchant\n"
CAFE = "TEST-ACCOUNT;23.04.2026;;2,50;CAFE;EUR;Cafe\n"


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.sqlite3"
        self.store = LedgerStore(self.path)

    def ingest(self, rows, **options):
        return import_csv(
            self.store,
            (HEADER + rows).encode(),
            owner_id="local",
            account_id=options.pop("account_id", "default"),
            **options,
        )

    def counts(self):
        with closing(self.store.connect()) as db:
            return tuple(
                db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("transactions", "imports", "import_rows")
            )

    def transaction_id(self, namen="SHOP"):
        with closing(self.store.connect()) as db:
            return db.execute("SELECT id FROM transactions WHERE namen=?", (namen,)).fetchone()[0]

    def test_account_binding_mismatch_and_mixed_accounts_are_atomic(self):
        self.ingest(SHOP)
        with closing(self.store.connect()) as db:
            self.assertEqual(
                db.execute("SELECT account_number FROM accounts WHERE id='default'").fetchone()[0],
                "TEST-ACCOUNT",
            )
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.ingest(CAFE.replace("TEST-ACCOUNT", "OTHER-ACCOUNT"))
        with self.assertRaisesRegex(CsvValidationError, "same RAČUN"):
            self.ingest(SHOP + CAFE.replace("TEST-ACCOUNT", "OTHER-ACCOUNT"))
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_value_date_drives_duplicates_independently_of_booking_date(self):
        header = "RAČUN;DATUM VALUTE;DATUM KNJIŽENJA;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"

        def upload(value_date, booking_date):
            raw = f"{header}TEST-ACCOUNT;{value_date};{booking_date};;1,00;SHOP;EUR;Merchant\n"
            return import_csv(self.store, raw.encode(), owner_id="local", account_id="default")

        upload("9.4.2026", "12.4.2026")
        self.assertEqual(upload("9.4.2026", "13.4.2026").reused_count, 1)
        self.assertEqual(upload("10.4.2026", "12.4.2026").inserted_count, 1)

    def test_executed_payment_replaces_pending_pos_terminal_counterparty(self):
        pending = "TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;POS terminal\n"
        executed = "TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;Easy-Beer\n"
        self.ingest(pending)
        original_id = self.transaction_id("EASY-BEER")
        result = self.ingest(executed + CAFE)
        self.assertEqual((result.inserted_count, result.reused_count), (1, 1))
        self.assertEqual(self.transaction_id("EASY-BEER"), original_id)
        with closing(self.store.connect()) as db:
            self.assertEqual(
                db.execute(
                    "SELECT counterparty FROM transactions WHERE id=?", (original_id,)
                ).fetchone()[0],
                "Easy-Beer",
            )
        # An overlapping export that now lists the executed payment matches exactly.
        again = self.ingest(executed + CAFE.replace("2,50", "3,50"))
        self.assertEqual((again.inserted_count, again.reused_count), (1, 1))
        self.assertEqual(self.counts()[0], 3)

    def test_pending_rewrite_ignores_booking_date(self):
        header = "RAČUN;DATUM VALUTE;DATUM KNJIŽENJA;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV\n"

        def upload(booking, counterparty):
            raw = f"{header}TEST-ACCOUNT;5.12.2026;{booking};;9,90;EASY-BEER;EUR;{counterparty}\n"
            return import_csv(self.store, raw.encode(), owner_id="local", account_id="default")

        upload("5.12.2026", "POS terminal")
        self.assertEqual(upload("8.12.2026", "Easy-Beer").reused_count, 1)
        with closing(self.store.connect()) as db:
            self.assertEqual(
                tuple(
                    db.execute("SELECT booking_date,transaction_date FROM transactions").fetchone()
                ),
                ("2026-12-05", "2026-12-05"),
            )

    def test_pending_placeholder_is_not_linked_across_other_differences(self):
        self.ingest("TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;POS terminal\n")
        for row in (
            "TEST-ACCOUNT;6.12.2026;;9,90;EASY-BEER;EUR;Easy-Beer\n",
            "TEST-ACCOUNT;5.12.2026;;9,91;EASY-BEER;EUR;Easy-Beer\n",
            "TEST-ACCOUNT;5.12.2026;;9,90;OTHER;EUR;Easy-Beer\n",
            "TEST-ACCOUNT;5.12.2026;9,90;;EASY-BEER;EUR;Easy-Beer\n",
        ):
            self.assertEqual(self.ingest(row).inserted_count, 1)
        self.assertEqual(self.counts()[0], 5)

    def test_one_pending_payment_is_linked_once_and_non_placeholders_never_rewritten(self):
        self.ingest("TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;POS terminal\n")
        two = "TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;Easy-Beer\n" * 2
        result = self.ingest(two)
        self.assertEqual((result.inserted_count, result.reused_count), (1, 1))
        # A different real counterparty on an executed transaction is a new transaction.
        other = self.ingest("TEST-ACCOUNT;5.12.2026;;9,90;EASY-BEER;EUR;Someone Else\n")
        self.assertEqual(other.inserted_count, 1)

    def test_import_persists_complete_rows_and_exact_values(self):
        result = self.ingest(SHOP + CAFE)
        self.assertEqual(
            (result.status, result.row_count, result.inserted_count), ("completed", 2, 2)
        )
        self.assertEqual(self.counts(), (2, 1, 2))
        with closing(LedgerStore(self.path).connect()) as db:
            self.assertEqual(
                [
                    tuple(row)
                    for row in db.execute(
                        "SELECT amount_minor,namen FROM transactions ORDER BY transaction_date"
                    )
                ],
                [(29, "SHOP"), (250, "CAFE")],
            )
            saved = db.execute(
                "SELECT status,completed_at FROM imports WHERE id=?", (result.import_id,)
            ).fetchone()
            self.assertEqual(saved["status"], "completed")
            self.assertTrue(saved["completed_at"].endswith("Z"))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_identical_retry_after_reopening_reuses_import(self):
        first = self.ingest(SHOP + SHOP)
        self.store = LedgerStore(self.path)
        again = self.ingest(SHOP + SHOP)
        self.assertEqual(again.import_id, first.import_id)
        self.assertTrue(again.already_imported)
        self.assertEqual((again.inserted_count, again.reused_count), (0, 2))
        self.assertEqual(self.counts(), (2, 1, 2))
        with closing(self.store.connect()) as db:
            self.assertEqual(
                [
                    row[0]
                    for row in db.execute(
                        "SELECT occurrence_index FROM import_rows ORDER BY row_number"
                    )
                ],
                [1, 2],
            )

    def test_invalid_late_row_and_oversized_upload_write_nothing(self):
        with self.assertRaises(CsvValidationError):
            self.ingest(SHOP + "31.02.2026;;1;BAD;EUR;Merchant\n")
        with self.assertRaisesRegex(CsvValidationError, "10 MB"):
            import_csv(
                self.store, b"x" * (10 * 1024 * 1024 + 1), owner_id="local", account_id="default"
            )
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_overlap_automatically_links_existing_and_inserts_new_rows(self):
        self.ingest(SHOP)
        result = self.ingest(CAFE + SHOP)
        self.assertEqual(result.status, "completed")
        self.assertEqual((result.inserted_count, result.reused_count), (1, 1))
        self.assertEqual(result.conflicts, ())
        self.assertEqual(self.counts(), (2, 2, 3))

    def test_automatic_matching_preserves_excess_occurrences_and_reordered_exports(self):
        self.ingest(SHOP)
        result = self.ingest(SHOP + SHOP + CAFE)
        self.assertEqual((result.inserted_count, result.reused_count), (2, 1))
        self.assertEqual(self.counts(), (3, 2, 4))
        reordered = self.ingest(CAFE + SHOP + SHOP)
        self.assertEqual((reordered.inserted_count, reordered.reused_count), (0, 3))
        fewer = self.ingest(CAFE + SHOP)
        self.assertEqual((fewer.inserted_count, fewer.reused_count), (0, 2))
        self.assertEqual(self.counts(), (3, 4, 9))

    def test_explicit_new_choice_preserves_separate_event(self):
        self.ingest(SHOP)
        result = self.ingest(SHOP + CAFE, decisions={2: None})
        self.assertEqual((result.inserted_count, result.reused_count), (2, 0))
        self.assertEqual(self.counts(), (3, 2, 3))

    def test_explicit_link_is_reserved_before_automatic_matching(self):
        self.ingest(SHOP)
        target = self.transaction_id()
        result = self.ingest(SHOP + SHOP + CAFE, decisions={3: target})
        self.assertEqual((result.inserted_count, result.reused_count), (2, 1))
        with closing(self.store.connect()) as db:
            linked = db.execute(
                "SELECT transaction_id FROM import_rows WHERE import_id=? AND row_number=3",
                (result.import_id,),
            ).fetchone()[0]
        self.assertEqual(linked, target)

    def test_invalid_and_stale_decisions_are_rejected_without_changes(self):
        self.ingest(SHOP)
        target = self.transaction_id()
        for decisions in ({2: "missing"}, {99: None}, {2: target, 3: target}):
            with self.subTest(decisions=decisions), self.assertRaises(ValueError):
                self.ingest(SHOP + SHOP, decisions=decisions)
        with self.assertRaises(ValueError):
            self.ingest(CAFE, decisions={2: target})
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_scope_is_checked_and_candidates_never_cross_accounts(self):
        self.ingest(SHOP)
        with self.assertRaisesRegex(ValueError, "Account not found"):
            self.ingest(CAFE, account_id="missing")
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO owners (id) VALUES ('other')")
            db.execute(
                "INSERT INTO accounts (id,owner_id,name,currency) VALUES ('other-account','other','Other','EUR')"
            )
        with self.assertRaisesRegex(ValueError, "Account not found"):
            self.ingest(CAFE, account_id="other-account")
        other = import_csv(
            self.store, (HEADER + SHOP).encode(), owner_id="other", account_id="other-account"
        )
        self.assertEqual(other.inserted_count, 1)
        self.assertEqual(self.counts(), (2, 2, 2))

    def test_fingerprints_preserve_financial_and_context_distinctions(self):
        self.ingest(SHOP)
        for row in (
            SHOP.replace("22.04", "23.04"),
            SHOP.replace("0,29", "0,30"),
            SHOP.replace(";;0,29", ";0,29;"),
            SHOP.replace("SHOP", "SHOP REST"),
            SHOP.replace("Merchant", "Other"),
            SHOP.replace("Merchant", ""),
            SHOP.replace(";;0,29", ";-0,29;"),
        ):
            with self.subTest(row=row):
                self.assertEqual(self.ingest(row).inserted_count, 1)
        normalized = self.ingest(SHOP.replace("SHOP", "  shop  ").replace("Merchant", "MERCHANT"))
        self.assertEqual(normalized.reused_count, 1)

    def test_automatic_links_use_current_candidates(self):
        self.ingest(CAFE)
        cafe_id = self.transaction_id("CAFE")
        self.ingest(SHOP)
        result = self.ingest(SHOP + CAFE, decisions={3: cafe_id})
        self.assertEqual((result.inserted_count, result.reused_count), (0, 2))
        self.assertEqual(self.counts(), (2, 3, 4))

    def test_database_failure_rolls_back_transactions_import_links_and_status(self):
        with closing(self.store.connect()) as db:
            db.execute("""CREATE TRIGGER fail_second_row BEFORE INSERT ON import_rows
            WHEN NEW.row_number=3 BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ingest(SHOP + CAFE)
        self.assertEqual(self.counts(), (0, 0, 0))
        with closing(self.store.connect()) as db:
            self.assertIsNone(
                db.execute("SELECT account_number FROM accounts WHERE id='default'").fetchone()[0]
            )
            db.execute("DROP TRIGGER fail_second_row")
        self.assertEqual(self.ingest(SHOP + CAFE).inserted_count, 2)

    def test_concurrent_identical_uploads_insert_once(self):
        barrier = Barrier(2)

        def run(_):
            barrier.wait(timeout=10)
            return self.ingest(SHOP + SHOP)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertEqual(sum(result.inserted_count for result in results), 2)
        self.assertEqual(sum(result.already_imported for result in results), 1)
        self.assertEqual(len({result.import_id for result in results}), 1)
        self.assertEqual(self.counts(), (2, 1, 2))

    def test_concurrent_overlapping_uploads_reuse_shared_transaction(self):
        barrier = Barrier(2)

        def run(rows):
            barrier.wait(timeout=10)
            return self.ingest(rows)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(run, (SHOP + CAFE, SHOP + "TEST-ACCOUNT;24.04.2026;;3;OTHER;EUR;Other\n"))
            )
        self.assertEqual([result.status for result in results], ["completed", "completed"])
        self.assertEqual(sum(result.inserted_count for result in results), 3)
        self.assertEqual(sum(result.reused_count for result in results), 1)
        self.assertEqual(self.counts(), (3, 2, 4))
