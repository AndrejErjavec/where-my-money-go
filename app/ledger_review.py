from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import uuid4

from app.cache import CategoryCache, description_key
from app.ledger import LOCAL_OWNER_ID
from app.ledger_models import (
    AccountView,
    LedgerNotFound,
    ReviewSort,
    TransactionPage,
    TransactionSort,
    TransactionSource,
    TransferConflict,
)
from app.ledger_queries import LedgerQueries
from app.review import ReviewStore, group_id
from app.tag_store import TagStore
from app.taxonomy import ClassifierVersion, TaxonomyConflict, TaxonomySnapshot
from app.transfer_store import TransferStore


@dataclass(frozen=True)
class ReviewGroup:
    id: str
    namen: str
    direction: str
    counterparty: str | None
    category: str | None
    reviewed: bool
    count: int
    needs_review: bool
    transfer: bool | None
    revision: str
    accepted_from_ai: bool = False
    untagged_count: int = 0


@dataclass(frozen=True)
class ReviewPage:
    entries: tuple[ReviewGroup, ...]
    total: int
    limit: int
    offset: int
    categories: tuple[str, ...]
    taxonomy_version: str
    accounts: tuple[AccountView, ...]


@dataclass(frozen=True)
class AcceptCategory:
    category: str
    groups: int
    transactions: int


@dataclass(frozen=True)
class AcceptPreview:
    """Unconfirmed AI tags of one import that can be confirmed in one step."""

    groups: int
    transactions: int
    categories: tuple[AcceptCategory, ...]
    left_for_review: int
    digest: str
    taxonomy_version: str


@dataclass(frozen=True)
class ReviewEdit:
    id: str
    revision: str
    category: str | None = None
    transfer: bool | None = None
    transfers: tuple[tuple[str, bool], ...] = ()


@dataclass(frozen=True)
class ReviewCategoryContext:
    group: ReviewGroup
    categories: tuple[str, ...]
    taxonomy_version: str


@dataclass(frozen=True)
class ReviewSaved:
    batch_id: str
    saved: int


class ScopeDigest:
    """Order-independent digest of transaction identities and decision revisions."""

    def __init__(self) -> None:
        self.total = 0

    def step(self, value: str) -> None:
        self.total = (self.total + int.from_bytes(hashlib.sha256(value.encode()).digest())) % 2**256

    def inverse(self, value: str) -> None:
        self.total = (self.total - int.from_bytes(hashlib.sha256(value.encode()).digest())) % 2**256

    def value(self) -> str:
        return f"{self.total:064x}"

    def finalize(self) -> str:
        return self.value()


