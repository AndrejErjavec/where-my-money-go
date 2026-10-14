from __future__ import annotations

import os
import sqlite3
import unicodedata
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from dataclasses import dataclass


def description_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.split()).casefold()


@dataclass(frozen=True)
class CachedCategory:
    namen: str
    category: str
    source: str
    type: str = ""
    recipient: str = ""


class CategoryCache:
    def __init__(self, path: str | Path | None = None):
        configured = path or os.getenv("CACHE_DB_PATH", "data/category_cache.sqlite3")
        self.path = Path(configured)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            with connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS confirmed_categories (
                        description_key TEXT PRIMARY KEY,
                        namen TEXT NOT NULL,
                        category TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE IF NOT EXISTS ai_categories (
                        taxonomy_hash TEXT NOT NULL,
                        description_key TEXT NOT NULL,
                        namen TEXT NOT NULL,
                        category TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (taxonomy_hash, description_key)
                    );
                    CREATE TABLE IF NOT EXISTS transaction_context (
                        description_key TEXT NOT NULL,
                        type TEXT NOT NULL,
                        recipient TEXT NOT NULL,
                        PRIMARY KEY (description_key, type, recipient)
                    );
                    """
                )

    def lookup(self, descriptions: Sequence[str], taxonomy_hash: str, allowed: set[str]) -> dict[str, str]:
        keyed = {description_key(value): value for value in descriptions}
        if not keyed:
            return {}
        placeholders = ",".join("?" for _ in keyed)
        keys = list(keyed)
        resolved_by_key: dict[str, str] = {}
        with closing(self._connect()) as connection:
            confirmed = connection.execute(
                f"SELECT description_key, category FROM confirmed_categories WHERE description_key IN ({placeholders})",
                keys,
            ).fetchall()
            for key, category in confirmed:
                if category in allowed:
                    resolved_by_key[key] = category

            remaining = [key for key in keys if key not in resolved_by_key]
            if remaining:
                remaining_placeholders = ",".join("?" for _ in remaining)
                generated = connection.execute(
                    f"SELECT description_key, category FROM ai_categories "
                    f"WHERE taxonomy_hash = ? AND description_key IN ({remaining_placeholders})",
                    [taxonomy_hash, *remaining],
                ).fetchall()
                for key, category in generated:
                    if category in allowed:
                        resolved_by_key[key] = category
        return {
            original: resolved_by_key[description_key(original)]
            for original in descriptions
            if description_key(original) in resolved_by_key
        }

    def store_ai(self, assignments: Mapping[str, str], taxonomy_hash: str) -> None:
        rows = [(taxonomy_hash, description_key(namen), namen, category) for namen, category in assignments.items()]
        if not rows:
            return
        with closing(self._connect()) as connection:
            with connection:
                connection.executemany(
                    """
                    INSERT INTO ai_categories (taxonomy_hash, description_key, namen, category)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(taxonomy_hash, description_key) DO UPDATE SET
                        namen=excluded.namen, category=excluded.category, updated_at=CURRENT_TIMESTAMP
                    """,
                    rows,
                )

    def confirm(self, assignments: Mapping[str, str]) -> int:
        rows = [(description_key(namen), namen.strip(), category.strip()) for namen, category in assignments.items()]
        if not rows:
            return 0
        with closing(self._connect()) as connection:
            with connection:
                connection.executemany(
                    """
                    INSERT INTO confirmed_categories (description_key, namen, category)
                    VALUES (?, ?, ?)
                    ON CONFLICT(description_key) DO UPDATE SET
                        namen=excluded.namen, category=excluded.category, updated_at=CURRENT_TIMESTAMP
                    """,
                    rows,
                )
                connection.executemany(
                    "DELETE FROM ai_categories WHERE description_key = ?",
                    [(row[0],) for row in rows],
                )
        return len(rows)

    def store_context(self, observations: Sequence[tuple[str, str, str]]) -> None:
        """Store local display context without changing description-only tag matching."""
        rows = {
            (description_key(namen), transaction_type, recipient.strip())
            for namen, transaction_type, recipient in observations
            if namen.strip() and (transaction_type or recipient.strip())
        }
        with closing(self._connect()) as connection:
            with connection:
                connection.executemany(
                    "INSERT OR IGNORE INTO transaction_context (description_key, type, recipient) VALUES (?, ?, ?)",
                    rows,
                )

    def list_categories(self, taxonomy_hash: str, allowed: set[str], unknown: str) -> list[CachedCategory]:
        """Return the effective cache state, with human choices taking precedence."""
        with closing(self._connect()) as connection:
            confirmed = connection.execute(
                "SELECT description_key, namen, category FROM confirmed_categories"
            ).fetchall()
            confirmed_keys = {row[0] for row in confirmed}
            generated = connection.execute(
                "SELECT description_key, namen, category FROM ai_categories WHERE taxonomy_hash = ?",
                (taxonomy_hash,),
            ).fetchall()
            context = connection.execute(
                "SELECT description_key, type, recipient FROM transaction_context"
            ).fetchall()

        types: dict[str, set[str]] = {}
        recipients: dict[str, set[str]] = {}
        for key, transaction_type, recipient in context:
            if transaction_type:
                types.setdefault(key, set()).add(transaction_type)
            if recipient:
                recipients.setdefault(key, set()).add(recipient)

        def entry(key: str, namen: str, category: str, source: str) -> CachedCategory:
            observed = types.get(key, set())
            transaction_type = "both" if len(observed) > 1 else next(iter(observed), "")
            recipient = "; ".join(sorted(recipients.get(key, set()), key=str.casefold))
            return CachedCategory(namen, category, source, transaction_type, recipient)

        entries = [entry(key, namen, category, "confirmed") for key, namen, category in confirmed]
        entries.extend(
            entry(key, namen, category, "ai")
            for key, namen, category in generated
            if key not in confirmed_keys and category in allowed
        )
        return sorted(
            entries,
            key=lambda entry: (entry.category != unknown, entry.category.casefold(), entry.namen.casefold()),
        )
