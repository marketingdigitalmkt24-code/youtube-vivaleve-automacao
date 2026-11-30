import sys
import unittest
from datetime import date
from pathlib import Path

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from generate_slideshow import select_recipe_for_slot


class RecipeRotationTests(unittest.TestCase):
    def setUp(self):
        self.recipes = [{"id": f"recipe-{i}", "global_position": i} for i in range(1, 72)]

    def test_selection_is_deterministic(self):
        day = date(2026, 11, 29)
        self.assertEqual(
            select_recipe_for_slot(self.recipes, day, 2),
            select_recipe_for_slot(self.recipes, day, 2),
        )

    def test_six_slots_select_six_distinct_recipes(self):
        day = date(2026, 11, 29)
        selected = [select_recipe_for_slot(self.recipes, day, slot)["id"] for slot in (1, 2, 3, 4, 5, 6)]
        self.assertEqual(len(set(selected)), 6)

    def test_rotation_continues_across_new_year(self):
        before = date(2026, 12, 31)
        after = date(2027, 1, 1)
        last_slot = select_recipe_for_slot(self.recipes, before, 6)
        first_slot = select_recipe_for_slot(self.recipes, after, 1)
        self.assertNotEqual(last_slot["id"], first_slot["id"])

    def test_rejects_invalid_slot_and_empty_catalog(self):
        with self.assertRaises(ValueError):
            select_recipe_for_slot(self.recipes, date(2026, 11, 29), 7)
        with self.assertRaises(ValueError):
            select_recipe_for_slot([], date(2026, 11, 29), 1)


if __name__ == "__main__":
    unittest.main()
