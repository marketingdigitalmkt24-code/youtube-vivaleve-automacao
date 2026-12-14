"""Instagram @ebook.com.receitas: formatos intercalados, legenda com SEO/venda e passo do workflow."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "video-automation" / "cloud"))

from instagram_content import CAROUSEL, IMAGE, REELS, instagram_format, teaser_images  # noqa: E402
from publish_instagram import build_instagram_caption, find_post, instagram_marker_name  # noqa: E402

META = {"date": "2026-12-20", "slot": 2, "recipe_id": "col-0123", "title": "Frango cremoso com espinafre",
        "video": "02-col-0123.mp4", "video_format": "landscape_16_9", "content_type": "recipe_teaser",
        "ingredient_names": ["frango", "espinafre", "creme de ricota"], "time_and_calories": "25 min • ≈ 300 kcal",
        "source_ebook": "colecao-1000", "instagram_format": "carousel"}


class FormatTests(unittest.TestCase):
    def test_day_with_15_posts_mixes_reels_carousels_and_images(self):
        vertical = {1, 3, 4, 6, 7, 9, 10, 12, 13, 15}
        open_slots = {8}
        horizontal = [n for n in range(1, 16) if n not in vertical and n not in open_slots]
        formats = [instagram_format(n in vertical, n in open_slots, n, horizontal) for n in range(1, 16)]
        self.assertEqual(formats.count(REELS), 10)
        self.assertEqual(formats[7], CAROUSEL)  # receita completa
        teaser = [formats[n - 1] for n in horizontal]
        self.assertEqual(teaser, [CAROUSEL, IMAGE, CAROUSEL, IMAGE])
        self.assertLessEqual(len(formats), 15)


class CaptionTests(unittest.TestCase):
    def test_caption_has_keyword_first_sales_cta_and_no_link(self):
        caption = build_instagram_caption(META)
        first = caption.splitlines()[0].lower()
        self.assertIn("frango", first)
        self.assertNotIn("| vivaleve", first)
        self.assertIn("link na bio @ebook.com.receitas", caption.lower())
        self.assertIn("salve", caption.lower())
        self.assertNotRegex(caption, r"https?://")
        self.assertLessEqual(len(re.findall(r"#\w+", caption)), 5)
        self.assertLessEqual(len(caption), 2200)
        self.assertNotIn("descrição", caption.lower())
        for banned in ("emagrec", "detox", "queima", "anti-inflamat"):
            self.assertNotIn(banned, caption.lower())

    def test_teaser_caption_never_reveals_quantities(self):
        meta = dict(META, ingredients=["300 g de frango", "1 xícara de espinafre"])
        caption = build_instagram_caption(meta)
        self.assertNotIn("300 g", caption)
        self.assertNotIn("xícara", caption)

    def test_markers(self):
        self.assertTrue(instagram_marker_name(META).startswith("instagram-uploaded-2026-12-20-slot-2"))
        self.assertTrue(instagram_marker_name(META, test=True).startswith("instagram-test-"))


class ImageTests(unittest.TestCase):
    def test_teaser_carousel_and_single_image_are_4_5(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            out = teaser_images("Frango cremoso com espinafre", ["frango", "espinafre"], [], 25, Path(tmp), CAROUSEL)
            self.assertEqual(len(out), 4)
            single = teaser_images("Frango cremoso", ["frango"], [], None, Path(tmp) / "one", IMAGE)
            self.assertEqual(len(single), 1)
            for path in out + single:
                with Image.open(path) as img:
                    self.assertEqual(img.size, (1080, 1350))

    def test_find_post_ignores_other_reports(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "2026-12-20"
            day.mkdir()
            (day / "02-col-0123.json").write_text(json.dumps(META))
            (day / "02-col-0123-trend-references.json").write_text(json.dumps({"recipe_id": "x", "slot": 2}))
            folder, meta = find_post(Path(tmp), "2026-12-20", "2")
            self.assertEqual(meta["recipe_id"], "col-0123")


class WorkflowTests(unittest.TestCase):
    def test_instagram_runs_last_and_has_test_mode(self):
        text = (ROOT / ".github" / "workflows" / "vivaleve-cloud-videos.yml").read_text(encoding="utf-8")
        self.assertIn("instagram_only:", text)
        self.assertLess(text.index("publish_facebook.py"), text.index("publish_instagram.py"))
        self.assertIn("INSTAGRAM_VARIANT:", text)


if __name__ == "__main__":
    unittest.main()


class HashtagTests(unittest.TestCase):
    def test_dish_hashtag_is_short_and_whole(self):
        from publish_instagram import dish_hashtag
        self.assertEqual(dish_hashtag("Panqueca de aveia recheada com pepino e batata-doce"), "#PanquecaDeAveia")
        self.assertEqual(dish_hashtag("Frango cremoso com espinafre"), "#FrangoCremoso")
        self.assertLessEqual(len(dish_hashtag("Espinafre + alho + ovos")), 26)


class StoryTests(unittest.TestCase):
    def test_four_to_five_stories_spread_over_any_day_size(self):
        from instagram_content import MAX_STORIES_PER_DAY, story_plan
        cases = [(15, {1, 3, 4, 6, 7, 9, 10, 12, 13, 15}, {8}), (12, {1, 3, 4, 6, 7, 9, 10, 12}, {5}),
                 (6, {1, 3, 4, 6}, {2}), (10, {1, 2, 4, 5, 7, 8, 10}, {6})]
        for n, vertical, open_slots in cases:
            plan = story_plan(n, vertical, open_slots)
            self.assertTrue(4 <= len(plan) <= MAX_STORIES_PER_DAY, (n, plan))
            self.assertEqual(sorted(k for k in plan.values() if k == "open"), ["open"])
            self.assertIn("ebook", plan.values())
            for slot, kind in plan.items():
                if kind == "reel":
                    self.assertIn(slot, vertical)

    def test_story_image_is_9_16(self):
        from PIL import Image
        from instagram_content import story_image
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ("open", "ebook"):
                path = story_image(kind, "Bolinho de abobrinha assado", None, Path(tmp) / f"{kind}.jpg")
                with Image.open(path) as img:
                    self.assertEqual(img.size, (1080, 1920))

    def test_story_markers_are_separate_from_posts(self):
        from publish_instagram import story_marker_name
        self.assertTrue(story_marker_name(META).startswith("instagram-story-uploaded-2026-12-20-slot-2"))
        self.assertTrue(story_marker_name(META, test=True).startswith("instagram-story-test-"))
        self.assertNotEqual(story_marker_name(META), instagram_marker_name(META))


class InstagramLinkTests(unittest.TestCase):
    def test_youtube_and_facebook_descriptions_link_the_instagram_profile(self):
        from publish_facebook import build_facebook_description, build_facebook_open_post
        from publish_youtube_private import build_description, build_short_description
        url = "https://www.instagram.com/ebook.com.receitas/"
        vertical = dict(META, video_format="vertical_9_16")
        open_meta = dict(META, content_type="open_recipe", recipe_id="open-001",
                         ingredients=["1 ovo"], steps=["Misture."], yield_="1 porção")
        for text in (build_description(META), build_short_description(vertical),
                     build_description(open_meta), build_facebook_description(META),
                     build_facebook_open_post(open_meta)):
            self.assertIn(url, text)
            self.assertIn("@ebook.com.receitas", text)

    def test_instagram_assets_use_current_handle(self):
        from instagram_content import HANDLE
        self.assertEqual(HANDLE, "@ebook.com.receitas")
        self.assertIn("@ebook.com.receitas", build_instagram_caption(META))
        self.assertNotIn("@ebook.vivaleve", build_instagram_caption(META))
