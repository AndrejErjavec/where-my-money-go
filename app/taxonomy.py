from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

REVIEW_CATEGORY = "Unknown"


@dataclass(frozen=True)
class CategoryDefinition:
    name: str
    description: str
    examples: tuple[str, ...] = ()

    def as_prompt_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "examples": list(self.examples),
        }


@dataclass(frozen=True)
class CategoryDraft:
    definition: CategoryDefinition
    category_id: str | None = None


@dataclass(frozen=True)
class StoredCategory:
    id: str
    definition: CategoryDefinition


@dataclass(frozen=True)
class TaxonomySnapshot:
    id: str
    taxonomy_id: str
    revision: int
    fingerprint: str
    categories: tuple[StoredCategory, ...]


@dataclass(frozen=True)
class ClassifierVersion:
    model: str
    prompt_version: str
    normalization_version: int = 1

    def __post_init__(self) -> None:
        if not self.model.strip() or not self.prompt_version.strip():
            raise ValueError("Classifier model and prompt version are required.")
        if self.normalization_version < 1:
            raise ValueError("Normalization version must be positive.")


@dataclass(frozen=True)
class CachedSuggestion:
    id: str
    category_id: str
    category_name: str


class TaxonomyConflict(ValueError):
    """A taxonomy was updated after the caller read its revision."""


DEFAULT_CATEGORIES = [
    CategoryDefinition(
        "Bank fees",
        "Bank charges, account fees, payment fees, and administrative charges.",
        ("NADOMESTILO", "bank fee"),
    ),
    CategoryDefinition(
        "Books / services",
        "Books, professional services, and paid non-digital services.",
        ("bookshop", "service"),
    ),
    CategoryDefinition(
        "Cafés / bars",
        "Coffee shops, bars, and drinks outside a restaurant meal.",
        ("cafe", "bar", "kava"),
    ),
    CategoryDefinition(
        "Car / fuel",
        "Fuel, vehicle servicing, repairs, insurance, and other car ownership costs.",
        ("Petrol", "fuel", "car wash"),
    ),
    CategoryDefinition(
        "Cash withdrawals", "ATM or cash withdrawal transactions.", ("cash withdrawal", "ATM")
    ),
    CategoryDefinition(
        "Clothing / shoes", "Clothing, footwear, and fashion accessories.", ("clothing", "shoes")
    ),
    CategoryDefinition(
        "Education",
        "Courses, schools, tuition, books for study, and educational services.",
        ("course", "school", "tuition"),
    ),
    CategoryDefinition(
        "Entertainment",
        "Cinema, concerts, games, hobbies, and leisure activities.",
        ("cinema", "concert", "game"),
    ),
    CategoryDefinition(
        "Food / snacks",
        "Takeaway food, food delivery, quick meals, and snacks that are not groceries or full restaurant meals.",
        ("Wolt", "snack", "takeaway"),
    ),
    CategoryDefinition(
        "Gifts / events",
        "Gifts, celebrations, event tickets, and event-related spending.",
        ("gift", "birthday", "event"),
    ),
    CategoryDefinition(
        "Gifts / interest",
        "Interest paid or received, and gift-related transactions when the description does not indicate an event.",
        ("interest", "obresti", "gift"),
    ),
    CategoryDefinition(
        "Groceries",
        "Supermarkets and food bought for preparation at home.",
        ("SPAR", "Lidl", "Hofer"),
    ),
    CategoryDefinition(
        "Health / personal care",
        "Pharmacies, medical care, dental care, cosmetics, and personal care.",
        ("pharmacy", "clinic", "dentist"),
    ),
    CategoryDefinition(
        "Home / hardware",
        "Home furnishings, repairs, tools, DIY, and hardware stores.",
        ("hardware", "tools", "furniture"),
    ),
    CategoryDefinition(
        "Housing",
        "Rent, utilities, property costs, and household bills.",
        ("rent", "electricity", "water"),
    ),
    CategoryDefinition(
        "Income",
        "Salary, refunds, interest income, and other incoming income.",
        ("PLAČA", "salary", "refund"),
    ),
    CategoryDefinition(
        "Investments / crypto",
        "Securities, investment platforms, cryptocurrencies, and related transfers.",
        ("crypto", "broker", "investment"),
    ),
    CategoryDefinition(
        "Lottery / gambling",
        "Lottery, betting, casinos, and gambling services.",
        ("lottery", "bet", "casino"),
    ),
    CategoryDefinition(
        "Phone / internet",
        "Mobile phone, internet, and telecommunications bills.",
        ("phone", "mobile", "internet"),
    ),
    CategoryDefinition(
        "Reimbursements / refunds",
        "Refunds, expense reimbursements, and returned payments.",
        ("refund", "reimbursement"),
    ),
    CategoryDefinition(
        "Restaurants", "Sit-down restaurants and full restaurant meals.", ("restaurant", "bistro")
    ),
    CategoryDefinition(
        "Shopping (unspecified)",
        "Retail purchases that do not fit a more specific shopping category.",
        ("store", "shop"),
    ),
    CategoryDefinition(
        "Sport / outdoor",
        "Sports, gyms, outdoor activities, clubs, and related equipment.",
        ("fitness", "gym", "sport"),
    ),
    CategoryDefinition(
        "Subscriptions / digital",
        "Recurring subscriptions, streaming, software, and digital services.",
        ("subscription", "streaming", "software"),
    ),
    CategoryDefinition(
        "Technology",
        "Computers, electronics, devices, and technology purchases or repairs.",
        ("Amazon", "electronics", "computer"),
    ),
    CategoryDefinition(
        "Transfers",
        "Transfers between accounts or person-to-person transfers.",
        ("internal transfer", "nakazilo"),
    ),
    CategoryDefinition(
        "Transport / parking",
        "Public transport, taxis, ride-hailing, parking, and travel tickets.",
        ("parking", "taxi", "bus"),
    ),
    CategoryDefinition(
        REVIEW_CATEGORY,
        "Use when the description is ambiguous or no other category is adequately supported.",
        ("unclear personal name", "unknown abbreviation"),
    ),
]


