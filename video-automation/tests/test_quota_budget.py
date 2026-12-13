"""A cota diária do YouTube (10.000 unidades) precisa caber 15 vídeos/dia."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))

import trend_discovery  # noqa: E402
from youtube_extras import captions_worth_quota  # noqa: E402


class SavedViralPoolTests(unittest.TestCase):
    def write(self, generated_at):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"generated_at": generated_at, "viral_references": [
            {"title": "Frango cremoso que ninguém acredita 😱", "views": 900000,
             "views_per_day": 20000, "hook_type": "curiosity", "url": "https://www.youtube.com/shorts/x"},
            {"title": "Bolo de banana sem farinha", "views": 500000, "views_per_day": 9000,
             "hook_type": "transformation", "url": "https://www.youtube.com/shorts/y"},
        ]}, tmp)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return tmp.name

    def test_fresh_pool_is_reused_with_recipe_matches(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        path = self.write((now - timedelta(hours=15)).isoformat())
        refs = trend_discovery.saved_viral_references({}, ["chicken", "frango"], now=now, path=path)
        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0]["matched_recipe_terms"], ["frango"])
        self.assertEqual(refs[1]["matched_recipe_terms"], [])
        self.assertTrue(all(r["source"] == "seo_review_daily_pool" for r in refs))

    def test_stale_or_missing_pool_falls_back_to_live_search(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        path = self.write((now - timedelta(hours=40)).isoformat())
        self.assertIsNone(trend_discovery.saved_viral_references({}, [], now=now, path=path))
        self.assertIsNone(trend_discovery.saved_viral_references({}, [], now=now, path="/nao/existe.json"))

    def test_repo_learnings_file_has_the_pool_fields(self):
        data = json.loads(trend_discovery.LEARNINGS.read_text(encoding="utf-8"))
        self.assertIn("generated_at", data)
        self.assertIn("viral_references", data)


class CaptionQuotaTests(unittest.TestCase):
    def test_captions_only_on_landscape_videos(self):
        self.assertFalse(captions_worth_quota({"video_format": "vertical_9_16"}))
        self.assertTrue(captions_worth_quota({"video_format": "landscape_16_9"}))
        self.assertTrue(captions_worth_quota({"video_format": "landscape_16_9", "content_type": "open_recipe"}))


if __name__ == "__main__":
    unittest.main()
