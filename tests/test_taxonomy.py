import unittest

from app.main import default_categories
from app.taxonomy import REVIEW_CATEGORY


class TaxonomyTests(unittest.TestCase):
    def test_default_categories_match_the_requested_list(self):
        names = [category.name for category in default_categories()]
        self.assertEqual(
            names,
            [
                "Bank fees",
                "Books / services",
                "Cafés / bars",
                "Car / fuel",
                "Cash withdrawals",
                "Clothing / shoes",
                "Education",
                "Entertainment",
                "Food / snacks",
                "Gifts / events",
                "Gifts / interest",
                "Groceries",
                "Health / personal care",
                "Home / hardware",
                "Housing",
                "Income",
                "Investments / crypto",
                "Lottery / gambling",
                "Phone / internet",
                "Reimbursements / refunds",
                "Restaurants",
                "Shopping (unspecified)",
                "Sport / outdoor",
                "Subscriptions / digital",
                "Technology",
                "Transfers",
                "Transport / parking",
                "Unknown",
            ],
        )
        self.assertEqual(REVIEW_CATEGORY, "Unknown")


if __name__ == "__main__":
    unittest.main()
