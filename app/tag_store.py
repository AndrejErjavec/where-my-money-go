from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app.cache import description_key
from app.ledger import LOCAL_OWNER_ID, LedgerStore
from app.migrations.runner import migrate
from app.review import group_id
from app.tag_resolution import ResolvedTag, TagDecision, TagRevisionConflict, resolve_tag
from app.taxonomy import (
    DEFAULT_CATEGORIES,
    CachedSuggestion,
    CategoryDefinition,
    CategoryDraft,
    ClassifierVersion,
    StoredCategory,
    TaxonomyConflict,
    TaxonomySnapshot,
    normalize_categories,
    taxonomy_fingerprint,
)


class TagStore:
    """Versioned taxonomy and suggestion storage, separate from legacy mappings.

    Explicit trusted owner scope is required on every operation. This adapter
    resolves persisted decisions and suggestions without calling a provider.
    """

    def __init__(self, path: str | Path):
        self.ledger = LedgerStore(path)
        with closing(self.ledger.connect()) as db:
            migrate(db, "tags")

    def _snapshot(self, db: sqlite3.Connection, owner_id: str, version_id: str) -> TaxonomySnapshot:
        version = db.execute(
            "SELECT * FROM taxonomy_versions WHERE owner_id=? AND id=?", (owner_id, version_id)
        ).fetchone()
        if version is None:
            raise ValueError("Taxonomy version not found in the current owner scope.")
        categories = []
        for row in db.execute(
            "SELECT * FROM taxonomy_version_categories WHERE owner_id=? AND version_id=? ORDER BY position",
            (owner_id, version_id),
        ):
            examples: object = json.loads(row["examples_json"])
            if not isinstance(examples, list) or not all(
                isinstance(item, str) for item in examples
            ):
                raise ValueError("Stored category examples are invalid.")
            categories.append(
                StoredCategory(
                    row["category_id"],
                    CategoryDefinition(
                        row["name"],
                        row["definition"],
                        tuple(item for item in examples if isinstance(item, str)),
                    ),
                )
            )
        return TaxonomySnapshot(
            version["id"],
            version["taxonomy_id"],
            version["revision"],
            version["fingerprint"],
            tuple(categories),
        )

    def get_version(self, owner_id: str, version_id: str) -> TaxonomySnapshot:
        with closing(self.ledger.connect()) as db:
            return self._snapshot(db, owner_id, version_id)

    def current_taxonomy(self, owner_id: str, taxonomy_id: str) -> TaxonomySnapshot:
        with closing(self.ledger.connect()) as db:
            version = db.execute(
                """SELECT v.id FROM taxonomy_versions v JOIN taxonomies t
                ON t.owner_id=v.owner_id AND t.id=v.taxonomy_id AND t.current_revision=v.revision
                WHERE t.owner_id=? AND t.id=?""",
                (owner_id, taxonomy_id),
            ).fetchone()
            if version is None:
                raise ValueError("Taxonomy not found in the current owner scope.")
            return self._snapshot(db, owner_id, version["id"])

    def create_taxonomy(
        self, owner_id: str, name: str, categories: Sequence[CategoryDraft]
    ) -> TaxonomySnapshot:
        if not name.strip() or len(name) > 80:
            raise ValueError("Taxonomy name must contain 1–80 characters.")
        return self._save(owner_id, categories, name=name)

    def revise_taxonomy(
        self,
        owner_id: str,
        taxonomy_id: str,
        expected_revision: int,
        categories: Sequence[CategoryDraft],
    ) -> TaxonomySnapshot:
        return self._save(
            owner_id, categories, taxonomy_id=taxonomy_id, expected_revision=expected_revision
        )

    def _save(
        self,
        owner_id: str,
        drafts: Sequence[CategoryDraft],
        *,
        name: str = "",
        taxonomy_id: str | None = None,
        expected_revision: int | None = None,
        new_taxonomy_id: str | None = None,
    ) -> TaxonomySnapshot:
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._save_in(
                db,
                owner_id,
                drafts,
                name=name,
                taxonomy_id=taxonomy_id,
                expected_revision=expected_revision,
                new_taxonomy_id=new_taxonomy_id,
            )

    def _save_in(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        drafts: Sequence[CategoryDraft],
        *,
        name: str = "",
        taxonomy_id: str | None = None,
        expected_revision: int | None = None,
        new_taxonomy_id: str | None = None,
    ) -> TaxonomySnapshot:
        names = [draft.definition.name.strip().casefold() for draft in drafts]
        if len(set(names)) != len(names):
            raise ValueError("Category names must be unique (case-insensitive).")
        definitions = normalize_categories([draft.definition for draft in drafts])
        supplied = {draft.definition.name.strip().casefold(): draft.category_id for draft in drafts}
        previous = None
        if taxonomy_id is None:
            taxonomy_id = new_taxonomy_id or uuid4().hex
            db.execute(
                "INSERT INTO taxonomies (id,owner_id,name,current_revision) VALUES (?,?,?,0)",
                (taxonomy_id, owner_id, name.strip()),
            )
            revision = 1
        else:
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
            previous = self._snapshot(db, owner_id, version_id)
            revision = current["current_revision"] + 1
        by_name = (
            {c.definition.name.casefold(): c.id for c in previous.categories} if previous else {}
        )
        stored = []
        for definition in definitions:
            explicit_id = supplied.get(definition.name.casefold())
            if explicit_id is not None:
                if not db.execute(
                    "SELECT 1 FROM categories WHERE owner_id=? AND taxonomy_id=? AND id=?",
                    (owner_id, taxonomy_id, explicit_id),
                ).fetchone():
                    raise ValueError("Category ID does not belong to this taxonomy and owner.")
                category_id = explicit_id
            else:
                category_id = by_name.get(definition.name.casefold()) or uuid4().hex
            stored.append(StoredCategory(category_id, definition))
        if len({category.id for category in stored}) != len(stored):
            raise ValueError("A category ID may only appear once in a taxonomy version.")
        if previous and previous.categories == tuple(stored):
            return previous
        version_id = uuid4().hex
        fingerprint = taxonomy_fingerprint(definitions)
        db.execute(
            "INSERT INTO taxonomy_versions (id,owner_id,taxonomy_id,revision,fingerprint) VALUES (?,?,?,?,?)",
            (version_id, owner_id, taxonomy_id, revision, fingerprint),
        )
        for position, category in enumerate(stored):
            db.execute(
                "INSERT INTO categories (id,owner_id,taxonomy_id) VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                (category.id, owner_id, taxonomy_id),
            )
            definition = category.definition
            db.execute(
                """INSERT INTO taxonomy_version_categories
                (owner_id,taxonomy_id,version_id,category_id,position,name,name_key,definition,examples_json)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    owner_id,
                    taxonomy_id,
                    version_id,
                    category.id,
                    position,
                    definition.name,
                    definition.name.casefold(),
                    definition.description,
                    json.dumps(definition.examples, ensure_ascii=False),
                ),
            )
        db.execute(
            "UPDATE taxonomies SET current_revision=? WHERE owner_id=? AND id=?",
            (revision, owner_id, taxonomy_id),
        )
        return TaxonomySnapshot(version_id, taxonomy_id, revision, fingerprint, tuple(stored))

    def _lookup(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        descriptions: Sequence[str],
        classifier: ClassifierVersion,
    ) -> dict[str, CachedSuggestion]:
        if classifier.normalization_version != 1:
            return {}
        keyed = {description_key(description): description for description in descriptions}
        if "" in keyed:
            raise ValueError("Suggestion descriptions must be non-empty.")
        found: dict[str, CachedSuggestion] = {}
        keys = list(keyed)
        for start in range(0, len(keys), 400):
            chunk = keys[start : start + 400]
            placeholders = ",".join("?" for _ in chunk)
            for row in db.execute(
                f"""SELECT s.id,s.description_key,s.category_id,c.name FROM ai_suggestions s
                JOIN taxonomy_versions v ON v.owner_id=s.owner_id AND v.id=s.version_id
                JOIN taxonomy_version_categories original ON original.owner_id=s.owner_id
                AND original.taxonomy_id=s.taxonomy_id AND original.version_id=s.version_id
                AND original.category_id=s.category_id
                JOIN taxonomy_version_categories c ON c.owner_id=s.owner_id AND c.taxonomy_id=s.taxonomy_id
                AND c.category_id=s.category_id AND c.version_id=? AND c.name=original.name
                WHERE s.owner_id=? AND s.taxonomy_id=? AND s.taxonomy_fingerprint=?
                AND s.model=? AND s.prompt_version=? AND s.normalization_version=?
                AND s.description_key IN ({placeholders}) ORDER BY v.revision DESC""",
                (
                    snapshot.id,
                    owner_id,
                    snapshot.taxonomy_id,
                    snapshot.fingerprint,
                    classifier.model,
                    classifier.prompt_version,
                    classifier.normalization_version,
                    *chunk,
                ),
            ):
                found.setdefault(
                    row["description_key"],
                    CachedSuggestion(row["id"], row["category_id"], row["name"]),
                )
        return {
            description: found[description_key(description)]
            for description in descriptions
            if description_key(description) in found
        }

    def lookup_suggestions(
        self,
        owner_id: str,
        version_id: str,
        descriptions: Sequence[str],
        classifier: ClassifierVersion,
    ) -> dict[str, CachedSuggestion]:
        with closing(self.ledger.connect()) as db:
            return self._lookup(
                db, owner_id, self._snapshot(db, owner_id, version_id), descriptions, classifier
            )

    def store_suggestions(
        self,
        owner_id: str,
        version_id: str,
        assignments: Mapping[str, str],
        classifier: ClassifierVersion,
        *,
        replace_carried: bool = False,
    ) -> dict[str, CachedSuggestion]:
        """Store fresh answers; with ``replace_carried`` they overwrite copied ones."""
        if classifier.normalization_version != 1:
            raise ValueError("Unsupported description normalization version.")
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = self._snapshot(db, owner_id, version_id)
            allowed = {category.definition.name: category.id for category in snapshot.categories}
            keyed: dict[str, str] = {}
            for description, name in assignments.items():
                key = description_key(description)
                if not key or name not in allowed:
                    raise ValueError(
                        "Suggestion must have a description and a category in the requested taxonomy version."
                    )
                if key in keyed and keyed[key] != name:
                    raise ValueError("Conflicting suggestions for the same normalized description.")
                keyed[key] = name
            existing = self._lookup(db, owner_id, snapshot, list(assignments), classifier)
            covered = {description_key(description) for description in existing}
            by_key = {description_key(d): found for d, found in existing.items()}
            carried = self._carried_ids(db, owner_id, [f.id for f in by_key.values()])
            for key, name in keyed.items():
                if key in covered:
                    if replace_carried and by_key[key].id in carried:
                        db.execute(
                            "UPDATE ai_suggestions SET category_id=?,carried_from=NULL WHERE owner_id=? AND id=?",
                            (allowed[name], owner_id, by_key[key].id),
                        )
                    continue
                db.execute(
                    """INSERT INTO ai_suggestions
                    (id,owner_id,taxonomy_id,version_id,taxonomy_fingerprint,description_key,category_id,model,prompt_version,normalization_version)
                    VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(owner_id,taxonomy_id,taxonomy_fingerprint,description_key,model,prompt_version,normalization_version,version_id) DO NOTHING""",
                    (
                        uuid4().hex,
                        owner_id,
                        snapshot.taxonomy_id,
                        version_id,
                        snapshot.fingerprint,
                        key,
                        allowed[name],
                        classifier.model,
                        classifier.prompt_version,
                        classifier.normalization_version,
                    ),
                )
            return self._lookup(db, owner_id, snapshot, list(assignments), classifier)

    @staticmethod
    def _carried_ids(db: sqlite3.Connection, owner_id: str, ids: Sequence[str]) -> set[str]:
        found: set[str] = set()
        for start in range(0, len(ids), 400):
            chunk = list(ids[start : start + 400])
            marks = ",".join("?" for _ in chunk)
            found.update(
                row[0]
                for row in db.execute(
                    f"SELECT id FROM ai_suggestions WHERE owner_id=? AND carried_from IS NOT NULL AND id IN ({marks})",
                    (owner_id, *chunk),
                )
            )
        return found

    def carried_suggestion_ids(self, owner_id: str, ids: Sequence[str]) -> set[str]:
        """Which suggestions were copied across a taxonomy edit instead of freshly asked."""
        with closing(self.ledger.connect()) as db:
            return self._carried_ids(db, owner_id, ids)

    def clear_suggestions(self, owner_id: str, taxonomy_id: str) -> int:
        with closing(self.ledger.connect()) as db, db:
            if not db.execute(
                "SELECT 1 FROM taxonomies WHERE owner_id=? AND id=?", (owner_id, taxonomy_id)
            ).fetchone():
                raise ValueError("Taxonomy not found in the current owner scope.")
            return db.execute(
                "DELETE FROM ai_suggestions WHERE owner_id=? AND taxonomy_id=?",
                (owner_id, taxonomy_id),
            ).rowcount

    def resolve_transactions(
        self,
        owner_id: str,
        version_id: str,
        transaction_ids: Sequence[str],
        classifier: ClassifierVersion,
        *,
        expected_revisions: Mapping[str, int] | None = None,
    ) -> tuple[ResolvedTag, ...]:
        """Explicitly recompute up to 1,000 effective tags atomically, without AI.

        Legacy human choices belong only to the original local owner. Override
        creation and review UI integration remain separate manual-save work.
        """
        if len(transaction_ids) > 1000 or len(set(transaction_ids)) != len(transaction_ids):
            raise ValueError("Select at most 1,000 distinct transaction IDs per batch.")
        if expected_revisions is not None and set(expected_revisions) != set(transaction_ids):
            raise ValueError("Expected revisions must cover the complete selected batch.")
        with closing(self.ledger.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.resolve_in_transaction(
                db, owner_id, version_id, transaction_ids, classifier, expected_revisions
            )

    def resolve_in_transaction(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        version_id: str,
        transaction_ids: Sequence[str],
        classifier: ClassifierVersion,
        expected_revisions: Mapping[str, int] | None = None,
    ) -> tuple[ResolvedTag, ...]:
        """Resolve inside a caller-owned atomic manual-review operation."""
        if not db.in_transaction:
            raise ValueError("Tag resolution requires an active transaction.")
        if len(transaction_ids) > 1000 or len(set(transaction_ids)) != len(transaction_ids):
            raise ValueError("Select at most 1,000 distinct transaction IDs per batch.")
        snapshot = self._snapshot(db, owner_id, version_id)
        current_revision = db.execute(
            "SELECT current_revision FROM taxonomies WHERE owner_id=? AND id=?",
            (owner_id, snapshot.taxonomy_id),
        ).fetchone()["current_revision"]
        if snapshot.revision != current_revision:
            raise TaxonomyConflict("Resolve tags using the current taxonomy revision.")
        transactions: dict[str, sqlite3.Row] = {}
        overrides: dict[str, sqlite3.Row] = {}
        existing: dict[str, sqlite3.Row] = {}
        for start in range(0, len(transaction_ids), 400):
            chunk = transaction_ids[start : start + 400]
            placeholders = ",".join("?" for _ in chunk)
            for row in db.execute(
                f"SELECT * FROM transactions WHERE owner_id=? AND id IN ({placeholders})",
                (owner_id, *chunk),
            ):
                transactions[row["id"]] = row
            for row in db.execute(
                f"SELECT * FROM transaction_overrides WHERE owner_id=? AND taxonomy_id=? AND transaction_id IN ({placeholders})",
                (owner_id, snapshot.taxonomy_id, *chunk),
            ):
                overrides[row["transaction_id"]] = row
            for row in db.execute(
                f"SELECT * FROM transaction_tags WHERE owner_id=? AND taxonomy_id=? AND transaction_id IN ({placeholders})",
                (owner_id, snapshot.taxonomy_id, *chunk),
            ):
                existing[row["transaction_id"]] = row
        if len(transactions) != len(transaction_ids):
            raise ValueError("Transaction not found in the current owner scope.")
        if expected_revisions is not None:
            for transaction_id in transaction_ids:
                previous = existing.get(transaction_id)
                revision = previous["revision"] if previous else 0
                if expected_revisions[transaction_id] != revision:
                    raise TagRevisionConflict(
                        "Stored tags changed while classification was running."
                    )
        by_name = {category.definition.name: category.id for category in snapshot.categories}
        by_id = {category.id: category.definition.name for category in snapshot.categories}
        suggestions = self._lookup(
            db, owner_id, snapshot, [row["namen"] for row in transactions.values()], classifier
        )
        exact, broad = self._legacy_decisions(db, owner_id, list(transactions.values()))
        exact = self._bind_legacy_categories(db, owner_id, snapshot, exact)
        broad = self._bind_legacy_categories(db, owner_id, snapshot, broad)
        resolved = []
        for transaction_id in transaction_ids:
            transaction = transactions[transaction_id]
            override = overrides.get(transaction_id)
            override_name = by_id.get(override["category_id"]) if override else None
            suggestion = suggestions.get(transaction["namen"])
            decision = resolve_tag(
                set(by_name),
                override=(
                    TagDecision(
                        override_name,
                        "override",
                        bool(override["reviewed"]),
                        transaction_id,
                        str(override["revision"]),
                    )
                    if override is not None and override_name is not None
                    else None
                ),
                exact=exact.get(
                    group_id(
                        transaction["namen"],
                        transaction["direction"],
                        transaction["counterparty"] or "",
                    )
                ),
                broad=broad.get(transaction["description_key"]),
                suggestion=TagDecision(suggestion.category_name, "ai", source_id=suggestion.id)
                if suggestion
                else None,
            ) or TagDecision("Unknown", "unknown")
            category_id = by_name[decision.category]
            metadata = classifier if decision.source == "ai" else None
            data = (
                transaction["account_id"],
                version_id,
                category_id,
                decision.source,
                int(decision.reviewed),
                decision.source_id,
                decision.source_revision,
                metadata.model if metadata else None,
                metadata.prompt_version if metadata else None,
                metadata.normalization_version if metadata else None,
            )
            previous = existing.get(transaction_id)
            columns = (
                "account_id",
                "version_id",
                "category_id",
                "source",
                "reviewed",
                "source_id",
                "source_revision",
                "model",
                "prompt_version",
                "normalization_version",
            )
            revision = previous["revision"] if previous else 0
            if previous is None or tuple(previous[column] for column in columns) != data:
                revision += 1
                db.execute(
                    """INSERT INTO transaction_tags
                    (owner_id,taxonomy_id,transaction_id,account_id,version_id,category_id,source,reviewed,source_id,source_revision,model,prompt_version,normalization_version,revision)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(owner_id,taxonomy_id,transaction_id) DO UPDATE SET
                    account_id=excluded.account_id, version_id=excluded.version_id,
                    category_id=excluded.category_id, source=excluded.source, reviewed=excluded.reviewed,
                    source_id=excluded.source_id, source_revision=excluded.source_revision,
                    model=excluded.model, prompt_version=excluded.prompt_version,
                    normalization_version=excluded.normalization_version, revision=excluded.revision,
                    resolved_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')""",
                    (owner_id, snapshot.taxonomy_id, transaction_id, *data, revision),
                )
            resolved.append(
                ResolvedTag(transaction_id, version_id, category_id, decision, revision, metadata)
            )
        return tuple(resolved)

    def _bind_legacy_categories(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        snapshot: TaxonomySnapshot,
        decisions: Mapping[str, TagDecision],
    ) -> dict[str, TagDecision]:
        """Bind a known legacy decision revision to a stable category identity.

        Legacy names are matched exactly on first use, without inferring aliases.
        The association then survives an explicit category rename. Retired IDs
        stay bound and cannot silently become a new category with the old name.
        """
        by_name = {c.definition.name: c.id for c in snapshot.categories}
        by_id = {c.id: c.definition.name for c in snapshot.categories}
        bound = {}
        for key, decision in decisions.items():
            identity = (
                owner_id,
                snapshot.taxonomy_id,
                decision.source,
                decision.source_id,
                decision.source_revision,
                decision.category,
            )
            previous = db.execute(
                """SELECT category_id FROM legacy_decision_categories WHERE owner_id=? AND taxonomy_id=?
                AND source=? AND source_id=? AND source_revision=? AND source_category=?""",
                identity,
            ).fetchone()
            category_id = previous["category_id"] if previous else by_name.get(decision.category)
            if category_id not in by_id:
                continue
            if previous is None:
                db.execute(
                    "INSERT INTO legacy_decision_categories VALUES (?,?,?,?,?,?,?)",
                    (*identity, category_id),
                )
            bound[key] = TagDecision(
                by_id[category_id],
                decision.source,
                decision.reviewed,
                decision.source_id,
                decision.source_revision,
            )
        return bound

    def _legacy_decisions(
        self,
        db: sqlite3.Connection,
        owner_id: str,
        transactions: Sequence[sqlite3.Row],
    ) -> tuple[dict[str, TagDecision], dict[str, TagDecision]]:
        exact: dict[str, TagDecision] = {}
        broad: dict[str, TagDecision] = {}
        if owner_id != LOCAL_OWNER_ID:
            return exact, broad
        tables = {
            row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        groups = list(
            dict.fromkeys(
                group_id(row["namen"], row["direction"], row["counterparty"] or "")
                for row in transactions
            )
        )
        keys = list(dict.fromkeys(row["description_key"] for row in transactions))
        if "review_rules" in tables:
            for start in range(0, len(groups), 400):
                chunk = groups[start : start + 400]
                placeholders = ",".join("?" for _ in chunk)
                for row in db.execute(
                    f"SELECT * FROM review_rules WHERE category IS NOT NULL AND group_id IN ({placeholders})",
                    chunk,
                ):
                    exact[row["group_id"]] = TagDecision(
                        row["category"],
                        "exact_rule",
                        bool(row["reviewed"]),
                        row["group_id"],
                        str(row["revision"]),
                    )
        if "confirmed_categories" in tables:
            for start in range(0, len(keys), 400):
                chunk = keys[start : start + 400]
                placeholders = ",".join("?" for _ in chunk)
                for row in db.execute(
                    f"SELECT * FROM confirmed_categories WHERE description_key IN ({placeholders})",
                    chunk,
                ):
                    broad[row["description_key"]] = TagDecision(
                        row["category"],
                        "description_rule",
                        True,
                        row["description_key"],
                        row["updated_at"],
                    )
        return exact, broad

    def transaction_descriptions(
        self, owner_id: str, transaction_ids: Sequence[str]
    ) -> dict[str, str]:
        """Return only the local description fields needed by classification orchestration."""
        if len(transaction_ids) > 1000 or len(set(transaction_ids)) != len(transaction_ids):
            raise ValueError("Select at most 1,000 distinct transaction IDs per batch.")
        found = {}
        with closing(self.ledger.connect()) as db:
            for start in range(0, len(transaction_ids), 400):
                chunk = transaction_ids[start : start + 400]
                placeholders = ",".join("?" for _ in chunk)
                for row in db.execute(
                    f"SELECT id,namen FROM transactions WHERE owner_id=? AND id IN ({placeholders})",
                    (owner_id, *chunk),
                ):
                    found[row["id"]] = row["namen"]
        if len(found) != len(transaction_ids):
            raise ValueError("Transaction not found in the current owner scope.")
        return found

    def default_taxonomy(self) -> TaxonomySnapshot:
        """Initialize one deterministic default collection for the local app."""
        taxonomy_id = "local-default"
        try:
            return self.current_taxonomy(LOCAL_OWNER_ID, taxonomy_id)
        except ValueError:
            pass
        try:
            return self._save(
                LOCAL_OWNER_ID,
                [CategoryDraft(category) for category in DEFAULT_CATEGORIES],
                name="Default categories",
                new_taxonomy_id=taxonomy_id,
            )
        except sqlite3.IntegrityError:
            # Another request may have created the same default while we waited.
            return self.current_taxonomy(LOCAL_OWNER_ID, taxonomy_id)

    def taxonomies(self, owner_id: str) -> tuple[TaxonomySnapshot, ...]:
        with closing(self.ledger.connect()) as db:
            ids = [
                row[0]
                for row in db.execute(
                    """SELECT v.id FROM taxonomy_versions v JOIN taxonomies t
                ON t.owner_id=v.owner_id AND t.id=v.taxonomy_id AND t.current_revision=v.revision
                WHERE t.owner_id=? ORDER BY t.created_at,t.id""",
                    (owner_id,),
                )
            ]
            return tuple(self._snapshot(db, owner_id, version_id) for version_id in ids)
