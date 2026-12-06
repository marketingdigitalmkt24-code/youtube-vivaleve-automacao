import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from sales_copy import horizontal_narration, prep_minutes, selling_points, short_narration
from video_clips import dish_focus_terms, recipe_search_terms

RECIPE = {"title": "Panqueca de aveia recheada com tomate e batata-doce", "ebook": "colecao-1000-receitas",
          "time_and_calories": "15 min • ≈ 260 kcal por porção",
          "ingredients": ["3 colheres (sopa) de aveia", "1 ovo", "½ tomate picado", "2 colheres de batata-doce"]}


class FootageFocusTests(unittest.TestCase):
    def test_dish_comes_before_secondary_ingredients(self):
        self.assertEqual(dish_focus_terms(RECIPE), ["pancake", "oats"])
        self.assertEqual(recipe_search_terms(RECIPE)[1], "oats")
        beef = {"title": "Patinho moído refogado com pimentão e tomate",
                "ingredients": ["150 g de patinho moído", "1 tomate", "½ cebola"]}
        self.assertEqual(recipe_search_terms(beef)[1], "beef")

    def test_tomato_is_never_anchor_when_dish_is_known(self):
        omelete = {"title": "Omelete com tomate e espinafre", "ingredients": ["2 ovos", "1 tomate", "espinafre"]}
        self.assertNotEqual(recipe_search_terms(omelete)[1], "tomato")


class SalesCopyTests(unittest.TestCase):
    def test_horizontal_narration_sells_without_revealing_recipe(self):
        text = horizontal_narration(RECIPE, "Uma receita que todo mundo quer repetir.")
        self.assertTrue(text.startswith(RECIPE["title"]))
        self.assertIn("15 minutos", text)
        self.assertIn("mil receitas", text)
        self.assertIn("link da descrição", text)
        for secret in ("aveia,", "ovo", "colheres", "batata-doce,"):
            self.assertNotIn(secret, text.lower().replace(RECIPE["title"].lower(), ""))

    def test_short_narration_points_to_channel(self):
        text = short_narration({**RECIPE, "ebook": "sucos-naturais"}, "Olha como fica perfeito!")
        self.assertIn("152 receitas e um plano de 4 semanas", text)
        self.assertIn("Visite o nosso canal VivaLeve e acesse o link do site", text)

    def test_selling_points_and_time(self):
        self.assertEqual(prep_minutes("10 min • 1 copo"), 10)
        self.assertIsNone(prep_minutes("sem tempo"))
        points = selling_points({"source_ebook": "colecao-1000-receitas", "time_and_calories": "10 min"})
        self.assertIn("✅ Pronta em cerca de 10 minutos", points)
        self.assertTrue(any("1.000 receitas" in p for p in points))
        joined = " ".join(points).lower()
        for banned in ("emagrec", "detox", "queima", "gordura"):
            self.assertNotIn(banned, joined)


if __name__ == "__main__":
    unittest.main()
