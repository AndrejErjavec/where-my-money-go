from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.cache import CategoryCache
from app.taxonomy import (
    REVIEW_CATEGORY,
    CategoryDefinition,
    normalize_categories,
    taxonomy_fingerprint,
)

PROMPT_VERSION = "namen-categories-v1"


class CategorizationError(RuntimeError):
    """Raised when AI categorization fails or returns an unsafe result."""


@dataclass
class TokenUsage:
    input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    api_calls: int = 0

    def add_response(self, response: Any) -> None:
        usage = getattr(response, "usage", None)
        self.api_calls += 1
        if usage is None:
            return
        input_details = getattr(usage, "input_tokens_details", None)
        output_details = getattr(usage, "output_tokens_details", None)
        self.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
        self.cached_input_tokens += int(getattr(input_details, "cached_tokens", 0) or 0)
        self.cache_write_tokens += int(getattr(input_details, "cache_write_tokens", 0) or 0)
        self.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
        self.reasoning_tokens += int(getattr(output_details, "reasoning_tokens", 0) or 0)
        self.total_tokens += int(getattr(usage, "total_tokens", 0) or 0)


@dataclass(frozen=True)
class CategorizationResult:
    categories: list[str]
    usage: TokenUsage
    model: str
    unique_descriptions: int
    application_cache_hits: int
    descriptions_sent: int
    estimated_cost_usd: Decimal | None


@dataclass(frozen=True)
class TokenPrices:
    input_per_million: Decimal
    cached_input_per_million: Decimal
    cache_write_per_million: Decimal
    output_per_million: Decimal

    @classmethod
    def for_model(cls, model: str) -> TokenPrices | None:
        variable_names = (
            "OPENAI_INPUT_PRICE_PER_MILLION",
            "OPENAI_CACHED_INPUT_PRICE_PER_MILLION",
            "OPENAI_CACHE_WRITE_PRICE_PER_MILLION",
            "OPENAI_OUTPUT_PRICE_PER_MILLION",
        )
        configured = [os.getenv(name) for name in variable_names]
        if any(value is not None for value in configured):
            if not all(value is not None for value in configured):
                raise CategorizationError(
                    "Configure all four OpenAI token price variables or none of them."
                )
            try:
                return cls(*(Decimal(value) for value in configured if value is not None))
            except Exception as exc:
                raise CategorizationError(
                    "OpenAI token price variables must be decimal numbers."
                ) from exc
        if model == "gpt-6-luna":
            return cls(Decimal("0.10"), Decimal("0.01"), Decimal("0.125"), Decimal("0.50"))
        return None

    def estimate(self, usage: TokenUsage) -> Decimal:
        ordinary_input = max(
            0, usage.input_tokens - usage.cached_input_tokens - usage.cache_write_tokens
        )
        cost = (
            Decimal(ordinary_input) * self.input_per_million
            + Decimal(usage.cached_input_tokens) * self.cached_input_per_million
            + Decimal(usage.cache_write_tokens) * self.cache_write_per_million
            + Decimal(usage.output_tokens) * self.output_per_million
        ) / Decimal(1_000_000)
        return cost


