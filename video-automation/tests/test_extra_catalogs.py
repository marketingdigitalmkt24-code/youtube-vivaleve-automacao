import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
from generate_slideshow import load_recipes, select_recipe_for_slot


def _recipe(rid, n, title, ebook=None):
    item = {"id": rid, "title": title, "ingredients": ["a", "b"], "preparation": "Misture e sirva.",
            "time_and_calories": "5 min", "recipe_source_page": 3}
    if ebook:
        item.update({"ebook": ebook, "ebook_number": n})
    else:
        item["global_position"] = n
    return item


class ExtraCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.base = root / "recipes.json"
        self.base.write_text(json.dumps({"recipes": [_recipe(f"vl-{i}", i, f"Base {i}") for i in range(1, 8)]}))
        self.extra = root / "extra"

    def tearDown(self):
        self.tmp.cleanup()

    def test_without_extras_rotation_is_unchanged(self):
        recipes = load_recipes(self.base, self.extra)
        self.assertEqual([r["id"] for r in recipes], [f"vl-{i}" for i in range(1, 8)])

    def test_extras_join_one_stable_mixed_rotation(self):
        self.extra.mkdir()
        (self.extra / "sucos.json").write_text(json.dumps({"recipes": [
            _recipe(f"suc-{i:03d}", i, f"Suco {i}", "sucos-naturais") for i in range(1, 20)]}))
        (self.extra / "colecao.json").write_text(json.dumps({"recipes": [
            _recipe(f"col-{i:04d}", i, f"Prato {i}", "colecao-1000-receitas") for i in range(1, 40)]}))
        first = load_recipes(self.base, self.extra)
        second = load_recipes(self.base, self.extra)
        self.assertEqual(len(first), 7 + 19 + 39)
        self.assertEqual([r["id"] for r in first], [r["id"] for r in second])
        # mixed: the first 12 positions are not all from one source
        prefixes = {r["id"].split("-")[0] for r in first[:12]}
        self.assertGreater(len(prefixes), 1)
        day = [select_recipe_for_slot(first, date(2026, 12, 2), s)["id"] for s in range(1, 7)]
        self.assertEqual(len(set(day)), 6)

    def test_duplicate_ids_across_catalogs_fail(self):
        self.extra.mkdir()
        (self.extra / "x.json").write_text(json.dumps({"recipes": [_recipe("vl-1", 1, "Dup", "x")]}))
        with self.assertRaises(ValueError):
            load_recipes(self.base, self.extra)


if __name__ == "__main__":
    unittest.main()
