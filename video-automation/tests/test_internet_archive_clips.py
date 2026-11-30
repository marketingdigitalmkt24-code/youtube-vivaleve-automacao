import sys
import unittest
from pathlib import Path

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from internet_archive_clips import license_code, _candidate_match, _video_files, _recipe_footage_compatible
from video_clips import _recipe_footage_compatible as commons_footage_compatible


class InternetArchiveFootageTests(unittest.TestCase):
    def test_accepts_only_allowed_commercial_derivative_licenses(self):
        self.assertEqual(license_code("https://creativecommons.org/licenses/by/4.0/"), "by")
        self.assertEqual(license_code("https://creativecommons.org/publicdomain/zero/1.0/"), "cc0")
        self.assertEqual(license_code("https://creativecommons.org/publicdomain/mark/1.0/"), "pdm")
        self.assertEqual(license_code("https://creativecommons.org/licenses/by-sa/4.0/"), "")
        self.assertEqual(license_code("https://creativecommons.org/licenses/by-nc/4.0/"), "")
        self.assertEqual(license_code("https://creativecommons.org/licenses/by-nd/4.0/"), "")
        self.assertEqual(license_code("All rights reserved"), "")

    def test_requires_anchor_and_real_preparation_action(self):
        ingredients = ["lentil", "carrot", "onion"]
        matched, actions = _candidate_match(
            "Lentil soup simmering", "A pot of lentils cooking", ingredients, "lentil"
        )
        self.assertIn("lentil", matched)
        self.assertTrue(set(actions) & {"simmering", "cooking"})
        matched, actions = _candidate_match(
            "Carrots being chopped", "Vegetable preparation", ingredients, "lentil"
        )
        self.assertIn("carrot", matched)
        self.assertEqual(actions, [])
        matched, actions = _candidate_match(
            "Lentil sprouting time lapse", "Growing seeds", ingredients, "lentil"
        )
        self.assertEqual(actions, [])


    def test_rejects_other_dishes_and_unlisted_animal_proteins(self):
        ingredients = ["carrot", "zucchini", "onion"]
        self.assertFalse(_recipe_footage_compatible(
            "Shaved Vegetable Salad", "Carrot and zucchini salad preparation",
            "Sopa Picante de Legumes", ingredients
        ))
        self.assertFalse(_recipe_footage_compatible(
            "Easy Pork Giniling", "Pork picadillo cooking with carrots",
            "Sopa Picante de Legumes", ingredients
        ))
        self.assertTrue(_recipe_footage_compatible(
            "Chopped carrots", "Preparing fresh carrots",
            "Sopa Picante de Legumes", ingredients
        ))
        self.assertFalse(commons_footage_compatible(
            "Baked Carrot Fries", "Carrot fries cooking", "soup", ingredients
        ))
        self.assertFalse(commons_footage_compatible(
            "Pork Giniling", "Pork cooking with carrot", "soup", ingredients
        ))

    def test_rejects_music_and_children_entertainment_as_recipe_footage(self):
        ingredients = ["tea", "cinnamon", "lemon"]
        title = "Alvin And The Chipmunks Sing Along Ragtime Cowboy Joe"
        matched, actions = _candidate_match(title, "A VHS music performance with scene cuts", ingredients, "tea", False)
        self.assertEqual(matched, [])
        self.assertFalse(_recipe_footage_compatible(
            title, "A VHS music performance with scene cuts",
            "Chá Verde com Canela e Limão", ingredients
        ))

    def test_accepts_tea_preparation_only_with_matching_ingredient_and_action(self):
        ingredients = ["tea", "cinnamon", "lemon"]
        matched, actions = _candidate_match(
            "Green tea steeping with cinnamon and lemon",
            "Pouring hot water into a cup", ingredients, "tea"
        )
        self.assertIn("tea", matched)
        self.assertTrue(set(actions) & {"steeping", "pouring"})
        self.assertTrue(_recipe_footage_compatible(
            "Green tea steeping with cinnamon and lemon",
            "Pouring hot water into a cup",
            "Chá Verde com Canela e Limão", ingredients
        ))

    def test_only_downloadable_video_files_with_safe_sizes(self):
        files = [
            {"name": "clip.mp4", "format": "MPEG4", "size": "500000", "source": "original"},
            {"name": "cover.jpg", "format": "JPEG", "size": "500000", "source": "original"},
            {"name": "huge.mp4", "format": "MPEG4", "size": "90000000", "source": "original"},
            {"name": "small.webm", "format": "WebM", "size": "1000", "source": "original"},
            {"name": "derived.mp4", "format": "MPEG4", "size": "500000", "source": "derivative"},
        ]
        self.assertEqual([item["name"] for item in _video_files(files)], ["clip.mp4"])


if __name__ == "__main__":
    unittest.main()
