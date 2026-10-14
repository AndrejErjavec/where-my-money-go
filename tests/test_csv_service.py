import csv
import io
import unittest

from app.csv_service import (
    CsvValidationError,
    ParsedCsv,
    parse_and_transform,
    parse_confirmed_categories,
    parse_for_recategorization,
    parse_transaction_context,
    render_csv,
)


class CsvServiceTests(unittest.TestCase):
    def test_extracts_context_from_bank_and_prior_output(self):
        bank = "DOBRO;BREME;NAMEN;UDELEŽENEC - NAZIV\n;10,00;SHOP;Shop Ltd\n20,00;;SALARY;Employer\n".encode("utf-8")
        self.assertEqual(parse_transaction_context(bank), [
            ("SHOP", "expense", "Shop Ltd"), ("SALARY", "income", "Employer"),
        ])
        prior = "tip;NAMEN;UDELEŽENEC - NAZIV\nbreme;SHOP;Shop Ltd\n".encode("utf-8")
        self.assertEqual(parse_transaction_context(prior), [("SHOP", "expense", "Shop Ltd")])

    def test_transforms_cp1250_and_preserves_decimal_comma(self):
        raw = "DATUM;DOBRO;BREME;NAMEN\r\n22.04.2026;;1,18;Živila\r\n23.04.2026;25,00;;Plača\r\n".encode("cp1250")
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


if __name__ == "__main__":
    unittest.main()
