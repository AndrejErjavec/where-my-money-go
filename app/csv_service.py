from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal


class CsvValidationError(ValueError):
    """Raised when an uploaded bank export cannot be transformed safely."""


@dataclass(frozen=True)
class ParsedCsv:
    rows: list[dict[str, str]]
    fieldnames: list[str]


@dataclass(frozen=True)
class ParsedTransaction:
    row_number: int
    account_number: str
    transaction_date: date
    booking_date: date | None
    direction: Literal["income", "expense"]
    amount_minor: int
    currency: str
    namen: str
    counterparty: str | None
    original_amount: str


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1250"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CsvValidationError("CSV encoding must be UTF-8 or Windows-1250.")


def _find_column(fieldnames: Sequence[str], expected: str) -> str:
    match = next(
        (name for name in fieldnames if name.strip().casefold() == expected.casefold()), None
    )
    if match is None:
        raise CsvValidationError(f'Missing required column "{expected}".')
    return match


def is_negative(value: str) -> bool:
    """Whether an amount as written by the bank is below zero; ``-0,00`` is not."""
    cleaned = value.strip().replace(" ", "").replace("\u00a0", "")
    return cleaned.startswith("-") and any(digit in "123456789" for digit in cleaned)


# The bank exports some incoming money as a negative BREME (debit) amount. Every parser here
# reads such a row as income of the same size.


def parse_transaction_context(raw: bytes) -> list[tuple[str, str, str]]:
    """Extract display context from a raw bank export or categorized CSV."""
    reader = csv.DictReader(io.StringIO(_decode(raw)), delimiter=";")
    if not reader.fieldnames:
        raise CsvValidationError("CSV has no header row.")
    fields = {name.strip().casefold(): name for name in reader.fieldnames}
    namen = fields.get("namen")
    if not namen:
        raise CsvValidationError('Missing required column "NAMEN".')
    observations = []
    for row_number, row in enumerate(reader, start=2):
        if None in row:
            raise CsvValidationError(f"Row {row_number}: too many columns.")

        def value(name: str) -> str:
            return (row.get(fields.get(name, "")) or "").strip()

        tip = value("tip").casefold()
        transaction_type = {"dobro": "income", "breme": "expense"}.get(tip, "")
        debit = value("znesek")
        if not transaction_type:
            incoming, outgoing = value("dobro"), value("breme")
            debit = outgoing
            if bool(incoming) != bool(outgoing):
                transaction_type = "income" if incoming else "expense"
        if transaction_type == "expense" and is_negative(debit):
            transaction_type = "income"
        observations.append(
            (
                (row.get(namen) or "").strip(),
                transaction_type,
                value("udeleženec - naziv") or value("recipient"),
            )
        )
    return observations


def original_tags(raw: bytes) -> list[str]:
    reader = csv.DictReader(io.StringIO(_decode(raw)), delimiter=";")
    field = next(
        (name for name in reader.fieldnames or [] if name.strip().casefold() == "category"), ""
    )
    return [(row.get(field) or "").strip() for row in reader]


