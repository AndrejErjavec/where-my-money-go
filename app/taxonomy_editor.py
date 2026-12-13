"""Atomic category edits: rename, add, recolor and delete.

One edit is a single SQLite transaction. A taxonomy revision invalidates every
stored tag projection, so the edit also re-resolves all tags (no AI call), copies
still-valid AI suggestions to the new revision, and clears human decisions that
pointed at deleted categories. Colors are presentation and live outside the
taxonomy fingerprint.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from app.category_colors import InvalidColor, assign_distinct, next_free_color, normalize_color
from app.ledger import LOCAL_OWNER_ID
from app.tag_resolution import TagDecision
from app.tag_store import TagStore
from app.taxonomy import (
    REVIEW_CATEGORY,
    CategoryDefinition,
    CategoryDraft,
    ClassifierVersion,
    TaxonomyConflict,
    TaxonomySnapshot,
)

RetagScope = Literal["all", "unknown"]


@dataclass(frozen=True)
class CategoryEdit:
    id: str | None
    definition: CategoryDefinition
    color: str | None = None


@dataclass(frozen=True)
class CategoryView:
    id: str
    definition: CategoryDefinition
    color: str
    transaction_count: int


@dataclass(frozen=True)
class TaxonomyView:
    snapshot: TaxonomySnapshot
    categories: tuple[CategoryView, ...]


@dataclass(frozen=True)
class RemovedCategory:
    id: str
    name: str
    transaction_count: int


@dataclass(frozen=True)
class TaxonomyEditResult:
    view: TaxonomyView
    changed: bool
    added: tuple[str, ...]
    removed: tuple[RemovedCategory, ...]
    cleared_decisions: int


@dataclass(frozen=True)
class RetagPreview:
    scope: RetagScope
    transactions: int
    descriptions: int
    estimated_api_calls: int


class TaxonomyEditor:
    def __init__(self, store: TagStore):
        self.store = store

    # -- reads -----------------------------------------------------------

    def view(self, owner_id: str, taxonomy_id: str) -> TaxonomyView:
        snapshot = self.store.current_taxonomy(owner_id, taxonomy_id)
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            colors = self._ensure_colors(db, owner_id, snapshot, {})
            counts = self._counts(db, owner_id, snapshot)
        return self._view(snapshot, colors, counts)

    @staticmethod
    def _view(
        snapshot: TaxonomySnapshot, colors: dict[str, str], counts: dict[str, int]
    ) -> TaxonomyView:
        return TaxonomyView(
            snapshot,
            tuple(
                CategoryView(c.id, c.definition, colors[c.id], counts.get(c.id, 0))
                for c in snapshot.categories
            ),
        )

    @staticmethod
    def _counts(
        db: sqlite3.Connection, owner_id: str, snapshot: TaxonomySnapshot
    ) -> dict[str, int]:
        return {
            row["category_id"]: row["n"]
            for row in db.execute(
                """SELECT g.category_id,COUNT(*) AS n FROM transaction_tags g
                JOIN transactions t ON t.owner_id=g.owner_id AND t.id=g.transaction_id
                WHERE g.owner_id=? AND g.taxonomy_id=? AND g.version_id=? AND t.deleted_at IS NULL
                GROUP BY g.category_id""",
                (owner_id, snapshot.taxonomy_id, snapshot.id),
            )
        }

    @staticmethod
    def _ensure_colors(
        db: sqlite3.Connection,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        requested: dict[str, str],
    ) -> dict[str, str]:
        """Persist requested colors and give every uncolored category a distinct one."""
        stored = {
            row["category_id"]: row["color"]
            for row in db.execute(
                "SELECT category_id,color FROM category_colors WHERE owner_id=? AND taxonomy_id=?",
                (owner_id, snapshot.taxonomy_id),
            )
        }
        current = {c.id for c in snapshot.categories}
        colors = {cid: color for cid, color in stored.items() if cid in current}
        colors.update({k: v for k, v in requested.items() if k in current})
        missing = [c for c in snapshot.categories if c.id not in colors]
        # Categories that exist today keep their chart color when it is still free;
        # a category added later simply takes the next unused color.
        if missing and not colors:
            for category, color in zip(
                missing, assign_distinct([c.definition.name for c in missing]), strict=True
            ):
                colors[category.id] = color
        else:
            for category in missing:
                colors[category.id] = next_free_color(colors.values())
        for category_id, color in colors.items():
            if stored.get(category_id) != color:
                db.execute(
                    """INSERT INTO category_colors (owner_id,taxonomy_id,category_id,color)
                    VALUES (?,?,?,?) ON CONFLICT(owner_id,taxonomy_id,category_id)
                    DO UPDATE SET color=excluded.color""",
                    (owner_id, snapshot.taxonomy_id, category_id, color),
                )
        return colors

    # -- edit ------------------------------------------------------------

    def edit(
        self,
        owner_id: str,
        taxonomy_id: str,
        expected_revision: int,
        edits: Sequence[CategoryEdit],
        classifier: ClassifierVersion,
    ) -> TaxonomyEditResult:
        requested: dict[str, str] = {}
        drafts = []
        for item in edits:
            if item.color is not None:
                try:
                    color = normalize_color(item.color)
                except InvalidColor as exc:
                    raise ValueError(str(exc)) from exc
            else:
                color = None
            drafts.append((item, color))
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT current_revision FROM taxonomies WHERE owner_id=? AND id=?",
                (owner_id, taxonomy_id),
            ).fetchone()
            if current is None:
                raise ValueError("Taxonomy not found in the current owner scope.")
            if current["current_revision"] != expected_revision:
                raise TaxonomyConflict("Taxonomy changed; refresh before saving.")
            version_id = db.execute(
                "SELECT id FROM taxonomy_versions WHERE owner_id=? AND taxonomy_id=? AND revision=?",
                (owner_id, taxonomy_id, expected_revision),
            ).fetchone()["id"]
            previous = self.store._snapshot(db, owner_id, version_id)
            self._check_review_category(previous, edits)
            self._ensure_colors(db, owner_id, previous, {})
            self._bind_all_legacy(db, owner_id, previous)
            snapshot = self.store._save_in(
                db,
                owner_id,
                [CategoryDraft(item.definition, item.id) for item in edits],
                taxonomy_id=taxonomy_id,
                expected_revision=expected_revision,
            )
            for item, color in drafts:
                if color is None:
                    continue
                key = item.definition.name.casefold()
                stored_id = next(
                    c.id for c in snapshot.categories if c.definition.name.casefold() == key
                )
                requested[stored_id] = color
            changed = snapshot.id != previous.id
            removed: tuple[RemovedCategory, ...] = ()
            cleared = 0
            added = tuple(
                c.id for c in snapshot.categories if c.id not in {p.id for p in previous.categories}
            )
            if changed:
                old_counts = self._counts(db, owner_id, previous)
                gone = [
                    c
                    for c in previous.categories
                    if c.id not in {n.id for n in snapshot.categories}
                ]
                removed = tuple(
                    RemovedCategory(c.id, c.definition.name, old_counts.get(c.id, 0)) for c in gone
                )
                cleared = self._clear_removed(
                    db, owner_id, previous, snapshot, [c.id for c in gone]
                )
                self._carry_suggestions(db, owner_id, previous, snapshot)
            colors = self._ensure_colors(db, owner_id, snapshot, requested)
            if changed:
                self._resolve_all(db, owner_id, snapshot, classifier)
            counts = self._counts(db, owner_id, snapshot)
        return TaxonomyEditResult(
            self._view(snapshot, colors, counts), changed, added, removed, cleared
        )

    @staticmethod
    def _check_review_category(previous: TaxonomySnapshot, edits: Sequence[CategoryEdit]) -> None:
        unknown = next(
            (c for c in previous.categories if c.definition.name == REVIEW_CATEGORY), None
        )
        if unknown is None:
            return
        if not any(e.id == unknown.id and e.definition.name == REVIEW_CATEGORY for e in edits):
            raise ValueError(
                f"The {REVIEW_CATEGORY} category is required and cannot be renamed or deleted."
            )

    def _bind_all_legacy(
        self, db: sqlite3.Connection, owner_id: str, snapshot: TaxonomySnapshot
    ) -> None:
        """Pin every legacy decision to its category identity before names can change."""
        if owner_id != LOCAL_OWNER_ID:
            return
        tables = {
            r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        exact: dict[str, TagDecision] = {}
        broad: dict[str, TagDecision] = {}
        if "review_rules" in tables:
            for row in db.execute("SELECT * FROM review_rules WHERE category IS NOT NULL"):
                exact[row["group_id"]] = TagDecision(
                    row["category"],
                    "exact_rule",
                    bool(row["reviewed"]),
                    row["group_id"],
                    str(row["revision"]),
                )
        if "confirmed_categories" in tables:
            for row in db.execute("SELECT * FROM confirmed_categories"):
                broad[row["description_key"]] = TagDecision(
                    row["category"],
                    "description_rule",
                    True,
                    row["description_key"],
                    row["updated_at"],
                )
        self.store._bind_legacy_categories(db, owner_id, snapshot, exact)
        self.store._bind_legacy_categories(db, owner_id, snapshot, broad)

    def _clear_removed(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        previous: TaxonomySnapshot,
        snapshot: TaxonomySnapshot,
        removed_ids: list[str],
    ) -> int:
        """Reset human decisions on deleted categories to no decision, keeping a record."""
        if not removed_ids:
            return 0
        marks = ",".join("?" for _ in removed_ids)
        tables = {
            r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        log: dict[str, list[dict[str, object]]] = {"rules": [], "descriptions": [], "overrides": []}
        base = (owner_id, previous.taxonomy_id, *removed_ids)
        if "review_rules" in tables:
            rows = db.execute(
                f"""SELECT rr.group_id,rr.category,rr.reviewed,rr.revision FROM review_rules rr
                JOIN legacy_decision_categories b ON b.owner_id=? AND b.taxonomy_id=?
                AND b.source='exact_rule' AND b.source_id=rr.group_id
                AND b.source_revision=CAST(rr.revision AS TEXT) AND b.source_category=rr.category
                WHERE rr.category IS NOT NULL AND b.category_id IN ({marks})""",
                base,
            ).fetchall()
            for row in rows:
                log["rules"].append(dict(row))
                db.execute(
                    "UPDATE review_rules SET category=NULL,reviewed=0,revision=revision+1 WHERE group_id=?",
                    (row["group_id"],),
                )
        if "confirmed_categories" in tables:
            rows = db.execute(
                f"""SELECT c.description_key,c.category,c.updated_at FROM confirmed_categories c
                JOIN legacy_decision_categories b ON b.owner_id=? AND b.taxonomy_id=?
                AND b.source='description_rule' AND b.source_id=c.description_key
                AND b.source_revision=c.updated_at AND b.source_category=c.category
                WHERE b.category_id IN ({marks})""",
                base,
            ).fetchall()
            for row in rows:
                log["descriptions"].append(dict(row))
                db.execute(
                    "DELETE FROM confirmed_categories WHERE description_key=?",
                    (row["description_key"],),
                )
        rows = db.execute(
            f"""SELECT transaction_id,category_id,reviewed,revision FROM transaction_overrides
            WHERE owner_id=? AND taxonomy_id=? AND category_id IN ({marks})""",
            base,
        ).fetchall()
        for row in rows:
            log["overrides"].append(dict(row))
        db.execute(
            f"DELETE FROM transaction_overrides WHERE owner_id=? AND taxonomy_id=? AND category_id IN ({marks})",
            base,
        )
        removed = [
            {"id": c.id, "name": c.definition.name}
            for c in previous.categories
            if c.id in set(removed_ids)
        ]
        db.execute(
            """INSERT INTO taxonomy_change_log
            (id,owner_id,taxonomy_id,from_revision,to_revision,removed_json) VALUES (?,?,?,?,?,?)""",
            (
                uuid4().hex,
                owner_id,
                previous.taxonomy_id,
                previous.revision,
                snapshot.revision,
                json.dumps({"categories": removed, **log}, ensure_ascii=False),
            ),
        )
        return sum(len(v) for v in log.values())

    @staticmethod
    def _carry_suggestions(
        db: sqlite3.Connection,
        owner_id: str,
        previous: TaxonomySnapshot,
        snapshot: TaxonomySnapshot,
    ) -> None:
        """Copy AI suggestions for categories whose meaning did not change; no provider call."""
        before = {c.id: c.definition for c in previous.categories}
        unchanged = [
            c.id
            for c in snapshot.categories
            if c.id in before
            and before[c.id].description == c.definition.description
            and before[c.id].examples == c.definition.examples
        ]
        for start in range(0, len(unchanged), 400):
            chunk = unchanged[start : start + 400]
            marks = ",".join("?" for _ in chunk)
            db.execute(
                f"""INSERT INTO ai_suggestions
                (id,owner_id,taxonomy_id,version_id,taxonomy_fingerprint,description_key,category_id,
                 model,prompt_version,normalization_version,carried_from)
                SELECT lower(hex(randomblob(16))),s.owner_id,s.taxonomy_id,?,?,s.description_key,
                 s.category_id,s.model,s.prompt_version,s.normalization_version,s.id
                FROM ai_suggestions s JOIN taxonomy_versions v ON v.owner_id=s.owner_id AND v.id=s.version_id
                WHERE s.owner_id=? AND s.taxonomy_id=? AND s.taxonomy_fingerprint=?
                AND s.category_id IN ({marks}) ORDER BY v.revision DESC
                ON CONFLICT(owner_id,taxonomy_id,taxonomy_fingerprint,description_key,model,prompt_version,normalization_version,version_id) DO NOTHING""",
                (
                    snapshot.id,
                    snapshot.fingerprint,
                    owner_id,
                    previous.taxonomy_id,
                    previous.fingerprint,
                    *chunk,
                ),
            )

    def _resolve_all(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
    ) -> None:
        ids = [
            r[0]
            for r in db.execute(
                "SELECT id FROM transactions WHERE owner_id=? AND deleted_at IS NULL ORDER BY id",
                (owner_id,),
            )
        ]
        for start in range(0, len(ids), 1000):
            self.store.resolve_in_transaction(
                db, owner_id, snapshot.id, ids[start : start + 1000], classifier
            )

    def refresh_tags(self, owner_id: str, taxonomy_id: str, classifier: ClassifierVersion) -> None:
        """Re-resolve every stored tag for the current revision, without AI."""
        snapshot = self.store.current_taxonomy(owner_id, taxonomy_id)
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._resolve_all(db, owner_id, snapshot, classifier)

    # -- retag -----------------------------------------------------------

    def retag_candidates(
        self, owner_id: str, taxonomy_id: str, scope: RetagScope, limit: int = 1000
    ) -> tuple[RetagPreview, tuple[str, ...]]:
        """Transactions without a human decision whose AI answer is not fresh.

        ``unknown`` selects only transactions with no usable category; ``all``
        also selects AI tags copied forward from before the edit. A fresh answer
        under this revision is never selected again, so repeated calls make
        progress and never re-ask a finished description.
        """
        snapshot = self.store.current_taxonomy(owner_id, taxonomy_id)
        carried = " OR (g.source='ai' AND s.carried_from IS NOT NULL)" if scope == "all" else ""
        with closing(self.store.ledger.connect()) as db:
            rows = db.execute(
                f"""SELECT t.id,t.description_key FROM transaction_tags g
                JOIN transactions t ON t.owner_id=g.owner_id AND t.id=g.transaction_id
                LEFT JOIN ai_suggestions s ON s.owner_id=g.owner_id AND s.id=g.source_id
                WHERE g.owner_id=? AND g.taxonomy_id=? AND g.version_id=?
                AND t.deleted_at IS NULL AND (g.source='unknown'{carried}) ORDER BY t.description_key,t.id""",
                (owner_id, taxonomy_id, snapshot.id),
            ).fetchall()
        descriptions = {r["description_key"] for r in rows}
        selected: list[str] = []
        taken: set[str] = set()
        for row in rows:
            if len(selected) >= limit and row["description_key"] not in taken:
                break
            selected.append(row["id"])
            taken.add(row["description_key"])
        calls = -(-len(descriptions) // 75)
        return RetagPreview(scope, len(rows), len(descriptions), calls), tuple(selected)
