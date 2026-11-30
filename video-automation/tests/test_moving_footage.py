import sys
import unittest
from pathlib import Path

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from video_clips import (_license_code, _relevance, _distinct_preparation_actions, _normalize_search_text,
                         _is_suspicious_overlay_text, is_youtube_compatible_license)
from internet_archive_clips import license_code as ia_license_code
from generate_slideshow import _srt_timestamp, _restore_boundary_punctuation


class MovingFootageTests(unittest.TestCase):
    def test_accepts_only_adaptation_friendly_licenses(self):
        self.assertEqual(_license_code("CC0 1.0"), "cc0")
        self.assertEqual(_license_code("Public domain"), "pdm")
        self.assertEqual(ia_license_code("http://creativecommons.org/licenses/publicdomain/"), "pdm")
        self.assertEqual(ia_license_code("https://creativecommons.org/publicdomain/zero/1.0/"), "cc0")
        self.assertEqual(_license_code("CC BY 4.0"), "by")
        self.assertEqual(_license_code("CC BY-SA 4.0"), "by-sa")
        self.assertFalse(is_youtube_compatible_license("by-sa"))
        self.assertTrue(is_youtube_compatible_license("cc0"))
        self.assertTrue(is_youtube_compatible_license("pdm"))
        self.assertTrue(is_youtube_compatible_license("by"))
        self.assertEqual(_license_code("CC BY-NC 4.0"), "")
        self.assertEqual(_license_code("CC BY-ND 4.0"), "")
        self.assertEqual(_license_code("All rights reserved"), "")

    def test_portuguese_accents_are_normalized_for_ingredient_search(self):
        self.assertEqual(_normalize_search_text("azeite balsâmico e maçã"), "azeite balsamico e maca")

    def test_ocr_allows_recipe_captions_but_rejects_branding_signatures(self):
        self.assertFalse(_is_suspicious_overlay_text("Chop the onion and add carrots"))
        self.assertFalse(_is_suspicious_overlay_text("Cook for 10 minutes"))
        self.assertFalse(_is_suspicious_overlay_text("Fresh tomato soup"))
        self.assertTrue(_is_suspicious_overlay_text("https://example.com/recipe"))
        self.assertTrue(_is_suspicious_overlay_text("@foodchannel"))
        self.assertTrue(_is_suspicious_overlay_text("Subscribe for more recipes"))
        self.assertTrue(_is_suspicious_overlay_text("Watch on YouTube"))
        self.assertTrue(_is_suspicious_overlay_text("USDA Department of Agriculture"))
        self.assertTrue(_is_suspicious_overlay_text("Roasted Carrot Fries with Yogurt"))
        self.assertTrue(_is_suspicious_overlay_text("Team Nutrition CACFP"))
        self.assertTrue(_is_suspicious_overlay_text("Gastronomic"))
        self.assertFalse(_is_suspicious_overlay_text("How to cut a carrot"))
        self.assertFalse(_is_suspicious_overlay_text("Add carrots and simmer for 10 minutes"))

    def test_relevance_prefers_recipe_related_video_titles(self):
        words = ["broccoli"]
        self.assertGreater(_relevance("File:Broccoli soup cooking.webm", words)[0],
                           _relevance("File:Traditional wooden vessel.webm", words)[0])
        self.assertEqual(_relevance("File:Chicken potato soup.webm", words)[0], 0)
        # Supporting ingredients alone must not validate footage for a different dish.
        score, matched, actions = _relevance(
            "File:Baked carrots cooking.webm", ["lentil", "carrot", "celery"], "lentil")
        self.assertEqual(score, 0)
        self.assertIn("carrot", matched)
        self.assertEqual(actions, [])
        score, matched, actions = _relevance(
            "File:Lentil soup simmering and stirring.webm",
            ["lentil", "carrot", "celery"], "lentil")
        self.assertGreater(score, 0)
        self.assertIn("lentil", matched)
        self.assertTrue(actions)
        score, matched, actions = _relevance("File:How to cut a carrot.webm", ["carrot"])
        self.assertGreater(score, 0)
        self.assertIn("carrot", matched)
        self.assertIn("cut", actions)
        score, matched, actions = _relevance(
            "File:Chopped onion and peeled carrot.webm", ["onion", "carrot"])
        self.assertGreater(score, 0)
        self.assertIn("chopped", actions)
        self.assertIn("peeled", actions)
        self.assertEqual(_relevance("File:Animating Pepper and Carrot with Librem laptop.webm", ["carrot"])[0], 0)
        score, matched, actions = _relevance("A woman cuts and cooks vegetables on her electric stove", ["vegetables", "lentil"])
        self.assertGreater(score, 0)
        self.assertIn("vegetables", matched)
        self.assertIn("cooks", actions)

    def test_supporting_recipe_ingredients_can_supply_preparation_clips(self):
        # A lentil-soup video may use a licensed onion-preparation clip after
        # at least one lentil anchor clip has been selected.
        score, matched, actions = _relevance(
            "File:Chopped onion and peeled carrot.webm",
            ["lentil", "carrot", "celery", "onion"])
        self.assertGreater(score, 0)
        self.assertIn("onion", matched)
        self.assertIn("carrot", matched)
        self.assertIn("chopped", actions)
        self.assertIn("peeled", actions)

    def test_multiple_shots_of_same_ingredient_require_distinct_actions(self):
        # Cutting and then cooking carrots are both valid shots for a recipe
        # containing carrots; repeating the same action adds no new visual beat.
        self.assertEqual(
            _distinct_preparation_actions(["cut", "baked"], {"cut"}),
            ["baked"],
        )
        self.assertEqual(
            _distinct_preparation_actions(["baked", "roasted"], {"baked", "roasted"}),
            [],
        )

    def test_word_boundaries_keep_original_punctuation(self):
        boundaries = [{"text": "Olá", "start": 0.0}, {"text": "mundo", "start": 0.3}]
        result = _restore_boundary_punctuation("Olá, mundo!", boundaries)
        self.assertEqual([item["text"] for item in result], ["Olá,", "mundo!"])

    def test_srt_timestamp_formats_milliseconds(self):
        self.assertEqual(_srt_timestamp(0), "00:00:00,000")
        self.assertEqual(_srt_timestamp(65.432), "00:01:05,432")
        self.assertEqual(_srt_timestamp(3661.007), "01:01:01,007")


if __name__ == "__main__":
    unittest.main()
