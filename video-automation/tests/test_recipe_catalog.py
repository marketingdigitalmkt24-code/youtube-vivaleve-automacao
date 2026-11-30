import json
import unittest
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "data" / "recipes.json"


class RecipeCatalogIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CATALOG.is_file():
            raise unittest.SkipTest("Catálogo completo é privado; validado no workflow com checkout temporário.")
        cls.data = json.loads(CATALOG.read_text(encoding="utf-8"))
        cls.recipes = cls.data["recipes"]

    def test_catalog_has_71_recipes_and_eight_chapters(self):
        self.assertEqual(len(self.recipes), 71)
        self.assertEqual(len(self.data["chapters"]), 8)

    def test_chapter_counts_match_catalog(self):
        for chapter in self.data["chapters"]:
            actual = sum(1 for recipe in self.recipes if recipe["chapter"] == chapter["number"])
            self.assertEqual(actual, chapter["recipe_count"], chapter["title"])

    def test_all_recipe_details_have_required_source_fields(self):
        for recipe in self.recipes:
            with self.subTest(recipe=recipe.get("id")):
                self.assertTrue(recipe.get("title"))
                self.assertTrue(recipe.get("ingredients"))
                self.assertTrue(recipe.get("preparation"))
                self.assertGreaterEqual(recipe.get("recipe_source_page", 0), 1)
                self.assertLessEqual(recipe.get("recipe_source_page", 999), self.data["source"]["pages"])
                self.assertIn(
                    recipe.get("status"),
                    ("details_transcribed_pending_editorial_review", "approved"),
                )

    def test_editorial_approval_requires_a_complete_review_record(self):
        for recipe in self.recipes:
            with self.subTest(recipe=recipe.get("id")):
                if recipe.get("status") != "approved":
                    continue
                review = recipe.get("editorial_review")
                self.assertIsInstance(review, dict)
                self.assertTrue(review.get("reviewer"))
                self.assertRegex(review.get("reviewed_at", ""), r"^\d{4}-\d{2}-\d{2}$")
                self.assertIs(review.get("source_page_verified"), True)
                self.assertIs(review.get("ingredients_verified"), True)
                self.assertIs(review.get("preparation_verified"), True)

    def test_duplicate_lentil_soup_records_keep_chapter_specific_source_pages(self):
        chapter_four = next(r for r in self.recipes if r["id"] == "vl-c04-r04")
        chapter_six = next(r for r in self.recipes if r["id"] == "vl-c06-r03")

        self.assertEqual(chapter_four["recipe_source_page"], 23)
        self.assertEqual(chapter_six["recipe_source_page"], 35)
        self.assertIn("1.5L caldo de legumes", chapter_four["ingredients"])
        self.assertIn("até a lentilha ficar macia", chapter_four["preparation"])
        self.assertIn("1.5L caldo", chapter_six["ingredients"])
        self.assertNotIn("até a lentilha ficar macia", chapter_six["preparation"])

    def test_recipe_ids_and_positions_are_unique(self):
        ids = [recipe["id"] for recipe in self.recipes]
        positions = [recipe["global_position"] for recipe in self.recipes]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(positions), len(set(positions)))
        self.assertEqual(sorted(positions), list(range(1, 72)))


if __name__ == "__main__":
    unittest.main()
