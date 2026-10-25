from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import date

from app.ledger import LedgerStore
from app.ledger_models import (
    AccountView,
    ImportStatus,
    LedgerNotFound,
    TransactionPage,
    TransactionTagView,
    TransactionView,
)
from app.taxonomy import ClassifierVersion, TaxonomySnapshot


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
    ) -> TransactionPage:
        if not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
            raise ValueError("Invalid pagination bounds.")
        if transaction_ids is not None and len(transaction_ids) > 100:
            raise ValueError("Select at most 100 transaction IDs.")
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
            total = db.execute(
                f"SELECT COUNT(*) FROM transactions t WHERE {condition}", params
            ).fetchone()[0]
            joins, valid = self._tag_query(db)
            rows = db.execute(
                f"""SELECT t.*,a.account_number,g.category_id,g.source,g.reviewed,g.revision,
                g.transaction_id AS tagged_id,c.name AS category_name,{valid} AS valid
                FROM transactions t {joins} WHERE {condition}
                ORDER BY t.transaction_date DESC,t.id DESC LIMIT ? OFFSET ?""",
                (
                    *self._tag_parameters(snapshot, classifier),
                    snapshot.taxonomy_id,
                    *params,
                    limit,
                    offset,
                ),
            ).fetchall()
        entries = []
        for row in rows:
            minor = row["amount_minor"]
            amount = f"{'-' if minor < 0 else ''}{abs(minor) // 100}.{abs(minor) % 100:02d}"
            tag = (
                TransactionTagView(
                    row["category_id"],
                    row["category_name"],
                    row["source"],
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
                )
            )
        return TransactionPage(tuple(entries), total, limit, offset)
