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


@dataclass(frozen=True)
class PreparedTransaction:
    transaction: ParsedTransaction
    description_key: str
    counterparty_key: str
    fingerprint: str
    occurrence_index: int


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
    already_imported: bool = False
    conflicts: tuple[DuplicateCandidate, ...] = ()


def plan_import(
    rows: Sequence[PreparedTransaction],
    candidates: Mapping[str, tuple[str, ...]],
    decisions: Mapping[int, str | None],
) -> tuple[tuple[DuplicateCandidate, ...], dict[int, str | None]]:
    """None explicitly means a new event; a supplied ID links one existing event."""
    if set(decisions) - {row.transaction.row_number for row in rows}:
        raise ValueError("Duplicate decisions reference rows outside this upload.")
    conflicts = []
    targets: dict[int, str | None] = {}
    linked_ids: set[str] = set()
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
                if target in linked_ids:
                    raise ValueError("An existing transaction may only be linked once per import.")
                linked_ids.add(target)
            targets[row_number] = target
        elif matches:
            conflicts.append(DuplicateCandidate(row_number, matches))
        else:
            targets[row_number] = None
    return tuple(conflicts), targets
