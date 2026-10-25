import json
import unittest
from decimal import Decimal
from types import SimpleNamespace

from app.categorizer import CategorizationError, OpenAICategorizer, TokenUsage
from app.taxonomy import CategoryDefinition


class FakeResponses:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        supplied = json.loads(kwargs["input"])["items"]
        result = {"items": [{"id": item["id"], "category": "Food"} for item in supplied]}
        usage = SimpleNamespace(
            input_tokens=100,
            input_tokens_details=SimpleNamespace(cached_tokens=20, cache_write_tokens=10),
            output_tokens=40,
            output_tokens_details=SimpleNamespace(reasoning_tokens=5),
            total_tokens=140,
        )
        return SimpleNamespace(output_text=json.dumps(result), usage=usage)


class CategorizerTests(unittest.TestCase):
    def test_incomplete_response_is_rejected_even_with_valid_partial_output(self):
        output = json.dumps({"items": [{"id": "0", "category": "Food"}]})
        responses = SimpleNamespace(
            create=lambda **_: SimpleNamespace(output_text=output, status="incomplete")
        )
        categorizer = OpenAICategorizer(
            client=SimpleNamespace(responses=responses), model="synthetic-model"
        )
        with self.assertRaises(CategorizationError):
            categorizer.categorize_batch(
                ["SHOP"],
                [CategoryDefinition("Food", "Food"), CategoryDefinition("Travel", "Travel")],
                TokenUsage(),
            )

    def test_invalid_response_shapes_are_rejected_safely(self):
        definitions = [CategoryDefinition("Food", "Food"), CategoryDefinition("Travel", "Travel")]
        for payload in (
            [],
            {},
            {"items": None},
            {"items": [None]},
            {"items": [{"id": [], "category": "Food"}]},
            {"items": [{"id": "0", "category": "Food", "extra": True}]},
            {"items": [{"id": "0", "category": "Invented"}]},
            {"items": [{"id": "0", "category": "Food"}, {"id": "0", "category": "Food"}]},
        ):
            with self.subTest(payload=payload):
                responses = SimpleNamespace(
                    create=lambda **_: SimpleNamespace(output_text=json.dumps(payload))
                )
                categorizer = OpenAICategorizer(
                    client=SimpleNamespace(responses=responses), model="synthetic-model"
                )
                with self.assertRaises(CategorizationError):
                    categorizer.categorize_batch(["SHOP"], definitions, TokenUsage())

    def test_ai_boundary_contains_only_id_and_namen(self):
        responses = FakeResponses()
        client = SimpleNamespace(responses=responses)
        categorizer = OpenAICategorizer(client=client, model="test-model")

        result = categorizer.categorize(["SPAR", "SPAR", "KAVA"], ["Food", "Other"])

        self.assertEqual(result, ["Food", "Food", "Food"])
        payload = json.loads(responses.calls[0]["input"])
        self.assertEqual(
            payload, {"items": [{"id": "0", "namen": "SPAR"}, {"id": "1", "namen": "KAVA"}]}
        )
        self.assertFalse(responses.calls[0]["store"])
        self.assertEqual(responses.calls[0]["reasoning"], {"effort": "low"})
        self.assertIn("Unknown", responses.calls[0]["instructions"])

    def test_usage_and_cost_are_aggregated(self):
        responses = FakeResponses()
        categorizer = OpenAICategorizer(
            client=SimpleNamespace(responses=responses), model="gpt-6-luna", batch_size=1
        )
        result = categorizer.categorize_with_usage(["SPAR", "KAVA"], ["Food", "Other"])

        self.assertEqual(result.usage.api_calls, 2)
        self.assertEqual(result.usage.total_tokens, 280)
        self.assertEqual(result.usage.reasoning_tokens, 10)
        self.assertEqual(result.estimated_cost_usd, Decimal("0.00005690"))


if __name__ == "__main__":
    unittest.main()
