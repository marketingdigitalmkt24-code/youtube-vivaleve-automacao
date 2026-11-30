import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from mixkit_clips import _candidate_score, _detail_urls, _video_objects, _extract_content_url, _has_commercial_free_license


class MixkitParsingTests(unittest.TestCase):
    def test_extracts_nested_video_object(self):
        payload = {
            "@context": "https://schema.org",
            "@graph": [{
                "@type": "CollectionPage",
                "mainEntity": [{
                    "@type": "VideoObject",
                    "@id": "https://mixkit.co/free-stock-video/salad-12345/#video",
                    "url": "https://mixkit.co/free-stock-video/salad-12345/",
                    "name": "Woman slicing vegetables",
                    "contentUrl": "https://assets.mixkit.co/videos/preview/clip.mp4",
                }],
            }],
        }
        page = '<script type="application/ld+json">' + json.dumps(payload) + "</script>"
        nodes = _video_objects(page)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["name"], "Woman slicing vegetables")
        self.assertEqual(_extract_content_url(page, nodes), "https://assets.mixkit.co/videos/preview/clip.mp4")

    def test_accepts_explicit_commercial_free_license_link(self):
        page = '<a href="/license/modal/videoFree/">Mixkit Stock Video Free License</a>'
        self.assertTrue(_has_commercial_free_license(page))

    def test_rejects_restricted_license_link(self):
        page = '<a href="/license/modal/videoRestricted/">Mixkit Stock Video Restricted License</a>'
        self.assertFalse(_has_commercial_free_license(page))

    def test_extracts_detail_urls(self):
        page = '<a href="/free-stock-video/woman-slicing-vegetables-12345/">clip</a>'
        self.assertEqual(_detail_urls(page), ["https://mixkit.co/free-stock-video/woman-slicing-vegetables-12345/"])


class MixkitRelevanceTests(unittest.TestCase):
    def test_portuguese_salad_accepts_real_vegetable_prep_clip(self):
        recipe = {"title": "Salada Morna de Legumes"}
        score, matched, actions = _candidate_score(
            "Top view of a woman slicing vegetables on a board to prepare a healthy salad",
            recipe, ["zucchini", "eggplant", "tomato", "onion"],
        )
        self.assertGreater(score, 0)
        self.assertIn("slicing", actions)

    def test_rejects_unrelated_food(self):
        recipe = {"title": "Salada Morna de Legumes"}
        score, _, _ = _candidate_score("Man eating a hamburger in a restaurant", recipe, ["zucchini", "tomato"])
        self.assertEqual(score, 0)

    def test_accepts_finished_salad_closeup_as_final_dish(self):
        recipe = {"title": "Salada Morna de Legumes"}
        score, _, actions = _candidate_score("Detailed view of a healthy salad with tomato and lettuce", recipe, ["tomato"])
        self.assertGreater(score, 0)
        self.assertIn("finished_dish", actions)


if __name__ == "__main__":
    unittest.main()
