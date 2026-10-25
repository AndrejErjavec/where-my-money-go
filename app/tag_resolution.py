from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.taxonomy import ClassifierVersion

TagSource = Literal["override", "exact_rule", "description_rule", "ai", "unknown", "legacy_cache"]


@dataclass(frozen=True)
class TagDecision:
    category: str
    source: TagSource
    reviewed: bool = False
    source_id: str | None = None
    source_revision: str | None = None


def resolve_tag(
    allowed: set[str],
    *,
    override: TagDecision | None = None,
    exact: TagDecision | None = None,
    broad: TagDecision | None = None,
    suggestion: TagDecision | None = None,
) -> TagDecision | None:
    """Choose the first applicable decision; Unknown is a category, not a miss."""
    for decision in (override, exact, broad, suggestion):
        if decision is not None and decision.category in allowed:
            return decision
    return None


@dataclass(frozen=True)
class ResolvedTag:
    transaction_id: str
    version_id: str
    category_id: str
    decision: TagDecision
    revision: int
    classifier: ClassifierVersion | None = None

    @property
    def needs_classification(self) -> bool:
        return self.decision.source == "unknown"


class TagRevisionConflict(ValueError):
    """A classification response must not overwrite newer persisted tag state."""