class LedgerReview:
    """Ledger groups, reusable category memory, and atomic review saves/Undo."""

    def __init__(self, store: TagStore, classifier: ClassifierVersion):
        self.store = store
        self.classifier = classifier
        self.queries = LedgerQueries(store.ledger)
        # Adopt the existing exact-rule store without importing CSV observations.
        self.rules = ReviewStore(CategoryCache(store.ledger.path))

    def _query(
        self, db: sqlite3.Connection, snapshot: TaxonomySnapshot
    ) -> tuple[str, tuple[str | int, ...]]:
        db.create_function(
            "context_id", 3, lambda n, d, c: group_id(n, d, c or ""), deterministic=True
        )
        db.create_function("casefold", 1, lambda v: (v or "").casefold(), deterministic=True)
        db.create_window_function("scope_digest", 1, ScopeDigest)
        query, params = self.queries._projected_query(
            db, snapshot, self.classifier, "t.owner_id=?", [LOCAL_OWNER_ID]
        )
        return (
            f"""SELECT p.*,context_id(namen,direction,counterparty) AS context,
            COALESCE(r.revision,0) AS rule_revision,
            EXISTS (SELECT 1 FROM ledger_review_changes c
                JOIN ledger_review_batches b ON b.owner_id=c.owner_id AND b.id=c.batch_id
                WHERE c.kind='rule' AND c.group_id=r.group_id
                AND c.after_rule_revision=r.revision
                AND b.origin='ai_accept' AND b.undone=0) AS ai_accepted
            FROM ({query}) p LEFT JOIN review_rules r
            ON r.group_id=context_id(p.namen,p.direction,p.counterparty)""",
            params,
        )

    def _group_query(
        self, db: sqlite3.Connection, snapshot: TaxonomySnapshot
    ) -> tuple[str, tuple[str | int, ...]]:
        query, params = self._query(db, snapshot)
        return (
            f"""SELECT context AS id,MIN(namen) AS namen,direction,MIN(counterparty) AS counterparty,
            COUNT(*) AS count,
            MAX(transaction_date) AS latest_date,MIN(transaction_date) AS earliest_date,
            MAX(amount_minor) AS highest_amount,MIN(amount_minor) AS lowest_amount,
            CASE WHEN COUNT(DISTINCT CASE WHEN valid THEN category_name ELSE 'Unknown' END)=1
                THEN MIN(CASE WHEN valid THEN category_name ELSE 'Unknown' END) END AS category,
            MIN(CASE WHEN valid THEN reviewed ELSE 0 END) AS reviewed,
            MAX(CASE WHEN NOT COALESCE(valid,0) OR (category_name='Unknown' AND NOT reviewed)
                THEN 1 ELSE 0 END) AS needs_review,
            CASE WHEN MIN(is_internal_transfer)=MAX(is_internal_transfer) THEN MIN(is_internal_transfer) END AS transfer,
            MAX(ai_accepted) AS ai_accepted,
            SUM(CASE WHEN NOT COALESCE(valid,0) THEN 1 ELSE 0 END) AS untagged_count,
            scope_digest(json_array(id,transfer_revision,revision,valid,rule_revision,source_revision)) AS revision
            FROM ({query}) GROUP BY context,direction""",
            params,
        )

    @staticmethod
    def _group(row: sqlite3.Row, version: str) -> ReviewGroup:
        revision = hashlib.sha256((version + row["revision"]).encode()).hexdigest()
        return ReviewGroup(
            row["id"],
            row["namen"],
            row["direction"],
            row["counterparty"],
            row["category"],
            bool(row["reviewed"]),
            row["count"],
            bool(row["needs_review"]),
            None if row["transfer"] is None else bool(row["transfer"]),
            revision,
            bool(row["ai_accepted"]),
            row["untagged_count"],
        )

    def page(
        self,
        snapshot: TaxonomySnapshot,
        *,
        search: str = "",
        direction: str = "",
        category: str = "",
        needs_review: bool = False,
        unreviewed: bool = False,
        accepted_from_ai: bool = False,
        import_id: str = "",
        account_id: str = "",
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 50,
        offset: int = 0,
        sort: ReviewSort = "group_size",
        source: TransactionSource | None = None,
    ) -> ReviewPage:
        if date_from and date_to and date_from > date_to:
            raise ValueError("From date must not be later than to date.")
        order = {
            "group_size": "needs_review DESC,count DESC,namen,id",
            "date_desc": "latest_date DESC NULLS LAST,id",
            "date_asc": "earliest_date ASC NULLS LAST,id",
            "amount_desc": "highest_amount DESC,id",
            "amount_asc": "lowest_amount ASC,id",
        }.get(sort)
        if order is None:
            raise ValueError("Invalid review group sort.")
        with closing(self.store.ledger.connect()) as db:
            db.execute("BEGIN")
            accounts = tuple(
                AccountView(r["id"], r["name"], r["currency"], r["account_number"])
                for r in db.execute(
                    "SELECT * FROM accounts WHERE owner_id=? ORDER BY id", (LOCAL_OWNER_ID,)
                )
            )
            if account_id and account_id not in {a.id for a in accounts}:
                raise LedgerNotFound("Account not found.")
            query, params = self._group_query(db, snapshot)
            where = ["1"]
            values: list[str | int] = list(params)
            if account_id or date_from or date_to or source:
                conditions = ["owner_id=?", "deleted_at IS NULL"]
                values.append(LOCAL_OWNER_ID)
                if account_id:
                    conditions.append("account_id=?")
                    values.append(account_id)
                if source:
                    conditions.append("source=?")
                    values.append(source)
                if date_from:
                    conditions.append("transaction_date>=?")
                    values.append(date_from.isoformat())
                if date_to:
                    conditions.append("transaction_date<=?")
                    values.append(date_to.isoformat())
                where.append(
                    "id IN (SELECT DISTINCT context_id(namen,direction,counterparty) "
                    "FROM transactions WHERE " + " AND ".join(conditions) + ")"
                )
            if import_id:
                self.queries.import_record(LOCAL_OWNER_ID, import_id)
                where.append(
                    "id IN (SELECT DISTINCT context_id(t.namen,t.direction,t.counterparty) "
                    "FROM transactions t WHERE t.owner_id=? AND EXISTS (SELECT 1 FROM import_rows ir "
                    "WHERE ir.owner_id=t.owner_id AND ir.account_id=t.account_id "
                    "AND ir.transaction_id=t.id AND ir.import_id=?))"
                )
                values.extend((LOCAL_OWNER_ID, import_id))
            if search.strip():
                member_query, member_params = self._query(db, snapshot)
                member_query, member_params = self.queries.search_transactions(
                    db, member_query, member_params, search
                )
                where.append(f"id IN (SELECT context FROM ({member_query}))")
                values.extend(member_params)
            if direction:
                where.append("direction=?")
                values.append(direction)
            if category:
                where.append("category=?")
                values.append(category)
            if needs_review:
                where.append("needs_review=1")
            if unreviewed:
                where.append("reviewed=0")
            if accepted_from_ai:
                where.append("ai_accepted=1")
            filtered = f"SELECT * FROM ({query}) WHERE {' AND '.join(where)}"
            total = db.execute(f"SELECT COUNT(*) FROM ({filtered})", values).fetchone()[0]
            rows = db.execute(
                f"{filtered} ORDER BY {order} LIMIT ? OFFSET ?",
                (*values, limit, offset),
            ).fetchall()
            return ReviewPage(
                tuple(self._group(row, snapshot.id) for row in rows),
                total,
                limit,
                offset,
                tuple(c.definition.name for c in snapshot.categories),
                snapshot.id,
                accounts,
            )

    def untagged_transactions(
        self, snapshot: TaxonomySnapshot, group_ids: Sequence[str], *, limit: int = 1000
    ) -> tuple[tuple[str, ...], int]:
        """Bound selection to existing owner-scoped groups, without import references."""
        if not group_ids or len(group_ids) > 100 or len(set(group_ids)) != len(group_ids):
            raise ValueError("Choose 1–100 distinct review groups.")
        with closing(self.store.ledger.connect()) as db:
            db.execute("BEGIN")
            query, params = self._query(db, snapshot)
            placeholders = ",".join("?" for _ in group_ids)
            found = {
                r[0]
                for r in db.execute(
                    f"SELECT DISTINCT context FROM ({query}) WHERE context IN ({placeholders})",
                    (*params, *group_ids),
                )
            }
            if found != set(group_ids):
                raise LedgerNotFound("Review group not found.")
            pending = f"SELECT id FROM ({query}) WHERE context IN ({placeholders}) AND NOT COALESCE(valid,0)"
            values = (*params, *group_ids)
            total = db.execute(f"SELECT COUNT(*) FROM ({pending})", values).fetchone()[0]
            ids = tuple(
                r[0] for r in db.execute(f"{pending} ORDER BY id LIMIT ?", (*values, limit))
            )
            return ids, total

    def _acceptable(
        self, snapshot: TaxonomySnapshot, import_id: str
    ) -> tuple[list[ReviewGroup], int]:
        """Groups safe to confirm as-is, and how many others are left for a person.

        Unknown, mixed and invalid groups are never confirmed on the user's behalf.
        """
        page = self.page(
            snapshot, import_id=import_id, unreviewed=True, limit=1_000_000_000, offset=0
        )
        groups = [
            g for g in page.entries if g.category not in (None, "Unknown") and not g.needs_review
        ]
        return groups, page.total - len(groups)

    @staticmethod
    def _digest(groups: Sequence[ReviewGroup]) -> str:
        return hashlib.sha256(
            "\n".join(sorted(f"{g.id}:{g.revision}:{g.category}" for g in groups)).encode()
        ).hexdigest()

    def accept_preview(self, snapshot: TaxonomySnapshot, import_id: str) -> AcceptPreview:
        groups, left = self._acceptable(snapshot, import_id)
        totals: dict[str, list[int]] = {}
        for g in groups:
            entry = totals.setdefault(str(g.category), [0, 0])
            entry[0] += 1
            entry[1] += g.count
        return AcceptPreview(
            len(groups),
            sum(g.count for g in groups),
            tuple(
                AcceptCategory(name, *counts)
                for name, counts in sorted(totals.items(), key=lambda i: (-i[1][1], i[0]))
            ),
            left,
            self._digest(groups),
            snapshot.id,
        )

    def accept(self, snapshot: TaxonomySnapshot, import_id: str, digest: str) -> ReviewSaved:
        """Confirm the previewed tags atomically; reject if anything changed since."""
        groups, _ = self._acceptable(snapshot, import_id)
        if not groups or self._digest(groups) != digest:
            raise TransferConflict(
                "These tags changed since they were previewed; refresh before accepting. Nothing was saved."
            )
        return self.save(
            snapshot,
            [ReviewEdit(g.id, g.revision, category=g.category) for g in groups],
            origin="ai_accept",
        )

    def category_context(
        self, snapshot: TaxonomySnapshot, transaction_id: str
    ) -> ReviewCategoryContext:
        """Preview the full exact group from a trusted saved transaction identity."""
        with closing(self.store.ledger.connect()) as db:
            db.execute("BEGIN")
            transaction = db.execute(
                "SELECT namen,direction,counterparty FROM transactions WHERE owner_id=? AND id=? "
                "AND deleted_at IS NULL",
                (LOCAL_OWNER_ID, transaction_id),
            ).fetchone()
            if transaction is None:
                raise LedgerNotFound("Transaction not found.")
            identity = group_id(
                transaction["namen"], transaction["direction"], transaction["counterparty"] or ""
            )
            query, params = self._group_query(db, snapshot)
            row = db.execute(f"SELECT * FROM ({query}) WHERE id=?", (*params, identity)).fetchone()
            if row is None:
                raise LedgerNotFound("Review group not found.")
            return ReviewCategoryContext(
                self._group(row, snapshot.id),
                tuple(c.definition.name for c in snapshot.categories),
                snapshot.id,
            )

    def members(
        self,
        snapshot: TaxonomySnapshot,
        identity: str,
        limit: int,
        offset: int,
        *,
        search: str = "",
        sort: TransactionSort = "date_desc",
        source: TransactionSource | None = None,
    ) -> TransactionPage:
        with closing(self.store.ledger.connect()) as db:
            db.execute("BEGIN")
            query, params = self._query(db, snapshot)
            query = f"SELECT * FROM ({query}) WHERE context=?"
            params = (*params, identity)
            if source:
                query = f"SELECT * FROM ({query}) WHERE source=?"
                params = (*params, source)
            query, params = self.queries.search_transactions(db, query, params, search)
            return self.queries._page(db, query, params, limit, offset, sort)

    def _refresh(
        self, db: sqlite3.Connection, snapshot: TaxonomySnapshot, ids: Sequence[str]
    ) -> None:
        for start in range(0, len(ids), 1000):
            self.store.resolve_in_transaction(
                db, LOCAL_OWNER_ID, snapshot.id, ids[start : start + 1000], self.classifier
            )

    def save(
        self,
        snapshot: TaxonomySnapshot,
        edits: Sequence[ReviewEdit],
        origin: Literal["person", "ai_accept"] = "person",
    ) -> ReviewSaved:
        if not edits or len({e.id for e in edits}) != len(edits):
            raise ValueError("Select each group once in a nonempty batch.")
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.save_in(db, snapshot, edits, origin)

    def save_in(
        self,
        db: sqlite3.Connection,
        snapshot: TaxonomySnapshot,
        edits: Sequence[ReviewEdit],
        origin: Literal["person", "ai_accept"] = "person",
    ) -> ReviewSaved:
        """Apply validated edits inside a caller-owned write transaction."""
        batch = uuid4().hex
        if (
            self.store._snapshot(db, LOCAL_OWNER_ID, snapshot.id).revision
            != db.execute(
                "SELECT current_revision FROM taxonomies WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, snapshot.taxonomy_id),
            ).fetchone()[0]
        ):
            raise TaxonomyConflict("Taxonomy changed; refresh before saving.")
        query, params = self._group_query(db, snapshot)
        groups = {row["id"]: self._group(row, snapshot.id) for row in db.execute(query, params)}
        for edit in edits:
            if edit.id not in groups or groups[edit.id].revision != edit.revision:
                raise TransferConflict(
                    "A group or its transactions changed; refresh before saving. Your edits were not saved."
                )
            if edit.category is not None and edit.category not in {
                c.definition.name for c in snapshot.categories
            }:
                raise ValueError("Choose a category from the current taxonomy.")
            if edit.category is None and edit.transfer is None and not edit.transfers:
                raise ValueError("A review edit must change a category or transfer decision.")
        db.execute(
            "INSERT INTO ledger_review_batches(id,owner_id,taxonomy_id,version_id,origin) VALUES (?,?,?,?,?)",
            (batch, LOCAL_OWNER_ID, snapshot.taxonomy_id, snapshot.id, origin),
        )
        for edit in edits:
            group = groups[edit.id]
            rows = db.execute(
                """SELECT * FROM transactions WHERE owner_id=?
                AND description_key=? AND direction=? AND counterparty_key=?
                AND deleted_at IS NULL ORDER BY id""",
                (
                    LOCAL_OWNER_ID,
                    description_key(group.namen),
                    group.direction,
                    description_key(group.counterparty or ""),
                ),
            ).fetchall()
            specific = dict(edit.transfers)
            if len(specific) != len(edit.transfers) or not set(specific) <= {r["id"] for r in rows}:
                raise ValueError(
                    "Individual transfer choices must identify distinct transactions in this group."
                )
            if edit.category is not None:
                self.rules._ensure_group(db, group.namen, group.direction, group.counterparty or "")
                before = db.execute(
                    "SELECT * FROM review_rules WHERE group_id=?", (edit.id,)
                ).fetchone()
                before_category_id = None
                if before is not None and before["category"] is not None:
                    binding = db.execute(
                        """SELECT category_id FROM legacy_decision_categories
                        WHERE owner_id=? AND taxonomy_id=? AND source='exact_rule'
                        AND source_id=? AND source_revision=? AND source_category=?""",
                        (
                            LOCAL_OWNER_ID,
                            snapshot.taxonomy_id,
                            edit.id,
                            str(before["revision"]),
                            before["category"],
                        ),
                    ).fetchone()
                    before_category_id = (
                        binding[0]
                        if binding
                        else next(
                            (
                                c.id
                                for c in snapshot.categories
                                if c.definition.name == before["category"]
                            ),
                            None,
                        )
                    )
                revision = (before["revision"] if before else 0) + 1
                db.execute(
                    """INSERT INTO review_rules(group_id,category,reviewed,revision) VALUES (?,?,1,?)
                    ON CONFLICT(group_id) DO UPDATE SET category=excluded.category,reviewed=1,revision=excluded.revision""",
                    (edit.id, edit.category, revision),
                )
                db.execute(
                    """INSERT INTO ledger_review_changes
                    (id,batch_id,owner_id,taxonomy_id,kind,group_id,before_category,before_category_id,before_reviewed,after_rule_revision)
                    VALUES (?,?,?,?,'rule',?,?,?,?,?)""",
                    (
                        uuid4().hex,
                        batch,
                        LOCAL_OWNER_ID,
                        snapshot.taxonomy_id,
                        edit.id,
                        before["category"] if before else None,
                        before_category_id,
                        before["reviewed"] if before else 0,
                        revision,
                    ),
                )
                self._refresh(db, snapshot, [r["id"] for r in rows])
            for row in rows:
                value = specific.get(row["id"], edit.transfer)
                transfer_change = None
                if value is not None and bool(row["is_internal_transfer"]) != value:
                    transfer_change = (
                        TransferStore(self.store.ledger)
                        ._write(db, LOCAL_OWNER_ID, row, value)
                        .batch_id
                    )
                if edit.category is not None or transfer_change:
                    tag = db.execute(
                        "SELECT revision FROM transaction_tags WHERE owner_id=? AND taxonomy_id=? AND transaction_id=?",
                        (LOCAL_OWNER_ID, snapshot.taxonomy_id, row["id"]),
                    ).fetchone()
                    db.execute(
                        """INSERT INTO ledger_review_changes
                        (id,batch_id,owner_id,taxonomy_id,kind,group_id,account_id,transaction_id,after_tag_revision,transfer_change_id)
                        VALUES (?,?,?,?,'transaction',?,?,?,?,?)""",
                        (
                            uuid4().hex,
                            batch,
                            LOCAL_OWNER_ID,
                            snapshot.taxonomy_id,
                            edit.id,
                            row["account_id"],
                            row["id"],
                            tag["revision"] if tag and edit.category is not None else None,
                            transfer_change,
                        ),
                    )
        return ReviewSaved(batch, len(edits))

    def undo(self, snapshot: TaxonomySnapshot, batch: str) -> ReviewSaved:
        with closing(self.store.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute(
                "SELECT * FROM ledger_review_batches WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, batch),
            ).fetchone()
            if record is None:
                raise LedgerNotFound("Review batch not found.")
            current_revision = db.execute(
                "SELECT current_revision FROM taxonomies WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, snapshot.taxonomy_id),
            ).fetchone()
            if (
                record["undone"]
                or record["version_id"] != snapshot.id
                or current_revision is None
                or current_revision[0] != snapshot.revision
            ):
                raise TransferConflict("Review batch was undone or its taxonomy changed.")
            changes = db.execute(
                "SELECT * FROM ledger_review_changes WHERE owner_id=? AND batch_id=?",
                (LOCAL_OWNER_ID, batch),
            ).fetchall()
            refresh: list[str] = []
            for change in changes:
                if change["kind"] == "rule":
                    current = db.execute(
                        "SELECT revision FROM review_rules WHERE group_id=?", (change["group_id"],)
                    ).fetchone()
                    if current is None or current[0] != change["after_rule_revision"]:
                        raise TransferConflict("A newer category decision prevents Undo.")
                else:
                    if change["after_tag_revision"] is not None:
                        current = db.execute(
                            "SELECT revision FROM transaction_tags WHERE owner_id=? AND taxonomy_id=? AND transaction_id=?",
                            (LOCAL_OWNER_ID, snapshot.taxonomy_id, change["transaction_id"]),
                        ).fetchone()
                        if current is None or current[0] != change["after_tag_revision"]:
                            raise TransferConflict("A newer tag decision prevents Undo.")
                    if change["transfer_change_id"]:
                        transfer = db.execute(
                            "SELECT * FROM transfer_changes WHERE batch_id=? AND owner_id=?",
                            (change["transfer_change_id"], LOCAL_OWNER_ID),
                        ).fetchone()
                        row = db.execute(
                            "SELECT * FROM transactions WHERE owner_id=? AND id=?",
                            (LOCAL_OWNER_ID, change["transaction_id"]),
                        ).fetchone()
                        if (
                            transfer is None
                            or row is None
                            or row["transfer_revision"] != transfer["revision"]
                        ):
                            raise TransferConflict("A newer transfer decision prevents Undo.")
            for change in changes:
                if change["kind"] == "rule":
                    db.execute(
                        "UPDATE review_rules SET category=?,reviewed=?,revision=revision+1 WHERE group_id=?",
                        (change["before_category"], change["before_reviewed"], change["group_id"]),
                    )
                    if change["before_category_id"] is not None:
                        # A legacy rule may retain its old label after a category
                        # rename. Carry its stable identity into the new revision.
                        db.execute(
                            """INSERT INTO legacy_decision_categories
                            (owner_id,taxonomy_id,source,source_id,source_revision,source_category,category_id)
                            VALUES (?,?,'exact_rule',?,?,?,?)""",
                            (
                                LOCAL_OWNER_ID,
                                snapshot.taxonomy_id,
                                change["group_id"],
                                str(change["after_rule_revision"] + 1),
                                change["before_category"],
                                change["before_category_id"],
                            ),
                        )
                    group = db.execute(
                        "SELECT * FROM review_groups WHERE id=?", (change["group_id"],)
                    ).fetchone()
                    refresh.extend(
                        r[0]
                        for r in db.execute(
                            "SELECT id FROM transactions WHERE owner_id=? AND description_key=? AND direction=? "
                            "AND counterparty_key=? AND deleted_at IS NULL",
                            (
                                LOCAL_OWNER_ID,
                                group["description_key"],
                                group["direction"],
                                group["recipient_key"],
                            ),
                        )
                    )
                elif change["transfer_change_id"]:
                    transfer = db.execute(
                        "SELECT * FROM transfer_changes WHERE batch_id=?",
                        (change["transfer_change_id"],),
                    ).fetchone()
                    row = db.execute(
                        "SELECT * FROM transactions WHERE owner_id=? AND id=?",
                        (LOCAL_OWNER_ID, change["transaction_id"]),
                    ).fetchone()
                    TransferStore(self.store.ledger)._write(
                        db,
                        LOCAL_OWNER_ID,
                        row,
                        bool(transfer["previous_value"]),
                        transfer["batch_id"],
                    )
            self._refresh(db, snapshot, list(dict.fromkeys(refresh)))
            db.execute(
                "UPDATE ledger_review_batches SET undone=1 WHERE owner_id=? AND id=?",
                (LOCAL_OWNER_ID, batch),
            )
        return ReviewSaved(batch, len({c["group_id"] for c in changes}))
