from __future__ import annotations

from collections.abc import Sequence

from openai import OpenAI, OpenAIError

from app.categorizer import PROMPT_VERSION, CategorizationError, OpenAICategorizer, TokenUsage
from app.taxonomy import CategoryDefinition, ClassifierVersion


class LedgerAIProvider:
    """One bounded, non-retried Responses request using the existing payload builder."""

    def __init__(self, model: str, *, client: OpenAI | None = None):
        self.classifier = ClassifierVersion(model, PROMPT_VERSION)
        self._owns_client = client is None
        try:
            self._client = (
                OpenAI(timeout=30.0, max_retries=0)
                if client is None
                else client.with_options(timeout=30.0, max_retries=0)
            )
        except OpenAIError as exc:
            raise CategorizationError("The classification provider is not configured.") from exc
        self._categorizer = OpenAICategorizer(client=self._client, model=model)

    def classify_batch(
        self,
        descriptions: Sequence[str],
        categories: Sequence[CategoryDefinition],
        usage: TokenUsage,
    ) -> dict[str, str]:
        previous_calls = usage.api_calls
        try:
            return self._categorizer.categorize_batch(descriptions, categories, usage)
        finally:
            # Include failed attempts; token counts remain known-response counts.
            if usage.api_calls == previous_calls:
                usage.api_calls += 1

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
