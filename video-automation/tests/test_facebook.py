import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
from publish_facebook import FACEBOOK_SITE_URL, build_facebook_description, facebook_marker_name
from recipe_preview import vertical_cta
from sales_copy import short_narration

META = {"date": "2026-12-07", "slot": 2, "recipe_id": "col-0005", "video_format": "vertical_9_16",
        "title": "Mingau de aveia com espinafre", "ingredient_names": ["aveia", "leite"],
        "source_ebook": "colecao-1000-receitas", "time_and_calories": "8 min • ≈ 190 kcal"}


class FacebookTests(unittest.TestCase):
    def test_tracking_link_and_call_to_click(self):
        self.assertIn("utm_source=facebook", FACEBOOK_SITE_URL)
        text = build_facebook_description(META)
        self.assertGreaterEqual(text.count(FACEBOOK_SITE_URL), 2)
        self.assertNotIn("utm_source=youtube", text)
        self.assertIn("Clique no link", text)
        self.assertIn("1.000 receitas", text)
        self.assertNotRegex(text.lower(), r"emagrec|detox|queima")

    def test_markers_never_occupy_youtube_slot(self):
        self.assertTrue(facebook_marker_name(META).startswith("facebook-uploaded-2026-12-07-slot-2-"))
        self.assertTrue(facebook_marker_name(META, test=True).startswith("facebook-test-"))

    def test_short_cta_by_platform(self):
        recipe = {"title": "Mingau", "ebook": "colecao-1000-receitas"}
        self.assertIn("Clique no link da descrição", short_narration(recipe, "Olha!", "facebook"))
        self.assertIn("Visite o nosso canal", short_narration(recipe, "Olha!", "youtube"))

    def test_facebook_end_card_renders(self):
        with tempfile.TemporaryDirectory() as d:
            path = vertical_cta("https://viverleve.site/?utm_source=facebook", Path(d) / "c.png", "facebook")
            self.assertTrue(path.is_file())

    def test_workflow_publishes_facebook_after_youtube_only(self):
        wf = (ROOT.parent / ".github" / "workflows" / "vivaleve-cloud-videos.yml").read_text(encoding="utf-8")
        self.assertIn("python video-automation/cloud/publish_facebook.py", wf)
        self.assertLess(wf.index("Validar ou publicar no YouTube"), wf.index("Publicar na Página do Facebook"))
        self.assertIn("!inputs.facebook_only", wf)
        self.assertIn("FACEBOOK_PAGE_TOKEN: ${{ secrets.FACEBOOK_PAGE_TOKEN }}", wf)


if __name__ == "__main__":
    unittest.main()


class FacebookTokenTests(unittest.TestCase):
    def test_user_token_is_exchanged_for_page_token(self):
        from unittest.mock import patch
        import publish_facebook

        def fake(method, path, token, **kwargs):
            if path.startswith("me?"):
                return {"id": "user-1"} if token == "USER" else {"id": "123"}
            if path.startswith("me/accounts"):
                return {"data": [{"id": "999", "access_token": "OTHER"}, {"id": "123", "name": "VivaLeve", "access_token": "PAGE"}]}
            raise AssertionError(path)
        with patch.object(publish_facebook, "graph", side_effect=fake):
            self.assertEqual(publish_facebook.resolve_page_token("123", "USER"), "PAGE")
            self.assertEqual(publish_facebook.resolve_page_token("123", "PAGETOKEN"), "PAGETOKEN")
