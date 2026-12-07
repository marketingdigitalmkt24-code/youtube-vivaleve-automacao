import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
import pixabay_clips
from pixabay_clips import find_pixabay_food_photos, find_pixabay_food_videos, matches_recipe
from video_clips import recipe_search_terms


class FakeResponse:
    def __init__(self, payload=None, content=b"", status=200):
        self.payload, self.content, self.status_code = payload, content, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, size):
        yield self.content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeSession:
    """Pixabay search returns one ginger photo, one unrelated dish; downloads return a JPEG."""

    def __init__(self, jpeg: bytes):
        self.jpeg = jpeg
        self.searches = []

    def get(self, url, params=None, headers=None, timeout=None, stream=False):
        if params is not None:
            self.searches.append(params)
            self.assert_key(params)
            return FakeResponse({"hits": [
                {"id": 1, "tags": "ginger, lemon, cutting, food", "largeImageURL": "https://cdn/1.jpg",
                 "pageURL": "https://pixabay.com/photos/ginger-1/", "user": "a", "likes": 10},
                {"id": 2, "tags": "pizza, cheese", "largeImageURL": "https://cdn/2.jpg",
                 "pageURL": "https://pixabay.com/photos/pizza-2/", "user": "b", "likes": 99},
                {"id": 3, "tags": "fresh gingers, root, cooking", "largeImageURL": "https://cdn/3.jpg",
                 "pageURL": "https://pixabay.com/photos/ginger-3/", "user": "c", "likes": 5},
            ]})
        return FakeResponse(content=self.jpeg)

    @staticmethod
    def assert_key(params):
        assert params["key"] == "test-key" and params["safesearch"] == "true"


class PixabayTests(unittest.TestCase):
    def test_tags_must_contain_the_defining_ingredient(self):
        self.assertTrue(matches_recipe({"tags": "ginger, lemon, ingredients"}, "ginger"))
        self.assertTrue(matches_recipe({"tags": "fresh gingers, cooking"}, "ginger"))
        self.assertFalse(matches_recipe({"tags": "pizza, cheese, food"}, "ginger"))

    def test_animals_and_nature_are_rejected_even_with_the_ingredient(self):
        self.assertFalse(matches_recipe({"tags": "bird, papaya, eating, nature"}, "papaya"))
        self.assertFalse(matches_recipe({"tags": "papaya, tree, fruit"}, "papaya"))
        self.assertFalse(matches_recipe({"tags": "papaya, fruit"}, "papaya"))  # sem contexto de comida
        self.assertTrue(matches_recipe({"tags": "papaya, fruit, cutting, knife"}, "papaya"))

    def test_other_dishes_are_rejected_unless_it_is_the_recipe(self):
        thai = {"tags": "papaya salad, isaan food, thai food, dining table"}
        self.assertFalse(matches_recipe(thai, "papaya"))
        self.assertFalse(matches_recipe({"tags": "banana, cake, dessert, food"}, "banana"))
        self.assertTrue(matches_recipe({"tags": "banana, pancakes, breakfast, food"}, "banana", {"pancake", "pancakes"}))
        from pixabay_clips import recipe_dishes
        self.assertIn("juice", recipe_dishes({"title": "Suco de laranja com cenoura"}))

    def test_missing_key_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                find_pixabay_food_videos({}, Path(tempfile.mkdtemp()), ["ginger"], "ginger")

    def test_separate_or_shared_keys(self):
        with patch.dict(os.environ, {"PIXABAY_API_KEY": "shared"}, clear=True):
            self.assertEqual(pixabay_clips._key("video"), "shared")
            self.assertEqual(pixabay_clips._key("image"), "shared")
        with patch.dict(os.environ, {"PIXABAY_API_KEY": "shared", "PIXABAY_IMAGE_API_KEY": "img"}, clear=True):
            self.assertEqual(pixabay_clips._key("image"), "img")
            self.assertEqual(pixabay_clips._key("video"), "shared")

    def test_photos_become_licensed_clips_and_unrelated_dish_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jpeg = root / "src.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080",
                            "-frames:v", "1", str(jpeg)], check=True)
            session = FakeSession(jpeg.read_bytes())
            with patch.dict(os.environ, {"PIXABAY_IMAGE_API_KEY": "test-key"}, clear=True):
                clips, credits = find_pixabay_food_photos({}, root / "out", ["ginger", "lemon"], "ginger",
                                                          limit=2, seconds=2, session=session)
            self.assertEqual(len(clips), 2)
            self.assertTrue(all(c.is_file() for c in clips))
            urls = [c["url"] for c in credits]
            self.assertNotIn("https://pixabay.com/photos/pizza-2/", urls)
            self.assertTrue(all(c["license"] == "Pixabay Content License" for c in credits))
            self.assertTrue(all(p["category"] == "food" for p in session.searches))

    def test_recently_used_photos_are_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jpeg = root / "src.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080",
                            "-frames:v", "1", str(jpeg)], check=True)
            session = FakeSession(jpeg.read_bytes())
            with patch.dict(os.environ, {"PIXABAY_IMAGE_API_KEY": "test-key"}, clear=True):
                with self.assertRaises(RuntimeError):  # só sobra 1 foto nova (<2)
                    find_pixabay_food_photos({}, root / "out", ["ginger"], "ginger", limit=2, seconds=2,
                                             session=session, exclude={"https://pixabay.com/photos/ginger-1/"})

    def test_search_terms_are_english_and_anchor_on_title_ingredient(self):
        recipe = {"title": "Água de Gengibre com Limão e Cúrcuma",
                  "ingredients": ["1 pedaço de gengibre fatiado", "1 limão", "1 colher de cúrcuma"]}
        tokens, anchor, _, _ = recipe_search_terms(recipe)
        self.assertEqual(anchor, "ginger")
        self.assertIn("lemon", tokens)


if __name__ == "__main__":
    unittest.main()