def _decimal_amount(value: str, row_number: int) -> Decimal:
    cleaned = value.strip().replace(" ", "").replace("\u00a0", "")
    slovenian = re.fullmatch(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?", cleaned)
    decimal_point = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", cleaned)
    if not (slovenian or decimal_point):
        raise CsvValidationError(f"Row {row_number}: invalid amount {value!r}.")
    normalized = cleaned.replace(".", "").replace(",", ".") if "," in cleaned else cleaned
    try:
        return Decimal(normalized)
    except InvalidOperation as exc:
        raise CsvValidationError(f"Row {row_number}: invalid amount {value!r}.") from exc


def _validate_amount(value: str, row_number: int) -> str:
    _decimal_amount(value, row_number)
    return value.strip()


def _parse_date(value: str, row_number: int, field: str) -> date:
    cleaned = value.strip()
    try:
        if re.fullmatch(r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}", cleaned):
            day, month, year = cleaned.split(".")
            return date(int(year), int(month), int(day))
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", cleaned):
            return date.fromisoformat(cleaned)
    except ValueError:
        pass
    raise CsvValidationError(
        f"Row {row_number}: {field} must be a valid D.M.YYYY or YYYY-MM-DD date."
    )


def _eur_minor_units(value: str, row_number: int) -> int:
    amount = _decimal_amount(value, row_number)
    # No rounding, including when the caller changed the decimal context.
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise CsvValidationError(
            f"Row {row_number}: EUR amounts may have at most two decimal places."
        )
    if amount.copy_abs() > Decimal("92233720368547758.08"):
        raise CsvValidationError(f"Row {row_number}: amount exceeds the SQLite integer range.")
    numerator, denominator = amount.as_integer_ratio()
    minor = numerator * 100 // denominator
    if not -(2**63) <= minor <= 2**63 - 1:
        raise CsvValidationError(f"Row {row_number}: amount exceeds the SQLite integer range.")
    return minor


def parse_transactions(raw: bytes, *, default_currency: str = "EUR") -> list[ParsedTransaction]:
    """Validate a complete bank export without modifying it or performing I/O.

    Only EUR is supported initially. The account default applies only when the
    VALUTA column is absent; a present but empty currency is invalid. Direction
    comes from DOBRO/BREME, except that a negative BREME is income with a positive
    amount. ``original_amount`` always keeps the amount exactly as written.
    """
    if default_currency.strip().upper() != "EUR":
        raise CsvValidationError("Only EUR is supported as the account currency.")
    reader = csv.reader(io.StringIO(_decode(raw), newline=""), delimiter=";", strict=True)
    transactions: list[ParsedTransaction] = []
    try:
        headers = next(reader, None)
        if not headers:
            raise CsvValidationError("CSV has no header row.")
        aliases = {
            "ra»un": "račun",
            "datum knjiéenja": "datum knjiženja",
            "udeleéenec - naziv": "udeleženec - naziv",
        }
        keys = [
            aliases.get(header.strip().casefold(), header.strip().casefold()) for header in headers
        ]
        if any(not key for key in keys) or len(set(keys)) != len(keys):
            raise CsvValidationError("CSV headers must be non-empty and unique (case-insensitive).")
        required = ("RAČUN", "DATUM VALUTE", "DOBRO", "BREME", "NAMEN")
        for name in required:
            _find_column(keys, name)
        fields = {key: index for index, key in enumerate(keys)}
        # Bank exports may omit empty cells at the end. Required columns,
        # including VALUTA when declared, must still have a cell in every row.
        required_cells = {name.casefold() for name in required} | {"valuta"}
        minimum_columns = 1 + max(fields[key] for key in fields if key in required_cells)
        while True:
            row_number = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not minimum_columns <= len(values) <= len(headers):
                raise CsvValidationError(
                    f"Row {row_number}: column count does not match the header "
                    f"(expected {len(headers)}, found {len(values)}). "
                    "Check missing or extra semicolons and quote fields containing semicolons."
                )
            values.extend([""] * (len(headers) - len(values)))

            def value(name: str) -> str:
                index = fields.get(name)
                return values[index] if index is not None else ""

            incoming, outgoing = value("dobro").strip(), value("breme").strip()
            if bool(incoming) == bool(outgoing):
                raise CsvValidationError(
                    f"Row {row_number}: exactly one of DOBRO and BREME must contain an amount."
                )
            account_number = "".join(value("račun").split()).upper()
            if not account_number:
                raise CsvValidationError(f"Row {row_number}: RAČUN is required.")
            namen = value("namen")
            if not namen.strip():
                raise CsvValidationError(f"Row {row_number}: NAMEN is required.")
            currency = value("valuta").strip().upper() if "valuta" in fields else "EUR"
            if currency != "EUR":
                raise CsvValidationError(f"Row {row_number}: VALUTA must contain EUR.")
            counterparty = value("udeleženec - naziv")
            if not counterparty.strip():
                counterparty = value("recipient")
            direction: Literal["income", "expense"] = "income" if incoming else "expense"
            amount_minor = _eur_minor_units(incoming or outgoing, row_number)
            if outgoing and amount_minor < 0:
                direction, amount_minor = "income", -amount_minor
                if amount_minor >= 2**63:
                    raise CsvValidationError(
                        f"Row {row_number}: amount exceeds the SQLite integer range."
                    )
            transactions.append(
                ParsedTransaction(
                    row_number=row_number,
                    account_number=account_number,
                    transaction_date=_parse_date(value("datum valute"), row_number, "DATUM VALUTE"),
                    booking_date=(
                        _parse_date(value("datum knjiženja"), row_number, "DATUM KNJIŽENJA")
                        if value("datum knjiženja").strip()
                        else None
                    ),
                    direction=direction,
                    amount_minor=amount_minor,
                    currency=currency,
                    namen=namen,
                    counterparty=counterparty if counterparty.strip() else None,
                    original_amount=value("dobro") if incoming else value("breme"),
                )
            )
    except csv.Error as exc:
        raise CsvValidationError(f"CSV syntax error near line {reader.line_num}.") from exc
    if not transactions:
        raise CsvValidationError("CSV contains no transaction rows.")
    return transactions


def parse_and_transform(raw: bytes) -> ParsedCsv:
    """Parse a bank CSV and replace DOBRO/BREME with tip/znesek.

    The original amount spelling is retained so Slovenian decimal commas round-trip
    without a lossy float conversion.
    """
    text = _decode(raw)
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    if not reader.fieldnames:
        raise CsvValidationError("CSV has no header row.")

    original_fields = [name.strip() for name in reader.fieldnames]
    dobro = _find_column(original_fields, "DOBRO")
    breme = _find_column(original_fields, "BREME")
    namen = _find_column(original_fields, "NAMEN")

    output_fields: list[str] = []
    for field in original_fields:
        if field == dobro:
            output_fields.extend(["tip", "znesek"])
        elif field != breme:
            output_fields.append(field)
        if field == namen:
            output_fields.append("category")

    rows: list[dict[str, str]] = []
    for row_number, source_row in enumerate(reader, start=2):
        if None in source_row:
            raise CsvValidationError(f"Row {row_number}: too many columns.")

        incoming = (source_row.get(dobro) or "").strip()
        outgoing = (source_row.get(breme) or "").strip()
        if bool(incoming) == bool(outgoing):
            state = "both" if incoming else "neither"
            raise CsvValidationError(
                f"Row {row_number}: {state} DOBRO and BREME contain an amount. Exactly one is required."
            )

        tip = "dobro" if incoming else "breme"
        amount = _validate_amount(incoming or outgoing, row_number)
        if tip == "breme" and is_negative(amount):
            tip, amount = "dobro", amount.replace("-", "", 1).strip()
        transformed = {
            field: (source_row.get(field) or "").strip()
            for field in original_fields
            if field not in (dobro, breme)
        }
        transformed["tip"] = tip
        transformed["znesek"] = amount
        transformed["category"] = ""
        rows.append(transformed)

    if not rows:
        raise CsvValidationError("CSV contains no transaction rows.")
    return ParsedCsv(rows=rows, fieldnames=output_fields)


def parse_for_recategorization(raw: bytes) -> ParsedCsv:
    """Read either a bank export or a previously categorized CSV.

    A bank export is transformed just as it is during first categorization. A
    prior output is kept intact apart from replacing its category values.
    """
    text = _decode(raw)
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    if not reader.fieldnames:
        raise CsvValidationError("CSV has no header row.")
    fields = [name.strip() for name in reader.fieldnames]
    folded = {field.casefold() for field in fields}
    if "dobro" in folded and "breme" in folded:
        return parse_and_transform(raw)

    namen = _find_column(fields, "NAMEN")
    category = next((field for field in fields if field.casefold() == "category"), None)
    output_fields = list(fields)
    if category is None:
        position = output_fields.index(namen) + 1
        output_fields.insert(position, "category")
        category = "category"
    elif category != "category":
        output_fields[output_fields.index(category)] = "category"

    rows: list[dict[str, str]] = []
    for row_number, source_row in enumerate(reader, start=2):
        if None in source_row:
            raise CsvValidationError(f"Row {row_number}: too many columns.")
        description = (source_row.get(namen) or "").strip()
        if not description:
            raise CsvValidationError(f"Row {row_number}: NAMEN is required.")
        row = {field: (source_row.get(field) or "").strip() for field in fields}
        row[category] = ""
        if category != "category":
            row["category"] = ""
        rows.append(row)
    if not rows:
        raise CsvValidationError("CSV contains no transaction rows.")
    return ParsedCsv(rows=rows, fieldnames=output_fields)


def render_csv(parsed: ParsedCsv) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=parsed.fieldnames,
        delimiter=";",
        lineterminator="\r\n",
        extrasaction="ignore",
    )
    writer.writeheader()
    writer.writerows(parsed.rows)
    return output.getvalue().encode("utf-8-sig")


def parse_confirmed_categories(raw: bytes) -> dict[str, str]:
    text = _decode(raw)
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    if not reader.fieldnames:
        raise CsvValidationError("CSV has no header row.")
    namen = _find_column(reader.fieldnames, "NAMEN")
    category = _find_column(reader.fieldnames, "category")
    assignments: dict[str, str] = {}
    normalized: dict[str, str] = {}
    for row_number, row in enumerate(reader, start=2):
        description = (row.get(namen) or "").strip()
        assigned = (row.get(category) or "").strip()
        if not description or not assigned:
            raise CsvValidationError(f"Row {row_number}: NAMEN and category are required.")
        from app.cache import description_key

        key = description_key(description)
        if key in normalized and normalized[key] != assigned:
            raise CsvValidationError(
                f"Row {row_number}: conflicting categories for the same NAMEN value."
            )
        normalized[key] = assigned
        assignments[description] = assigned
    if not assignments:
        raise CsvValidationError("CSV contains no confirmed categories.")
    return assignments
