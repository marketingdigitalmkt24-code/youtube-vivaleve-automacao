import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from pixabay_clips import clip_score
from viral_edit import HOOKS, cut_plan, hook_text, karaoke_ass, load_words, viral_overlays

BANNED = ("emagre", "perder peso", "secar", "detox", "cura", "queima")


class CutPlanTests(unittest.TestCase):
    def test_vertical_plan_covers_duration_and_ends_on_dish(self):
        plan = cut_plan([12.0, 9.0, 15.0], 8.5, vertical=True)
        self.assertAlmostEqual(sum(length for _, _, length in plan), 8.5, places=2)
        self.assertEqual(plan[0][0], 2)   # gancho: prato pronto
        self.assertEqual(plan[-1][0], 2)  # termina no prato pronto
        self.assertGreaterEqual(len(plan), 5)  # cortes rápidos
        for index, start, length in plan:
            self.assertGreaterEqual(start, 0)
            self.assertGreater(length, 0)

    def test_horizontal_plan_uses_every_clip(self):
        plan = cut_plan([20.0, 20.0, 20.0], 35.0, vertical=False)
        self.assertAlmostEqual(sum(length for _, _, length in plan), 35.0, places=2)
        self.assertEqual({i for i, _, _ in plan}, {0, 1, 2})


class CaptionTests(unittest.TestCase):
    def test_karaoke_ass_highlights_words(self):
        words = [{"text": t, "start": i * 0.4, "duration": 0.35} for i, t in enumerate("Olha que delícia de receita".split())]
        with tempfile.TemporaryDirectory() as tmp:
            words_path = Path(tmp) / "a.words.json"
            words_path.write_text(json.dumps(words), encoding="utf-8")
            ass = karaoke_ass(load_words(words_path), Path(tmp) / "c.ass", (1080, 1920)).read_text(encoding="utf-8")
        self.assertIn("Style: Viral,Poppins", ass)
        self.assertIn("DELÍCIA", ass)
        self.assertGreaterEqual(ass.count("Dialogue:"), 5)


class HookTests(unittest.TestCase):
    def test_hooks_have_no_health_promise(self):
        for text in HOOKS + tuple(hook_text({"id": str(i), "title": "Bolo"}, str(i), 15) for i in range(10)):
            self.assertFalse(any(b in text.lower() for b in BANNED), text)

    def test_overlays_cover_start_and_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            overlays = viral_overlays({"id": "x", "title": "Suco Verde"}, 9.0, Path(tmp), (1080, 1920), "s", 5,
                                      "LINK NA BIO")
            self.assertEqual(len(overlays), 2)
            self.assertTrue(all(Path(o["path"]).exists() for o in overlays))


class ClipScoreTests(unittest.TestCase):
    def test_action_and_vertical_beat_static_closeup(self):
        action = clip_score({"tags": "pineapple, pouring, blender, kitchen"}, {"width": 1080, "height": 1920}, True)
        static = clip_score({"tags": "pineapple, texture, closeup, background"}, {"width": 1920, "height": 1080}, True)
        self.assertGreater(action, static)


if __name__ == "__main__":
    unittest.main()
