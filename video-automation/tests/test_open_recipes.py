import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "affiliate"))
from open_recipe_cards import build_open_recipe_overlays, facebook_images
from publish_facebook import build_facebook_open_post
from publish_youtube_private import build_description, build_seo_title, is_publication_eligible
from sales_copy import open_recipe_narration
from schedule_config import schedule_for
from youtube_agent_research import has_banned

CATALOG = json.loads((ROOT / "config" / "open_recipes.json").read_text(encoding="utf-8"))["recipes"]


class OpenRecipeCatalogTests(unittest.TestCase):
    def test_catalog_is_complete_and_clean(self):
        self.assertGreaterEqual(len(CATALOG), 60)
        ids = [r["id"] for r in CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        for r in CATALOG:
            self.assertTrue(r["id"].startswith("open-"))
            self.assertGreaterEqual(len(r["ingredients"]), 3)
            self.assertGreaterEqual(len(r["steps"]), 3)
            self.assertFalse(has_banned(r["title"], "vivaleve"), r["title"])

    def test_one_horizontal_open_slot_per_day(self):
        for day in (date(2026, 12, 8), date(2026, 12, 20)):
            plan = schedule_for(day)
            self.assertEqual(len(plan["open"]), 1)
            self.assertFalse(plan["open"] & plan["vertical"])
        self.assertEqual(schedule_for(date(2026, 12, 5))["open"], set())


class OpenRecipeContentTests(unittest.TestCase):
    META = {**CATALOG[2], "recipe_id": CATALOG[2]["id"], "content_type": "open_recipe", "ebook_cta": True,
            "video_format": "landscape_16_9", "video_width": 1920, "video_height": 1080,
            "captions_synced": True, "full_recipe_disclosed": True}

    def test_full_recipe_in_narration_description_and_post(self):
        narration = open_recipe_narration(CATALOG[2])
        self.assertIn(CATALOG[2]["ingredients"][0], narration)
        self.assertIn("mil receitas", narration)
        desc = build_description(self.META)
        self.assertIn("viverleve.site", desc.splitlines()[0])
        self.assertIn("MODO DE PREPARO", desc)
        post = build_facebook_open_post(self.META)
        self.assertIn("utm_source=facebook", post)
        self.assertIn(CATALOG[2]["steps"][0], post)
        self.assertIn("Receita Completa", build_seo_title(self.META))

    def test_only_open_catalog_may_disclose_full_recipe(self):
        self.assertTrue(is_publication_eligible(self.META))
        ebook = {**self.META, "recipe_id": "col-0001"}
        self.assertFalse(is_publication_eligible(ebook))
        teaser_leak = {**self.META, "content_type": "recipe_teaser"}
        self.assertFalse(is_publication_eligible(teaser_leak))

    def test_cards_and_facebook_images(self):
        with tempfile.TemporaryDirectory() as d:
            overlays = build_open_recipe_overlays(CATALOG[2], 60.0, Path(d) / "ov")
            self.assertGreaterEqual(len(overlays), 1 + 1 + len(CATALOG[2]["steps"]) + 1)
            self.assertLessEqual(overlays[-1]["end"], 60.0)
            images = facebook_images(CATALOG[2], None, Path(d) / "fb")
            self.assertGreaterEqual(len(images), 4)
            self.assertTrue(all(p.suffix == ".jpg" and p.is_file() for p in images))


if __name__ == "__main__":
    unittest.main()
