import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))

from make_short import make_short, short_path_for, shorts_slots
from publish_youtube_private import (build_short_description, build_short_title, short_marker_name,
                                     slot_already_published, youtube_marker_name)

META = {"date": "2026-12-01", "slot": 1, "recipe_id": "vl-c01-r06", "video_format": "landscape_16_9",
        "title": "Wrap de Frango com Especiarias"}


class ShortsTests(unittest.TestCase):
    def test_full_screen_shorts_replace_letterbox_shorts(self):
        from datetime import date
        from generate_slideshow import vertical_slots
        self.assertEqual(vertical_slots(date(2026, 12, 5)), {1, 3, 4, 6})
        self.assertEqual(shorts_slots(date(2026, 12, 5)), set())

    def test_short_marker_never_occupies_the_main_slot(self):
        marker = short_marker_name(META)
        self.assertTrue(marker.startswith("youtube-short-uploaded-2026-12-01-slot-1-"))
        self.assertIsNone(slot_already_published({marker}, META))
        monitor = json.loads((ROOT / "monitor" / "channel.json").read_text(encoding="utf-8"))
        pattern = monitor["ledger_slot_regex"].format(date=re.escape("2026-12-01"), slot=1, slot02="01")
        self.assertIsNone(re.match(pattern, marker))
        self.assertTrue(re.match(pattern, youtube_marker_name(META)))

    def test_short_description_sends_to_channel_and_site(self):
        title = build_short_title(META)
        self.assertIn("#Shorts", title)
        self.assertLessEqual(len(title), 100)
        self.assertTrue(title.startswith("Wrap de Frango com Especiarias"))
        description = build_short_description(META, "ABC123def45")
        first = description.splitlines()[0]
        self.assertIn("viverleve.site", first)
        self.assertIn("Visite o nosso canal VivaLeve e acesse o link do site", description)
        self.assertNotIn("watch?v=", description)  # sem chamada para vídeo relacionado
        self.assertNotRegex(description.lower(), r"emagre|perder peso|queima")

    def test_vertical_render_keeps_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "01-x.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30",
                            "-f", "lavfi", "-i", "sine=frequency=300", "-t", "4", "-c:v", "libx264",
                            "-c:a", "aac", "-shortest", str(video)], check=True)
            out = make_short(video, META["title"], short_path_for(video))
            self.assertEqual(out.name, "01-x-short.mp4")
            probe = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(out)],
                text=True))
            v = next(s for s in probe["streams"] if s["codec_type"] == "video")
            self.assertEqual((v["width"], v["height"]), (1080, 1920))
            self.assertTrue(any(s["codec_type"] == "audio" for s in probe["streams"]))
            self.assertFalse(out.with_suffix(".json").exists())  # never mistaken for a main video


if __name__ == "__main__":
    unittest.main()
