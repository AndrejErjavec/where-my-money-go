"""Disposable real-API browser fixture; never uses configured financial databases."""

import atexit
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from app.categorizer import PROMPT_VERSION, CategorizationError, TokenUsage
from app.taxonomy import CategoryDefinition, ClassifierVersion


class BrowserProvider:
    classifier = ClassifierVersion("synthetic-browser-model", PROMPT_VERSION)

    def __init__(self) -> None:
        self.calls = 0

    def classify_batch(
        self,
        descriptions: Sequence[str],
        categories: Sequence[CategoryDefinition],
        usage: TokenUsage,
    ) -> Mapping[str, str]:
        self.calls += 1
        usage.api_calls += 1
        if self.calls == 1:
            raise CategorizationError("Synthetic first-attempt failure")
        usage.input_tokens += 10
        usage.output_tokens += 5
        return {description: categories[0].name for description in descriptions}


def create_app():
    # This fixture owns its lifetime and cannot be pointed at an existing database.
    directory = tempfile.TemporaryDirectory(prefix="ledger-browser-")
    atexit.register(directory.cleanup)
    path = Path(directory.name) / "synthetic.sqlite3"
    os.environ["CACHE_DB_PATH"] = str(path)
    os.environ["OPENAI_BASE_URL"] = "http://127.0.0.1:9/v1"
    os.environ["OPENAI_API_KEY"] = "synthetic-placeholder"
    for name in (
        "OPENAI_INPUT_PRICE_PER_MILLION",
        "OPENAI_CACHED_INPUT_PRICE_PER_MILLION",
        "OPENAI_CACHE_WRITE_PRICE_PER_MILLION",
        "OPENAI_OUTPUT_PRICE_PER_MILLION",
    ):
        os.environ.pop(name, None)
    from app.ledger_api import get_ledger_service
    from app.ledger_service import LedgerService
    from app.main import app
    from app.tag_store import TagStore

    service = LedgerService(TagStore(path), BrowserProvider())
    app.dependency_overrides[get_ledger_service] = lambda: service
    return app
