import csv
import io
import unittest
from datetime import date
from decimal import localcontext
from pathlib import Path

from app.csv_service import (
    CsvValidationError,
    parse_and_transform,
    parse_confirmed_categories,
    parse_for_recategorization,
    parse_transaction_context,
    parse_transactions,
    render_csv,
)


class CsvServiceTests(unittest.TestCase):
    def test_extracts_context_from_bank_and_prior_output(self):
        bank = "DOBRO;BREME;NAMEN;UDELEŽENEC - NAZIV\n;10,00;SHOP;Shop Ltd\n20,00;;SALARY;Employer\n".encode(
            "utf-8"
        )
        self.assertEqual(
            parse_transaction_context(bank),
            [
                ("SHOP", "expense", "Shop Ltd"),
                ("SALARY", "income", "Employer"),
            ],
        )
        prior = "tip;NAMEN;UDELEŽENEC - NAZIV\nbreme;SHOP;Shop Ltd\n".encode("utf-8")
        self.assertEqual(parse_transaction_context(prior), [("SHOP", "expense", "Shop Ltd")])

    def test_transforms_cp1250_and_preserves_decimal_comma(self):
        raw = "DATUM;DOBRO;BREME;NAMEN\r\n22.04.2026;;1,18;Živila\r\n23.04.2026;25,00;;Plača\r\n".encode(
            "cp1250"
        )
        parsed = parse_and_transform(raw)

        self.assertEqual(parsed.fieldnames, ["DATUM", "tip", "znesek", "NAMEN", "category"])
        self.assertEqual(parsed.rows[0]["tip"], "breme")
        self.assertEqual(parsed.rows[0]["znesek"], "1,18")
        self.assertEqual(parsed.rows[1]["tip"], "dobro")

        rendered = render_csv(parsed).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(rendered), delimiter=";"))
        self.assertEqual(rows[0]["NAMEN"], "Živila")
        self.assertNotIn("DOBRO", rows[0])
        self.assertNotIn("BREME", rows[0])

    def test_rejects_ambiguous_amounts(self):
        raw = b"DOBRO;BREME;NAMEN\n1,00;2,00;test\n"
        with self.assertRaisesRegex(CsvValidationError, "both DOBRO and BREME"):
            parse_and_transform(raw)

    def test_rejects_malformed_amount(self):
        raw = b"DOBRO;BREME;NAMEN\n;1.2.3;test\n"
        with self.assertRaisesRegex(CsvValidationError, "invalid amount"):
            parse_and_transform(raw)

    def test_reads_confirmed_category_pairs(self):
        raw = "NAMEN;category\nŽivila;Groceries\n".encode("cp1250")
        self.assertEqual(parse_confirmed_categories(raw), {"Živila": "Groceries"})

    def test_reads_existing_categorized_csv_for_recategorization(self):
        raw = "DATUM;NAMEN;category\n22.04.2026;SPAR KOPER;Old tag\n".encode("utf-8")
        parsed = parse_for_recategorization(raw)
        self.assertEqual(parsed.fieldnames, ["DATUM", "NAMEN", "category"])
        self.assertEqual(parsed.rows[0]["NAMEN"], "SPAR KOPER")
        self.assertEqual(parsed.rows[0]["category"], "")


