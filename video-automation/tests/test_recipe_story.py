import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from pixabay_clips import matches_recipe
from recipe_story import assemble, extra_ingredients, openverse_tags


class RecipeStoryTests(unittest.TestCase):
    def test_extra_ingredients_skip_the_anchor(self):
        self.assertEqual(extra_ingredients(["egg", "lettuce", "tomato", "onion"], "eggs"), ["lettuce", "tomato"])

    def test_assemble_interleaves_and_ends_on_dish(self):
        clips, credits = assemble(["a", "b", "c"], [{"u": 1}, {"u": 2}, {"u": 3}],
                                  ["x"], "dish", [{"u": "x"}, {"u": "dish"}])
        self.assertEqual(clips, ["a", "x", "b", "c", "dish"])
        self.assertEqual(credits[-1], {"u": "dish"})
        self.assertEqual(len(clips), len(credits))

    def test_assemble_without_dish(self):
        clips, credits = assemble(["a", "b"], [{}, {}], ["x", "y"], None, [{"x": 1}, {"y": 1}])
        self.assertEqual(clips, ["a", "x", "b", "y"])
        self.assertEqual(len(credits), 4)

    def test_openverse_result_goes_through_recipe_filter(self):
        ok = {"title": "Egg salad on a plate", "tags": [{"name": "food"}, {"name": "eggs"}]}
        bad = {"title": "Egg salad with ham", "tags": [{"name": "food"}]}
        tokens = {"eggs", "lettuce", "tomato"}
        dishes = {"salad", "eggs"}
        self.assertTrue(matches_recipe({"tags": ",".join(openverse_tags(ok))}, "eggs", dishes, tokens))
        self.assertFalse(matches_recipe({"tags": ",".join(openverse_tags(bad))}, "eggs", dishes, tokens))


if __name__ == "__main__":
    unittest.main()