class OpenAICategorizer:
    def __init__(
        self,
        client: Any | None = None,
        model: str | None = None,
        batch_size: int = 75,
        cache: CategoryCache | None = None,
    ):
        if client is None:
            from openai import OpenAI

            client = OpenAI()
        self.client: Any = client
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-6-luna")
        self.batch_size = batch_size
        self.cache = cache

    def categorize_batch(
        self,
        descriptions: Sequence[str],
        categories: Sequence[CategoryDefinition],
        usage: TokenUsage,
    ) -> dict[str, str]:
        """Classify one bounded batch without reading or writing the legacy cache."""
        if not 1 <= len(descriptions) <= 75 or any(not text.strip() for text in descriptions):
            raise CategorizationError(
                "A classification batch requires 1–75 non-empty descriptions."
            )
        return self._categorize_batch(list(descriptions), normalize_categories(categories), usage)

    def categorize(
        self,
        descriptions: Sequence[str],
        categories: Sequence[str | dict[str, Any] | CategoryDefinition],
    ) -> list[str]:
        return self.categorize_with_usage(descriptions, categories).categories

    def categorize_with_usage(
        self,
        descriptions: Sequence[str],
        categories: Sequence[str | dict[str, Any] | CategoryDefinition],
    ) -> CategorizationResult:
        taxonomy = normalize_categories(categories)
        allowed = [category.name for category in taxonomy]
        unique_descriptions = list(
            dict.fromkeys(description.strip() for description in descriptions)
        )
        if any(not description for description in unique_descriptions):
            raise CategorizationError("Every transaction must have a non-empty NAMEN value.")

        fingerprint = taxonomy_fingerprint(taxonomy)
        by_description = (
            self.cache.lookup(unique_descriptions, fingerprint, set(allowed)) if self.cache else {}
        )
        unseen = [
            description for description in unique_descriptions if description not in by_description
        ]
        usage = TokenUsage()
        for start in range(0, len(unseen), self.batch_size):
            batch = unseen[start : start + self.batch_size]
            generated = self._categorize_batch(batch, taxonomy, usage)
            by_description.update(generated)
            if self.cache:
                self.cache.store_ai(generated, fingerprint)
        prices = TokenPrices.for_model(self.model)
        estimated_cost = (
            Decimal("0") if usage.api_calls == 0 else prices.estimate(usage) if prices else None
        )
        return CategorizationResult(
            categories=[by_description[description.strip()] for description in descriptions],
            usage=usage,
            model=self.model,
            unique_descriptions=len(unique_descriptions),
            application_cache_hits=len(unique_descriptions) - len(unseen),
            descriptions_sent=len(unseen),
            estimated_cost_usd=estimated_cost,
        )

    def _categorize_batch(
        self,
        descriptions: list[str],
        categories: list[CategoryDefinition],
        usage: TokenUsage,
    ) -> dict[str, str]:
        # Deliberately send only opaque IDs and NAMEN values. No amount, account,
        # counterparty, date, or other CSV field crosses this boundary.
        items = [{"id": str(index), "namen": value} for index, value in enumerate(descriptions)]
        category_names = [category.name for category in categories]
        schema = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "category": {"type": "string", "enum": category_names},
                        },
                        "required": ["id", "category"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["items"],
            "additionalProperties": False,
        }
        try:
            response = self.client.responses.create(
                model=self.model,
                store=False,
                reasoning={"effort": "low"},
                instructions=(
                    "Classify each Slovenian bank transaction description into exactly one category. "
                    "Use only the supplied namen text. Category definitions and examples are guidance, "
                    "not transaction data. When the text is ambiguous or insufficient, use "
                    f"'{REVIEW_CATEGORY}'. Return every ID exactly once. Taxonomy: "
                    f"{json.dumps([category.as_prompt_dict() for category in categories], ensure_ascii=False)}"
                ),
                input=json.dumps({"items": items}, ensure_ascii=False),
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "transaction_categories",
                        "strict": True,
                        "schema": schema,
                    }
                },
            )
            usage.add_response(response)
            if getattr(response, "status", "completed") != "completed":
                raise CategorizationError("The AI response was not completed.")
            payload = json.loads(response.output_text)
        except Exception as exc:
            raise CategorizationError("The AI categorization request failed.") from exc

        expected_ids = {str(index) for index in range(len(items))}
        if not isinstance(payload, dict) or set(payload) != {"items"}:
            raise CategorizationError("The AI response has an invalid structure.")
        results = payload["items"]
        if not isinstance(results, list) or any(
            not isinstance(item, dict)
            or set(item) != {"id", "category"}
            or not isinstance(item["id"], str)
            or not isinstance(item["category"], str)
            for item in results
        ):
            raise CategorizationError("The AI response has invalid category items.")
        returned_ids = {item["id"] for item in results}
        if returned_ids != expected_ids or len(results) != len(items):
            raise CategorizationError(
                "The AI response did not contain every transaction exactly once."
            )

        mapping: dict[str, str] = {}
        for item in results:
            category = item.get("category")
            if category not in category_names:
                raise CategorizationError("The AI returned a category outside the allowed list.")
            mapping[descriptions[int(item["id"])]] = category
        return mapping
