import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from generate_slideshow import order_clips_for_short, short_style
from sales_copy import SPOKEN_HOOKS, lightning_narration

RECIPE = {"title": "Smoothie Bowl de Açaí", "time_and_calories": "10 min • ≈ 300 kcal"}


class LightningShortTests(unittest.TestCase):
    def test_style_is_lightning_by_default(self):
        self.assertEqual(short_style(), "relampago")

    def test_narration_is_short_and_platform_specific(self):
        yt = lightning_narration(RECIPE)
        fb = lightning_narration(RECIPE, "facebook")
        self.assertTrue(any(yt.startswith(h) for h in SPOKEN_HOOKS))  # gancho falado no 1º segundo
        self.assertIn("Smoothie Bowl de Açaí!", yt)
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


class HealthClaimTests(unittest.TestCase):
    def test_hyphenated_health_claims_are_removed(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "affiliate"))
        from youtube_agent_research import has_banned, remove_banned_words
        self.assertEqual(remove_banned_words("Bowl Anti-inflamatório de Açaí", "vivaleve"), "Bowl de Açaí")
        self.assertEqual(remove_banned_words("Chá Termogênico de Canela", "vivaleve"), "Chá de Canela")
        self.assertTrue(has_banned("Suco Anti-Inchaço", "vivaleve"))
        self.assertFalse(has_banned("Smoothie Bowl de Açaí", "vivaleve"))


class RecentClipsTests(unittest.TestCase):
    def test_clip_key_and_sidecar_pattern(self):
        from recent_clips import SIDECAR, clip_key
        self.assertEqual(clip_key("https://mixkit.co/free-stock-video/salad-40524/?x=1"),
                         "https://mixkit.co/free-stock-video/salad-40524")
        self.assertTrue(SIDECAR.match("2026-12-06-slot-10-10-col-0195.json"))
        self.assertTrue(SIDECAR.match("2026-12-02-slot-1-01-vl-c05-r04-landscape.json"))
        self.assertFalse(SIDECAR.match("youtube-uploaded-2026-12-06-slot-1-col-0195.json"))

    def test_without_token_returns_empty(self):
        import os
        from unittest.mock import patch
        from recent_clips import recent_clip_urls
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(recent_clip_urls("2026-12-07"), set())
