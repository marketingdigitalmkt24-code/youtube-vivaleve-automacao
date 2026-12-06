import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from generate_slideshow import order_clips_for_short, short_style
from sales_copy import lightning_narration

RECIPE = {"title": "Smoothie Bowl de Açaí", "time_and_calories": "10 min • ≈ 300 kcal"}


class LightningShortTests(unittest.TestCase):
    def test_style_is_lightning_by_default(self):
        self.assertEqual(short_style(), "relampago")

    def test_narration_is_short_and_platform_specific(self):
        yt = lightning_narration(RECIPE)
        fb = lightning_narration(RECIPE, "facebook")
        self.assertTrue(yt.startswith("Smoothie Bowl de Açaí!"))
        self.assertLessEqual(len(yt.split()), 20)  # ~7–10 s de fala
        self.assertIn("link no nosso canal", yt)
        self.assertIn("link na descrição", fb)
        self.assertIn("Pronto em 10 minutos", yt)

    def test_finished_dish_comes_last(self):
        clips = ["a.mp4", "b.mp4", "c.mp4"]
        credits = [{"title": "Pixabay video: acai, bowl, breakfast, served"},
                   {"title": "Pixabay video: blender, cutting, banana"},
                   {"title": "Pixabay video: pouring, kitchen"}]
        ordered, ordered_credits = order_clips_for_short(clips, credits)
        self.assertEqual(ordered[-1], "a.mp4")
        self.assertEqual(len(ordered_credits), 3)


if __name__ == "__main__":
    unittest.main()
