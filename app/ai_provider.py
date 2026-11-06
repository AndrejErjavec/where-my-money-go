from __future__ import annotations

from collections.abc import Sequence
from dataclasses import fields, replace

from openai import OpenAI, OpenAIError
from openai.types.responses import Response

from app.categorizer import PROMPT_VERSION, CategorizationError, OpenAICategorizer, TokenUsage
from app.classification_service import (
    BatchAssignments,
    ProviderFailure,
    ProviderResponse,
    diagnostic_id,
    failure_response,
)
from app.taxonomy import CategoryDefinition, ClassifierVersion


class _BatchUsage(TokenUsage):
    """Capture only response metadata; the existing parser validates output text."""

    response_id: str | None = None
    request_id: str | None = None

    def add_response(self, response: Response) -> None:
        self.response_id = diagnostic_id(getattr(response, "id", None))
        self.request_id = diagnostic_id(getattr(response, "_request_id", None))
        super().add_response(response)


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
        batch_usage = _BatchUsage()
        try:
            assignments = self._categorizer.categorize_batch(descriptions, categories, batch_usage)
            return BatchAssignments(
                assignments,
                ProviderResponse(
                    "success",
                    self.classifier.model,
                    response_id=batch_usage.response_id,
                    request_id=batch_usage.request_id,
                ),
            )
        except CategorizationError as exc:
            response = failure_response(exc, self.classifier.model)
            raise ProviderFailure(
                replace(
                    response,
                    response_id=batch_usage.response_id,
                    request_id=response.request_id or batch_usage.request_id,
                )
            ) from exc
        finally:
            batch_usage.api_calls = max(1, batch_usage.api_calls)
            for field in fields(TokenUsage):
                setattr(
                    usage, field.name, getattr(usage, field.name) + getattr(batch_usage, field.name)
                )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
