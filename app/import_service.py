from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from typing import TYPE_CHECKING

from app.cache import description_key
from app.csv_service import (
    CsvValidationError,
    ParsedTransaction,
    is_negative,
    parse_transactions,
)
from app.import_rules import MAX_UPLOAD_BYTES, ImportResult, PreparedTransaction

if TYPE_CHECKING:
    from app.ledger import LedgerStore


def transaction_fingerprint(
    transaction_date: date,
    direction: str,
    amount_minor: int,
    currency: str,
    namen_key: str,
    counterparty_key: str,
) -> str:
    identity = (
        transaction_date.isoformat(),
        direction,
        amount_minor,
        currency,
        namen_key,
        counterparty_key,
    )
    return hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def prepare_transactions(transactions: Sequence[ParsedTransaction]) -> list[PreparedTransaction]:
    """Build conservative versioned identities without treating them as unique IDs."""
    occurrences: Counter[str] = Counter()
    prepared = []
    for transaction in transactions:
        namen_key = description_key(transaction.namen)
        counterparty_key = description_key(transaction.counterparty or "")
        fingerprint = transaction_fingerprint(
            transaction.transaction_date,
            transaction.direction,
            transaction.amount_minor,
            transaction.currency,
            namen_key,
            counterparty_key,
        )
        occurrences[fingerprint] += 1
        previous_fingerprint = None
        if (
            transaction.direction == "income"
            and transaction.amount_minor > 0
            and is_negative(transaction.original_amount)
        ):
            previous_fingerprint = transaction_fingerprint(
                transaction.transaction_date,
                "expense",
                -transaction.amount_minor,
                transaction.currency,
                namen_key,
                counterparty_key,
            )
        prepared.append(
            PreparedTransaction(
                transaction,
                namen_key,
                counterparty_key,
                fingerprint,
                occurrences[fingerprint],
                previous_fingerprint,
            )
        )
    return prepared


def import_csv(
    store: LedgerStore,
    raw: bytes,
    *,
    owner_id: str,
    account_id: str | None,
    decisions: Mapping[int, str | None] | None = None,
) -> ImportResult:
    """Import within a trusted local scope. Owner IDs are not authorization.

    Validate the entire file before beginning the database write operation. No
    AI work occurs here; callers must run blocking ingestion off the event loop.
    """
    if len(raw) > MAX_UPLOAD_BYTES:
        raise CsvValidationError("CSV may not exceed 10 MB.")
    rows = prepare_transactions(parse_transactions(raw))
    if len({row.transaction.account_number for row in rows}) != 1:
        raise CsvValidationError("All rows in an upload must belong to the same RAČUN.")
    return store.ingest(
        owner_id=owner_id,
        account_id=account_id,
        file_hash=hashlib.sha256(raw).hexdigest(),
        rows=rows,
        decisions=decisions if decisions is not None else {},
    )
