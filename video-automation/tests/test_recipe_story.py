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


class HomonymTests(unittest.TestCase):
    """Reels de 14/12/2026 07:00: 'Torrada' (toast) virou foto de taça de champanhe (brinde)."""

    def test_champagne_toast_is_rejected_and_bread_toast_accepted(self):
        from pixabay_clips import recipe_dishes
        dishes = recipe_dishes({"title": "Torrada de ricota com cenoura e pepino"})
        tokens = {"toast", "carrot", "cucumber"}
        champagne = {"tags": "celebration, drink, alcohol, glass, party, beverage, champagne, cheers, toast"}
        glass = {"tags": "glass, cup, alcohol, drink, bar, a restaurant, toast"}
        bread = {"tags": "toast, bread, breakfast, food, slice"}
        self.assertFalse(matches_recipe(champagne, "toast", dishes, tokens))
        self.assertFalse(matches_recipe(glass, "toast", dishes, tokens))
        self.assertTrue(matches_recipe(bread, "toast", dishes, tokens))

    def test_teaspoon_is_not_tea(self):
        from video_clips import recipe_search_terms
        tokens = recipe_search_terms({"title": "Torrada de ricota", "ingredients": [
            "2 torradas", "1 colher de chá de gergelim", "1 col. (sopa) de ricota"]})[0]
        self.assertNotIn("tea", tokens)


class CompoundIngredientTests(unittest.TestCase):
    """15/12/2026 12:00: 'Marmita de Batata-Doce' mostrou batata frita (batata-doce virou só 'potato')."""

    RECIPE = {"title": "Marmita de Batata-Doce e Carne com Milho e Repolho Roxo",
              "ingredients": ["2 batatas-doces médias", "200 g de carne moída", "1/2 xícara de milho verde",
                              "1 xícara de repolho roxo fatiado", "sal"]}

    def test_sweet_potato_is_one_term(self):
        from video_clips import recipe_search_terms
        tokens, anchor, _, _ = recipe_search_terms(self.RECIPE)
        self.assertEqual(anchor, "sweet potato")
        self.assertIn("red cabbage", tokens)
        self.assertNotIn("potato", tokens)
        self.assertNotIn("xicara", tokens)

    def test_french_fries_are_rejected_for_sweet_potato(self):
        from pixabay_clips import recipe_dishes
        from video_clips import recipe_search_terms
        tokens, anchor, _, _ = recipe_search_terms(self.RECIPE)
        dishes = recipe_dishes(self.RECIPE)
        fries = {"tags": "French fry, potato, frying, frying pan, cooking, cooking oil, food, snack"}
        sweet_fries = {"tags": "sweet potato, french fries, frying, food"}
        peeling = {"tags": "sweet potatoes, peeling, kitchen, food, vegetable"}
        self.assertFalse(matches_recipe(fries, anchor, dishes, tokens))
        self.assertFalse(matches_recipe(sweet_fries, anchor, dishes, tokens))
        self.assertTrue(matches_recipe(peeling, anchor, dishes, tokens))


class BowlAnchorTests(unittest.TestCase):
    """15/12/2026: "Bowl mexicano" buscou "bowl" e trouxe tigela de latão com chave."""

    def test_bowl_is_never_the_anchor(self):
        from video_clips import recipe_search_terms
        recipe = {"title": "Bowl mexicano com cenoura ralada e brócolis",
                  "ingredients": ["1 xícara de arroz cozido", "feijão preto", "1 cenoura ralada", "brócolis"]}
        self.assertEqual(recipe_search_terms(recipe)[1], "carrot")
        acai = {"title": "Bowl de açaí com granola", "ingredients": ["polpa de açaí", "granola", "banana"]}
        self.assertEqual(recipe_search_terms(acai)[1], "acai")

    def test_object_photos_are_rejected(self):
        import pixabay_clips
        for tags in ("key, brass, bowl, vessel, semolina", "fitness, dumbbell, vegetables"):
            self.assertFalse(pixabay_clips.matches_recipe({"tags": tags}, "carrot", {"carrot", "broccoli", "rice"}))


class WorkshopImageTests(unittest.TestCase):
    """19/12/2026: Reels de suco de beterraba terminou numa foto com cara de serralheria."""

    def test_workshop_and_vintage_photos_are_rejected(self):
        for tags in ("beet, metal, workshop", "beetroot, vintage, illustration", "rice, harvesting, crops",
                     "juice, tools, steel"):
            self.assertFalse(matches_recipe({"tags": tags}, "beet", {"beet", "juice"}), tags)
        self.assertTrue(matches_recipe({"tags": "beetroot, beet, juice, glass"}, "beet", {"beet", "juice"}))

    def test_openverse_is_off_by_default(self):
        import os
        from unittest import mock
        import recipe_story
        with mock.patch.dict(os.environ, {"VIVALEVE_OPENVERSE_DISH": ""}), \
                mock.patch.object(recipe_story, "_openverse_dish") as openverse, \
                mock.patch.object(recipe_story, "_key", return_value=""):
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                recipe_story.recipe_story_extras({"title": "Suco de beterraba", "ingredients": ["beterraba"]},
                                                 tmp, ["beet"], "beet", "juice", [])
        openverse.assert_not_called()
