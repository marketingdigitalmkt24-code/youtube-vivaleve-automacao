import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from generate_slideshow import fit_slide_content, build_narration
from publish_youtube_private import build_seo_title, build_seo_tags, validate_spoken_keyword


class VideoSlideLayoutTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (1080, 1920))
        self.draw = ImageDraw.Draw(self.image)

    def test_recipe_title_keyword_is_spoken_at_the_start(self):
        recipe = {"title": "Overnight Oats com Banana"}
        narration = build_narration(recipe)
        self.assertTrue(narration.startswith("Overnight Oats com Banana."))
        self.assertIn("e-book", narration)

    def test_spoken_title_drops_health_promises(self):
        from generate_slideshow import public_recipe_title
        self.assertEqual(public_recipe_title("Overnight Oats Emagrecedor"), "Overnight Oats")
        self.assertEqual(public_recipe_title("Sopa Cremosa de Brócolis"), "Sopa Cremosa de Brócolis")

    def test_vivaleve_seo_uses_recipe_specific_title_and_tags(self):
        metadata = {
            "title": "Sopa Cremosa de Brócolis",
            "primary_keyword": "Sopa Cremosa de Brócolis",
            "ingredients": ["brócolis", "batata", "cebola"],
        }
        title = build_seo_title(metadata)
        tags = build_seo_tags(metadata)
        self.assertTrue(title.startswith("Sopa Cremosa de Brócolis"))
        self.assertLessEqual(len(title), 100)
        self.assertIn("Sopa Cremosa de Brócolis", tags)
        self.assertIn("brócolis", tags)
        self.assertNotIn("salada de legumes", [tag.lower() for tag in tags])
        self.assertNotIn("legumes grelhados", [tag.lower() for tag in tags])

    def test_upload_requires_recipe_keyword_in_synchronized_subtitles(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "recipe.mp4"
            subtitles = video.with_suffix(".srt")
            subtitles.write_text("1\n00:00:00,000 --> 00:00:03,000\nSopa Cremosa de Brócolis.\n", encoding="utf-8")
            metadata = {"primary_keyword": "Sopa Cremosa de Brócolis", "spoken_keyword": "Sopa Cremosa de Brócolis"}
            validate_spoken_keyword(video, metadata)
            with self.assertRaisesRegex(RuntimeError, "não aparece na legenda"):
                validate_spoken_keyword(video, {"primary_keyword": "receita de peixe", "spoken_keyword": "receita de peixe"})

    def test_short_content_keeps_standard_typography(self):
        layout = fit_slide_content(self.draw, "Receita do dia", ["Uma receita simples e saborosa."], 850)

        self.assertEqual(layout["heading_font"].size, 62)
        self.assertEqual(layout["body_font"].size, 39)
        self.assertLessEqual(layout["content_height"], 1250)

    def test_long_content_shrinks_to_fit_safe_area(self):
        body = ["Ingredientes e preparo detalhado " * 6 for _ in range(3)]
        layout = fit_slide_content(self.draw, "Como preparar uma receita com várias etapas", body, 850)

        self.assertLess(layout["body_font"].size, 39)
        self.assertLessEqual(layout["content_height"], 1250)
        self.assertEqual(len(layout["prepared"]), len(body))

    def test_extreme_content_is_rejected_instead_of_overlapping_footer(self):
        body = ["Instruções muito extensas " * 100 for _ in range(12)]

        with self.assertRaisesRegex(ValueError, "split the content into more slides"):
            fit_slide_content(self.draw, "Receita", body, 850)


if __name__ == "__main__":
    unittest.main()
