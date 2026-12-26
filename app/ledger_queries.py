from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import date
from typing import Literal

from app.cache import description_key
from app.import_rules import PLACEHOLDER_COUNTERPARTY_KEYS
from app.insights import Cell, InsightPeriod, build_overview, rounded_share
from app.ledger import LedgerStore
from app.ledger_models import (
    AccountView,
    CategoryTotal,
    DashboardView,
    ImportStatus,
    InsightMerchant,
    InsightsView,
    LedgerNotFound,
    TransactionPage,
    TransactionSort,
    TransactionSource,
    TransactionTagView,
    TransactionView,
    decimal_amount,
)
from app.taxonomy import ClassifierVersion, TaxonomySnapshot

# Signed amount after returns. Returns never exceed the magnitude, so this cannot cross zero.
NET_MINOR = "(CASE WHEN amount_minor<0 THEN amount_minor+returned_minor ELSE amount_minor-returned_minor END)"
FULLY_RETURNED = f"(returned_minor>0 AND {NET_MINOR}=0)"


class MagnitudeSum:
    """Exact SQLite aggregate, including totals beyond SQLite's integer range."""

    def __init__(self) -> None:
        self.total = 0

    def step(self, value: int) -> None:
        self.total += abs(value)

    def inverse(self, value: int) -> None:
        self.total -= abs(value)

    def value(self) -> str:
        return str(self.total)

    def finalize(self) -> str:
        return self.value()