def normalize_categories(
    values: Sequence[str | Mapping[str, Any] | CategoryDefinition],
) -> list[CategoryDefinition]:
    categories: list[CategoryDefinition] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, CategoryDefinition):
            category = value
        elif isinstance(value, str):
            category = CategoryDefinition(value, f"Transactions that belong in {value}.")
        elif isinstance(value, Mapping):
            name = value.get("name", "")
            description = value.get("description", "")
            examples = value.get("examples", [])
            if not isinstance(name, str) or not isinstance(description, str):
                raise ValueError("Each category needs string name and description fields.")
            if not isinstance(examples, list) or not all(
                isinstance(item, str) for item in examples
            ):
                raise ValueError("Category examples must be a list of strings.")
            category = CategoryDefinition(name, description, tuple(examples))
        else:
            raise ValueError("Categories must be strings or definition objects.")

        name = category.name.strip()
        description = category.description.strip()
        examples = tuple(dict.fromkeys(item.strip() for item in category.examples if item.strip()))
        key = name.casefold()
        if not name or not description or key in seen:
            if key in seen:
                continue
            raise ValueError("Every category needs a non-empty name and description.")
        if len(name) > 80 or len(description) > 500 or len(examples) > 20:
            raise ValueError("A category name, description, or example list is too large.")
        seen.add(key)
        categories.append(CategoryDefinition(name, description, examples))

    if REVIEW_CATEGORY.casefold() not in seen:
        categories.append(
            CategoryDefinition(
                REVIEW_CATEGORY,
                "Use when the description is ambiguous or no other category is adequately supported.",
                ("unclear personal name", "unknown abbreviation"),
            )
        )
    if len(categories) < 3:
        raise ValueError("Provide at least two categories in addition to Unknown.")
    if len(categories) > 50:
        raise ValueError("At most 50 categories are supported.")
    return categories


def taxonomy_fingerprint(categories: Sequence[CategoryDefinition]) -> str:
    canonical = json.dumps(
        [category.as_prompt_dict() for category in categories],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(("taxonomy-v1\n" + canonical).encode("utf-8")).hexdigest()
