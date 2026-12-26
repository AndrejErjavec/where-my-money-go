from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from app.csv_service import ParsedTransaction

PARSER_VERSION = 2
NORMALIZATION_VERSION = 1
FINGERPRINT_VERSION = 2
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# Normalized counterparty keys (see description_key) the bank shows while a card payment is still
# pending, e.g. over a weekend. Once executed, the bank replaces it with the real name, so an
# imported row with a different counterparty may be the same transaction.
PLACEHOLDER_COUNTERPARTY_KEYS = ("pos terminal",)


@dataclass(frozen=True)
class PreparedTransaction:
    transaction: ParsedTransaction
    description_key: str
    counterparty_key: str
    fingerprint: str
    occurrence_index: int
    # Identity the same row had while a negative BREME was still stored as an expense.
    previous_fingerprint: str | None = None


@dataclass(frozen=True)
class DuplicateCandidate:
    row_number: int
    transaction_ids: tuple[str, ...]


@dataclass(frozen=True)
class ImportResult:
    status: Literal["completed", "needs_review"]
    import_id: str | None
    row_count: int
    inserted_count: int = 0
    reused_count: int = 0
    # Rows left out because the user deleted that transaction earlier.
    skipped_deleted_count: int = 0
    already_imported: bool = False
    conflicts: tuple[DuplicateCandidate, ...] = ()
    account_id: str | None = None
    account_created: bool = False


def plan_import(
    rows: Sequence[PreparedTransaction],
    candidates: Mapping[str, tuple[str, ...]],
    decisions: Mapping[int, str | None],
    *,
    review_fingerprints: frozenset[str] = frozenset(),
) -> tuple[tuple[DuplicateCandidate, ...], dict[int, str | None]]:
    """Reuse each candidate once, preserving excess incoming occurrences.

    Explicit choices take precedence over automatic links. Historical candidates
    without a value date still require review because their full key is unknown.
    """
    if set(decisions) - {row.transaction.row_number for row in rows}:
        raise ValueError("Duplicate decisions reference rows outside this upload.")
    conflicts = []
    targets: dict[int, str | None] = {}
    linked_ids: set[str] = set()
    for target in decisions.values():
        if target is not None:
            if target in linked_ids:
                raise ValueError("An existing transaction may only be linked once per import.")
            linked_ids.add(target)
    available = {fingerprint: iter(matches) for fingerprint, matches in candidates.items()}
    for row in rows:
        row_number = row.transaction.row_number
        matches = candidates[row.fingerprint]
        if row_number in decisions:
            target = decisions[row_number]
            if not matches:
                raise ValueError(
                    "A duplicate decision is stale: its row has no current candidates."
                )
            if target is not None:
                if target not in matches:
                    raise ValueError(
                        "Selected transaction is not a current candidate for this row."
                    )
            targets[row_number] = target
        elif matches and row.fingerprint in review_fingerprints:
            conflicts.append(DuplicateCandidate(row_number, matches))
        else:
            target = next(
                (match for match in available[row.fingerprint] if match not in linked_ids), None
            )
            targets[row_number] = target
            if target is not None:
                linked_ids.add(target)
    return tuple(conflicts), targets