class LedgerQueries:
    """Owner-scoped read queries. No provider work or financial writes."""

    def __init__(self, ledger: LedgerStore):
        self.ledger = ledger

    def accounts(self, owner_id: str) -> tuple[AccountView, ...]:
        with closing(self.ledger.connect()) as db:
            return tuple(
                AccountView(row["id"], row["name"], row["currency"], row["account_number"])
                for row in db.execute(
                    "SELECT * FROM accounts WHERE owner_id=? ORDER BY created_at,id", (owner_id,)
                )
            )

    def import_record(self, owner_id: str, import_id: str) -> sqlite3.Row:
        with closing(self.ledger.connect()) as db:
            row = db.execute(
                "SELECT * FROM imports WHERE owner_id=? AND id=?", (owner_id, import_id)
            ).fetchone()
            if row is None:
                raise LedgerNotFound("Import not found.")
            return row

    def _tag_query(self, db: sqlite3.Connection) -> tuple[str, str]:
        # Stored projections are valid only while their source decisions/cache
        # and requested taxonomy/classifier remain compatible. GET never refreshes them.
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        exact_join = (
            """LEFT JOIN review_groups rg ON t.owner_id='local'
                AND rg.description_key=t.description_key AND rg.direction=t.direction
                AND rg.recipient_key=t.counterparty_key
                LEFT JOIN review_rules rr ON rr.group_id=rg.id"""
            if {"review_groups", "review_rules"} <= tables
            else ""
        )
        broad_join = (
            "LEFT JOIN confirmed_categories bc ON t.owner_id='local' AND bc.description_key=t.description_key"
            if "confirmed_categories" in tables
            else ""
        )

        def binding_valid(source_category: str) -> str:
            return f"""EXISTS (SELECT 1 FROM legacy_decision_categories b
                WHERE b.owner_id=g.owner_id AND b.taxonomy_id=g.taxonomy_id
                AND b.source=g.source AND b.source_id=g.source_id
                AND b.source_revision=g.source_revision AND b.source_category={source_category}
                AND b.category_id=g.category_id)"""

        exact_valid = (
            "rr.category IS NOT NULL AND rr.group_id=g.source_id AND CAST(rr.revision AS TEXT)=g.source_revision AND rr.reviewed=g.reviewed AND "
            + binding_valid("rr.category")
            if exact_join
            else "0"
        )
        broad_valid = (
            "bc.category IS NOT NULL AND bc.description_key=g.source_id AND bc.updated_at=g.source_revision AND "
            + binding_valid("bc.category")
            if broad_join
            else "0"
        )
        no_exact = "rr.category IS NULL" if exact_join else "1"
        no_broad = "bc.category IS NULL" if broad_join else "1"
        joins = f"""JOIN accounts a ON a.owner_id=t.owner_id AND a.id=t.account_id
            LEFT JOIN transaction_tags g ON g.owner_id=t.owner_id AND g.transaction_id=t.id AND g.taxonomy_id=?
            LEFT JOIN taxonomy_version_categories c ON c.owner_id=g.owner_id AND c.taxonomy_id=g.taxonomy_id AND c.version_id=g.version_id AND c.category_id=g.category_id
            LEFT JOIN transaction_overrides o ON o.owner_id=g.owner_id AND o.taxonomy_id=g.taxonomy_id AND o.transaction_id=g.transaction_id
            {exact_join} {broad_join}"""
        valid = f"""(g.version_id=? AND g.source!='unknown' AND (
            (g.source='override' AND CAST(o.revision AS TEXT)=g.source_revision AND o.category_id=g.category_id AND o.reviewed=g.reviewed) OR
            (g.source='exact_rule' AND o.transaction_id IS NULL AND ({exact_valid})) OR
            (g.source='description_rule' AND o.transaction_id IS NULL AND ({no_exact}) AND ({broad_valid})) OR
            (g.source='ai' AND o.transaction_id IS NULL AND ({no_exact}) AND ({no_broad}) AND g.model=? AND g.prompt_version=? AND g.normalization_version=?
             AND EXISTS (SELECT 1 FROM ai_suggestions s WHERE s.owner_id=g.owner_id AND s.taxonomy_id=g.taxonomy_id
                         AND s.id=g.source_id AND s.category_id=g.category_id AND s.taxonomy_fingerprint=?))))"""
        return joins, valid

    def _tag_parameters(
        self, snapshot: TaxonomySnapshot, classifier: ClassifierVersion
    ) -> tuple[str | int, ...]:
        return (
            snapshot.id,
            classifier.model,
            classifier.prompt_version,
            classifier.normalization_version,
            snapshot.fingerprint,
        )

    def import_status(
        self,
        owner_id: str,
        import_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
    ) -> ImportStatus:
        record = self.import_record(owner_id, import_id)
        with closing(self.ledger.connect()) as db:
            joins, valid = self._tag_query(db)
            row = db.execute(
                f"""SELECT COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN valid THEN 1 ELSE 0 END),0) AS covered,
                COALESCE(SUM(CASE WHEN valid AND category_name!='Unknown' THEN 0 ELSE 1 END),0) AS unknown_count,
                COALESCE(SUM(CASE WHEN valid AND reviewed=1 THEN 1 ELSE 0 END),0) AS reviewed_count
                FROM (SELECT {valid} AS valid,c.name AS category_name,g.reviewed FROM transactions t
                {joins} WHERE t.owner_id=? AND EXISTS (SELECT 1 FROM import_rows ir WHERE ir.owner_id=t.owner_id AND ir.account_id=t.account_id AND ir.transaction_id=t.id AND ir.import_id=?))""",
                (
                    *self._tag_parameters(snapshot, classifier),
                    snapshot.taxonomy_id,
                    owner_id,
                    import_id,
                ),
            ).fetchone()
        return ImportStatus(
            record["id"],
            record["account_id"],
            record["status"],
            record["row_count"],
            record["created_at"],
            snapshot.taxonomy_id,
            snapshot.id,
            snapshot.revision,
            row["covered"],
            row["total"] - row["covered"],
            row["unknown_count"],
            row["reviewed_count"],
        )

    def pending_import_transactions(
        self,
        owner_id: str,
        import_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
    ) -> tuple[str, ...]:
        self.import_record(owner_id, import_id)
        with closing(self.ledger.connect()) as db:
            joins, valid = self._tag_query(db)
            return tuple(
                row[0]
                for row in db.execute(
                    f"""SELECT id FROM (
                SELECT t.id,{valid} AS valid FROM transactions t {joins}
                WHERE t.owner_id=? AND EXISTS (SELECT 1 FROM import_rows ir WHERE ir.owner_id=t.owner_id AND ir.account_id=t.account_id AND ir.transaction_id=t.id AND ir.import_id=?))
                WHERE NOT COALESCE(valid,0) ORDER BY id LIMIT 1000""",
                    (
                        *self._tag_parameters(snapshot, classifier),
                        snapshot.taxonomy_id,
                        owner_id,
                        import_id,
                    ),
                )
            )

    def import_transaction_ids(self, owner_id: str, import_id: str, offset: int) -> tuple[str, ...]:
        self.import_record(owner_id, import_id)
        with closing(self.ledger.connect()) as db:
            return tuple(
                row[0]
                for row in db.execute(
                    """SELECT transaction_id FROM import_rows WHERE owner_id=? AND import_id=?
                AND transaction_id IS NOT NULL ORDER BY row_number LIMIT 1000 OFFSET ?""",
                    (owner_id, import_id, offset),
                )
            )

    def transactions(
        self,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
        *,
        limit: int = 50,
        offset: int = 0,
        account_id: str | None = None,
        import_id: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        direction: str | None = None,
        transaction_ids: Sequence[str] | None = None,
        category_ids: Sequence[str] | None = None,
        untagged: bool = False,
        search: str = "",
        sort: TransactionSort = "date_desc",
        source: TransactionSource | None = None,
    ) -> TransactionPage:
        if not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
            raise ValueError("Invalid pagination bounds.")
        if transaction_ids is not None and len(transaction_ids) > 100:
            raise ValueError("Select at most 100 transaction IDs.")
        categories = tuple(dict.fromkeys(category_ids or ()))
        if len(categories) > 100:
            raise ValueError("Select at most 100 categories.")
        if not {c.id for c in snapshot.categories}.issuperset(categories):
            raise LedgerNotFound("Category not found in this taxonomy.")
        if date_from and date_to and date_from > date_to:
            raise ValueError("date_from must not be later than date_to.")
        if import_id is not None:
            self.import_record(owner_id, import_id)
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            if (
                account_id is not None
                and not db.execute(
                    "SELECT 1 FROM accounts WHERE owner_id=? AND id=?", (owner_id, account_id)
                ).fetchone()
            ):
                raise LedgerNotFound("Account not found.")
            where = ["t.owner_id=?"]
            params: list[str | int] = [owner_id]
            for column, value in (
                ("t.account_id", account_id),
                ("t.transaction_date >=", date_from.isoformat() if date_from else None),
                ("t.transaction_date <=", date_to.isoformat() if date_to else None),
                ("t.direction", direction),
                ("t.source", source),
            ):
                if value is not None:
                    where.append(f"{column}{'' if column.endswith(('>=', '<=')) else '='}?")
                    params.append(value)
            if import_id is not None:
                where.append(
                    "EXISTS (SELECT 1 FROM import_rows ir WHERE ir.owner_id=t.owner_id AND ir.account_id=t.account_id AND ir.transaction_id=t.id AND ir.import_id=?)"
                )
                params.append(import_id)
            if transaction_ids is not None:
                placeholders = ",".join("?" for _ in transaction_ids)
                where.append(f"t.id IN ({placeholders})" if transaction_ids else "0")
                params.extend(transaction_ids)
            condition = " AND ".join(where)
            query, parameters = self._projected_query(db, snapshot, classifier, condition, params)
            query, parameters = self.search_transactions(db, query, parameters, search)
            # Selected categories and Untagged combine with OR, matching the
            # dashboard's effective category: an invalid (stale) tag counts as untagged.
            matches = []
            if categories:
                placeholders = ",".join("?" for _ in categories)
                matches.append(f"(valid AND category_id IN ({placeholders}))")
                parameters = (*parameters, *categories)
            if untagged:
                matches.append("NOT COALESCE(valid,0)")
            if matches:
                query = f"SELECT * FROM ({query}) WHERE {' OR '.join(matches)}"
            return self._page(db, query, parameters, limit, offset, sort)

    def _projected_query(
        self,
        db: sqlite3.Connection,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
        condition: str,
        params: Sequence[str | int],
    ) -> tuple[str, tuple[str | int, ...]]:
        joins, valid = self._tag_query(db)
        return (
            f"""SELECT t.*,a.account_number,g.category_id,g.source AS tag_source,g.reviewed,g.revision,g.source_revision,
            g.transaction_id AS tagged_id,c.name AS category_name,{valid} AS valid,
            (SELECT COALESCE(SUM(r.amount_minor),0) FROM transaction_returns r
             WHERE r.owner_id=t.owner_id AND (r.transaction_id=t.id OR r.return_transaction_id=t.id)) AS returned_minor
            FROM transactions t {joins} WHERE t.deleted_at IS NULL AND {condition}""",
            (*self._tag_parameters(snapshot, classifier), snapshot.taxonomy_id, *params),
        )

    @staticmethod
    def search_transactions(
        db: sqlite3.Connection, query: str, params: Sequence[str | int], search: str
    ) -> tuple[str, tuple[str | int, ...]]:
        if len(search) > 200:
            raise ValueError("Search may not exceed 200 characters.")
        if not search.strip():
            return query, tuple(params)
        db.create_function("casefold", 1, lambda value: (value or "").casefold())
        return (
            f"SELECT * FROM ({query}) WHERE instr(casefold(namen),?)>0 "
            "OR instr(casefold(counterparty),?)>0 OR instr(casefold(display_name),?)>0",
            (*params, *([search.strip().casefold()] * 3)),
        )

    def _page(
        self,
        db: sqlite3.Connection,
        query: str,
        params: Sequence[str | int],
        limit: int,
        offset: int,
        sort: TransactionSort | Literal["magnitude_desc"] = "date_desc",
    ) -> TransactionPage:
        order = {
            "date_desc": "transaction_date DESC,id DESC",
            "date_asc": "transaction_date ASC NULLS LAST,id DESC",
            "amount_desc": f"{NET_MINOR} DESC,transaction_date DESC,id DESC",
            "amount_asc": f"{NET_MINOR} ASC,transaction_date DESC,id DESC",
            "magnitude_desc": f"ABS({NET_MINOR}) DESC,transaction_date DESC,id DESC",
        }.get(sort)
        if order is None:
            raise ValueError("Invalid transaction sort.")
        total = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
        rows = db.execute(
            f"""SELECT * FROM ({query})
            ORDER BY {order} LIMIT ? OFFSET ?""",
            (*params, limit, offset),
        ).fetchall()
        entries = []
        for row in rows:
            minor = row["amount_minor"]
            amount = decimal_amount(minor)
            tag = (
                TransactionTagView(
                    row["category_id"],
                    row["category_name"],
                    row["tag_source"],
                    bool(row["reviewed"]),
                    row["revision"],
                )
                if row["valid"]
                else None
            )
            entries.append(
                TransactionView(
                    row["id"],
                    row["account_id"],
                    row["account_number"],
                    row["transaction_date"],
                    row["booking_date"],
                    row["direction"],
                    amount,
                    row["currency"],
                    row["namen"],
                    row["counterparty"],
                    tag,
                    row["tagged_id"] is not None and not bool(row["valid"]),
                    bool(row["is_internal_transfer"]),
                    row["transfer_revision"],
                    row["display_name"],
                    row["name_revision"],
                    row["source"],
                    decimal_amount(row["returned_minor"]),
                    decimal_amount(
                        minor + row["returned_minor"]
                        if minor < 0
                        else minor - row["returned_minor"]
                    ),
                    row["returns_revision"],
                )
            )
        return TransactionPage(tuple(entries), total, limit, offset)

    def dashboard(
        self,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        direction: str | None = None,
        search: str = "",
        category_id: str | None = None,
        untagged: bool = False,
        sort: TransactionSort = "date_desc",
        limit: int = 25,
        offset: int = 0,
        source: TransactionSource | None = None,
        returned_only: bool = False,
        counterparty: str | None = None,
    ) -> DashboardView:
        if not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
            raise ValueError("Invalid pagination bounds.")
        if date_from and date_to and date_from > date_to:
            raise ValueError("date_from must not be later than date_to.")
        if direction not in (None, "income", "expense"):
            raise ValueError("Invalid transaction direction.")
        if len(search) > 200:
            raise ValueError("Search must be at most 200 characters.")
        if category_id is not None and untagged:
            raise ValueError("Choose a category or untagged, not both.")
        if category_id is not None and category_id not in {c.id for c in snapshot.categories}:
            raise LedgerNotFound("Category not found in this taxonomy.")
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            where = ["t.owner_id=?"]
            params: list[str | int] = [owner_id]
            if direction is not None:
                where.append("t.direction=?")
                params.append(direction)
            if source is not None:
                where.append("t.source=?")
                params.append(source)
            if counterparty is not None:
                # The exact normalized name, matching the Insights merchant ranking.
                where.append("t.counterparty_key=?")
                params.append(description_key(counterparty))
            if date_from:
                where.append("t.transaction_date>=?")
                params.append(date_from.isoformat())
            if date_to:
                where.append("t.transaction_date<=?")
                params.append(date_to.isoformat())
            query, parameters = self._projected_query(
                db, snapshot, classifier, " AND ".join(where), params
            )
            query, parameters = self.search_transactions(db, query, parameters, search)
            if category_id is not None:
                query = f"SELECT * FROM ({query}) WHERE valid AND category_id=?"
                parameters = (*parameters, category_id)
            elif untagged:
                query = f"SELECT * FROM ({query}) WHERE NOT COALESCE(valid,0)"
            # Fully returned purchases are listed on their own; an incoming transaction that was
            # entirely used as a return counts nothing and is listed with neither.
            returned = f"SELECT * FROM ({query}) WHERE {FULLY_RETURNED} AND direction='expense'"
            listed = f"SELECT * FROM ({query}) WHERE NOT {FULLY_RETURNED}"
            returned_count = db.execute(
                f"SELECT COUNT(*) FROM ({returned})", parameters
            ).fetchone()[0]
            page = self._page(
                db, returned if returned_only else listed, parameters, limit, offset, sort
            )
            # Window aggregates also support ordinary GROUP BY aggregation. This
            # registration accepts text results without the integer-only stub
            # for create_aggregate in the installed Python type definitions.
            db.create_window_function("sum_magnitudes", 1, MagnitudeSum)
            groups = db.execute(
                f"""SELECT CASE WHEN valid THEN category_id END AS effective_id,
                CASE WHEN valid THEN category_name ELSE 'Untagged' END AS effective_name,
                direction, sum_magnitudes({NET_MINOR}) AS minor,COUNT(*) AS count
                FROM ({listed}) WHERE is_internal_transfer=0
                GROUP BY effective_id,effective_name,direction
                ORDER BY effective_name,effective_id,direction""",
                parameters,
            ).fetchall()
            income = sum(int(row["minor"]) for row in groups if row["direction"] == "income")
            expenses = sum(int(row["minor"]) for row in groups if row["direction"] == "expense")
            return DashboardView(
                page,
                decimal_amount(income),
                decimal_amount(expenses),
                "EUR",
                tuple(
                    CategoryTotal(
                        row["effective_id"],
                        row["effective_name"],
                        row["direction"],
                        decimal_amount(int(row["minor"])),
                        row["count"],
                    )
                    for row in sorted(groups, key=lambda row: -int(row["minor"]))
                ),
                returned_count,
            )

    def insights(
        self,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        classifier: ClassifierVersion,
        *,
        period: InsightPeriod,
        month: str | None,
        today: date,
    ) -> InsightsView:
        with closing(self.ledger.connect()) as db:
            db.execute("BEGIN")
            query, parameters = self._projected_query(
                db, snapshot, classifier, "t.owner_id=?", [owner_id]
            )
            # The same rows the dashboard totals: no own-account transfers, nothing fully returned.
            counted = f"""SELECT * FROM ({query})
                WHERE NOT {FULLY_RETURNED} AND is_internal_transfer=0"""
            db.create_window_function("sum_magnitudes", 1, MagnitudeSum)
            cells = [
                Cell(
                    row["month"],
                    row["direction"],
                    row["effective_id"],
                    row["effective_name"],
                    int(row["minor"]),
                )
                for row in db.execute(
                    f"""SELECT substr(transaction_date,1,7) AS month, direction,
                    CASE WHEN valid THEN category_id END AS effective_id,
                    CASE WHEN valid THEN category_name ELSE 'Untagged' END AS effective_name,
                    sum_magnitudes({NET_MINOR}) AS minor
                    FROM ({counted}) WHERE transaction_date IS NOT NULL
                    GROUP BY month,direction,effective_id,effective_name""",
                    parameters,
                )
            ]
            bounds = db.execute(
                f"""SELECT MIN(transaction_date) AS first, MAX(transaction_date) AS last,
                COALESCE(SUM(transaction_date IS NULL),0) AS undated FROM ({counted})""",
                parameters,
            ).fetchone()
            overview = build_overview(
                cells,
                date.fromisoformat(bounds["first"]) if bounds["first"] else None,
                date.fromisoformat(bounds["last"]) if bounds["last"] else None,
                period=period,
                change_month=month,
                today=today,
            )
            spent = f"""SELECT * FROM ({counted})
                WHERE direction='expense' AND transaction_date BETWEEN ? AND ?"""
            spent_parameters = (*parameters, overview.date_from or "", overview.date_to or "")
            placeholders = ",".join("?" for _ in PLACEHOLDER_COUNTERPARTY_KEYS)
            unnamed = f"(counterparty_key='' OR counterparty_key IN ({placeholders}))"
            merchants = []
            for row in db.execute(
                f"""SELECT MAX(counterparty) AS name, sum_magnitudes({NET_MINOR}) AS minor,
                COUNT(*) AS count FROM ({spent}) WHERE NOT {unnamed}
                GROUP BY counterparty_key""",
                (*spent_parameters, *PLACEHOLDER_COUNTERPARTY_KEYS),
            ):
                merchants.append((int(row["minor"]), row["name"], row["count"]))
            merchants.sort(key=lambda item: (-item[0], item[1].casefold()))
            unattributed = db.execute(
                f"""SELECT sum_magnitudes({NET_MINOR}) AS minor, COUNT(*) AS count
                FROM ({spent}) WHERE {unnamed}""",
                (*spent_parameters, *PLACEHOLDER_COUNTERPARTY_KEYS),
            ).fetchone()
            largest = self._page(db, spent, spent_parameters, 5, 0, "magnitude_desc")
            return InsightsView(
                "EUR",
                bounds["first"],
                bounds["last"],
                bounds["undated"],
                overview.months,
                overview.current,
                overview.previous,
                overview.categories,
                overview.change,
                overview.untagged,
                overview.untagged_share,
                tuple(
                    InsightMerchant(
                        name,
                        decimal_amount(minor),
                        count,
                        decimal_amount(rounded_share(minor, count)),
                    )
                    for minor, name, count in merchants[:10]
                ),
                decimal_amount(int(unattributed["minor"] or 0)),
                unattributed["count"],
                largest.entries,
            )