class StructuredTransactionTests(unittest.TestCase):
    header = "DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;UDELEŽENEC - NAZIV;RAČUN\n"

    def parse_row(self, row):
        return parse_transactions((self.header + row + ";TEST-ACCOUNT\n").encode("utf-8"))

    def test_full_bank_fixture_and_explicit_header_variants(self):
        raw = Path(__file__).with_name("fixtures").joinpath("bank-export.csv").read_bytes()
        text = raw.decode("utf-8-sig")
        source_rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        variants = text.replace("ŠT.", "äT.").replace("Č", "»").replace("Ž", "é")
        # Transform the header only: transaction descriptions are never repaired.
        variant_header = variants.splitlines()[0]
        variant = variant_header + text[text.index("\n") :]
        for content in (text, variant):
            for encoding in ("utf-8", "utf-8-sig", "cp1250"):
                with self.subTest(encoding=encoding, header=content.splitlines()[0]):
                    expense, income = parse_transactions(content.encode(encoding))
                    self.assertEqual(expense.account_number, "TEST-ACCOUNT")
                    self.assertEqual(expense.transaction_date, date(2026, 4, 9))
                    self.assertEqual(expense.booking_date, date(2026, 4, 12))
                    self.assertEqual(expense.amount_minor, 1234)
                    self.assertEqual(expense.namen, source_rows[0]["NAMEN"])
                    self.assertEqual(expense.counterparty, "Synthetic merchant")
                    self.assertEqual(income.direction, "income")

    def test_account_is_required_and_header_alias_collisions_are_rejected(self):
        with self.assertRaisesRegex(CsvValidationError, "RAČUN"):
            parse_transactions((self.header + "1.2.2026;;1;SHOP;EUR;;\n").encode())
        with self.assertRaisesRegex(CsvValidationError, "unique"):
            parse_transactions((self.header.strip() + ";RA»UN\n").encode())

    def test_bank_exports_may_omit_trailing_optional_cells(self):
        text = (
            Path(__file__)
            .with_name("fixtures")
            .joinpath("bank-export.csv")
            .read_text(encoding="utf-8-sig")
        )
        source = list(csv.reader(io.StringIO(text), delimiter=";"))
        expected = parse_transactions(text.encode())
        headers = [
            source[0],
            [name.replace("Č", "»").replace("Ž", "é") for name in source[0]],
        ]
        for header in headers:
            for omitted in (1, 5):
                for encoding in ("utf-8-sig", "cp1250"):
                    with self.subTest(header=header, omitted=omitted, encoding=encoding):
                        output = io.StringIO(newline="")
                        writer = csv.writer(output, delimiter=";")
                        writer.writerow(header)
                        writer.writerows(row[:-omitted] for row in source[1:])
                        self.assertEqual(
                            parse_transactions(output.getvalue().encode(encoding)), expected
                        )

    def test_omitted_optional_counterparty_and_booking_date_are_none(self):
        raw = (
            "RAČUN;DATUM VALUTE;DOBRO;BREME;NAMEN;VALUTA;recipient;DATUM KNJIŽENJA\n"
            'TEST-ACCOUNT;1.1.2026;;1,00;"SHOP;\nREST";EUR\n'
            "TEST-ACCOUNT;2.1.2026;;2,00;SHOP;EUR;Merchant\n"
        )
        first, second = parse_transactions(raw.encode())
        self.assertEqual((first.row_number, second.row_number), (2, 4))
        self.assertEqual(first.namen, "SHOP;\nREST")
        self.assertIsNone(first.counterparty)
        self.assertEqual(second.counterparty, "Merchant")
        self.assertIsNone(first.booking_date)
        self.assertIsNone(second.booking_date)

    def test_missing_trailing_required_columns_are_rejected_in_any_order(self):
        required = ["RAČUN", "DATUM VALUTE", "DOBRO", "BREME", "NAMEN", "VALUTA"]
        values = ["TEST-ACCOUNT", "1.1.2026", "", "1,00", "SHOP", "EUR"]
        for index, name in enumerate(required):
            with self.subTest(column=name):
                header = required[:index] + required[index + 1 :] + [name, "recipient"]
                row = values[:index] + values[index + 1 :]
                raw = ";".join(header) + "\n" + ";".join(row) + "\n"
                with self.assertRaisesRegex(CsvValidationError, "column count"):
                    parse_transactions(raw.encode())

    def test_parses_original_text_dates_money_and_direction_in_supported_encodings(self):
        text = (
            self.header
            + "22.04.2026;;1.234,56;  Živila REST 2  ;EUR;  Trgovina d.o.o.  ;TEST-ACCOUNT\n"
            + "2026-04-23;25,00;;Plača;eur;Employer;TEST-ACCOUNT\n"
        )
        for encoding in ("utf-8", "utf-8-sig", "cp1250"):
            with self.subTest(encoding=encoding):
                expense, income = parse_transactions(text.encode(encoding))
                self.assertEqual(expense.row_number, 2)
                self.assertEqual(expense.transaction_date, date(2026, 4, 22))
                self.assertEqual(expense.direction, "expense")
                self.assertEqual(expense.amount_minor, 123456)
                self.assertEqual(expense.original_amount, "1.234,56")
                self.assertEqual(expense.currency, "EUR")
                self.assertEqual(expense.namen, "  Živila REST 2  ")
                self.assertEqual(expense.counterparty, "  Trgovina d.o.o.  ")
                self.assertEqual(income.row_number, 3)
                self.assertEqual(income.transaction_date, date(2026, 4, 23))
                self.assertEqual(income.direction, "income")
                self.assertEqual(income.amount_minor, 2500)

    def test_header_whitespace_and_case_and_absent_optional_columns(self):
        raw = " datum valute ; dobro ; breme ; namen ; račun \n29.02.2024;;0,01;SHOP;TEST-ACCOUNT\n"
        transaction = parse_transactions(raw.encode())[0]
        self.assertEqual(transaction.amount_minor, 1)
        self.assertEqual(transaction.currency, "EUR")
        self.assertIsNone(transaction.counterparty)
        self.assertEqual(transaction.transaction_date, date(2024, 2, 29))

    def test_counterparty_fallback_preserves_source_text_and_missing_is_none(self):
        raw = self.header.rstrip("\n") + ";recipient\n"
        raw += "01.01.2026;;1;SHOP;EUR;;TEST-ACCOUNT;  Merchant  \n"
        raw += "01.01.2026;;1;SHOP;EUR;Primary;TEST-ACCOUNT;Secondary\n"
        raw += "01.01.2026;;1;SHOP;EUR; ;TEST-ACCOUNT; \n"
        rows = parse_transactions(raw.encode())
        self.assertEqual([row.counterparty for row in rows], ["  Merchant  ", "Primary", None])

    def test_exact_money_and_sign_do_not_depend_on_decimal_context(self):
        for text, minor in [
            ("0", 0),
            ("0,29", 29),
            ("12.34", 1234),
            ("1 234,56", 123456),
            ("1\u00a0234,56", 123456),
            ("+12,34", 1234),
            ("92233720368547758,07", 2**63 - 1),
        ]:
            with self.subTest(amount=text), localcontext() as context:
                context.prec = 2
                transaction = self.parse_row(f"01.01.2026;;{text};SHOP;EUR;")[0]
                self.assertEqual(transaction.amount_minor, minor)
                self.assertEqual(transaction.direction, "expense")

    def test_signed_amounts_keep_exact_magnitude_in_either_column(self):
        for row, direction, minor in [
            (";-12,34", "income", 1234),
            (";-92233720368547758,07", "income", 2**63 - 1),
            ("-12,34;", "income", -1234),
            ("-92233720368547758,08;", "income", -(2**63)),
        ]:
            with self.subTest(amount=row):
                transaction = self.parse_row(f"01.01.2026;{row};SHOP;EUR;")[0]
                self.assertEqual(
                    (transaction.direction, transaction.amount_minor), (direction, minor)
                )

    def test_rejects_unsupported_precision_invalid_amounts_and_overflow(self):
        for text in (
            "0,001",
            "1,230",
            "1.234",
            "NaN",
            "Infinity",
            "1e2",
            "1.2.3",
            "1,2,3",
            "92233720368547758,08",
            "-92233720368547758,08",
            "9" * 100,
        ):
            with self.subTest(amount=text), self.assertRaises(CsvValidationError):
                self.parse_row(f"01.01.2026;;{text};SHOP;EUR;")

    def test_rejects_invalid_and_ambiguous_dates(self):
        for text in (
            "",
            "29.02.2025",
            "31.04.2026",
            "2026-13-01",
            "01/02/2026",
            "2026-01-01T00:00:00",
        ):
            with (
                self.subTest(date=text),
                self.assertRaisesRegex(CsvValidationError, "Row 2: DATUM"),
            ):
                self.parse_row(f"{text};;1;SHOP;EUR;")

    def test_rejects_empty_or_unsupported_currency_without_using_default(self):
        for currency in ("", "USD", "JPY", "978"):
            with (
                self.subTest(currency=currency),
                self.assertRaisesRegex(CsvValidationError, "VALUTA"),
            ):
                self.parse_row(f"01.01.2026;;1;SHOP;{currency};")
        with self.assertRaisesRegex(CsvValidationError, "account currency"):
            parse_transactions(
                (self.header + "01.01.2026;;1;SHOP;EUR;;TEST-ACCOUNT\n").encode(),
                default_currency="USD",
            )

    def test_rejects_both_or_neither_amount_and_blank_description(self):
        for row in ("01.01.2026;1;2;SHOP;EUR;", "01.01.2026;;;SHOP;EUR;", "01.01.2026;;1; ;EUR;"):
            with self.subTest(row=row), self.assertRaises(CsvValidationError):
                self.parse_row(row)

    def test_rejects_missing_duplicate_and_empty_headers(self):
        for header in (
            "DOBRO;BREME;NAMEN",
            "DATUM VALUTE;DOBRO;NAMEN",
            "DATUM VALUTE;BREME;NAMEN",
            "DATUM VALUTE;DOBRO;BREME",
            self.header.strip() + "; namen",
            self.header.strip() + ";",
            "",
        ):
            with self.subTest(header=header), self.assertRaises(CsvValidationError):
                parse_transactions((header + "\n").encode())

    def test_rejects_empty_uploads_mismatched_rows_and_invalid_quoting(self):
        for suffix in (
            "",
            "01.01.2026;;1;SHOP;EUR\n",
            "01.01.2026;;1;SHOP;EUR;;TEST-ACCOUNT;EXTRA\n",
            '01.01.2026;;1;"unclosed;EUR;\n',
            "\n",
        ):
            with self.subTest(suffix=suffix), self.assertRaises(CsvValidationError):
                parse_transactions((self.header + suffix).encode())

    def test_late_invalid_row_rejects_complete_upload(self):
        raw = (
            self.header
            + "01.01.2026;;1;SHOP;EUR;Merchant;TEST-ACCOUNT\n31.02.2026;;2;SHOP;EUR;Merchant;TEST-ACCOUNT\n"
        )
        with self.assertRaisesRegex(CsvValidationError, "Row 3"):
            parse_transactions(raw.encode())

    def test_column_mismatch_reports_counts_without_exposing_values(self):
        for row, count in (
            ("01.01.2026;;1;PRIVATE DESCRIPTION;EUR", 5),
            ("01.01.2026;;1;PRIVATE;DESCRIPTION;EUR;;TEST-ACCOUNT", 8),
        ):
            with self.subTest(count=count):
                with self.assertRaises(CsvValidationError) as error:
                    parse_transactions((self.header + row + "\n").encode())
                self.assertEqual(
                    str(error.exception),
                    "Row 2: column count does not match the header "
                    f"(expected 7, found {count}). "
                    "Check missing or extra semicolons and quote fields containing semicolons.",
                )

    def test_quoted_fields_and_physical_row_references_are_preserved(self):
        raw = (
            self.header
            + '01.01.2026;;1;"SHOP;\nREST";EUR;Merchant;TEST-ACCOUNT\n01.01.2026;;1;SHOP;EUR;Merchant;TEST-ACCOUNT\n'
        )
        rows = parse_transactions(raw.encode())
        self.assertEqual([row.row_number for row in rows], [2, 4])
        self.assertEqual(rows[0].namen, "SHOP;\nREST")


if __name__ == "__main__":
    unittest.main()
