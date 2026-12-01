import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

CLOUD = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD))

from recipe_preview import build_preview_overlays, ingredient_name, ingredient_names, step_verbs
from motion_scenes import make_motion_scenes
from video_clips import render_video_clips
from generate_thumbnail import make_thumbnail, pick_clean_frame

RECIPE = {
    "title": "Wrap de Frango com Especiarias",
    "ingredients": [
        "2 filés de peito de frango (300 g) cortados em tiras",
        "1 colher (chá) de páprica defumada",
        "2 tortilhas integrais",
        "Sal e pimenta a gosto",
        "1 xícara de alface picada",
    ],
    "preparation": "Tempere o frango. Aqueça a frigideira e doure as tiras. Monte o wrap e sirva.",
}


class IngredientNamesTests(unittest.TestCase):
    def test_names_have_no_quantities_or_units(self):
        self.assertEqual(ingredient_name("2 filés de peito de frango (300 g) cortados em tiras"), "peito de frango")
        self.assertEqual(ingredient_name("1 colher (chá) de páprica defumada"), "páprica defumada")
        self.assertEqual(ingredient_name("300ml de leite desnatado"), "leite desnatado")
        self.assertEqual(ingredient_name("2 bananas maduras amassadas"), "bananas maduras")

    def test_seasonings_are_skipped_and_list_is_limited(self):
        names = ingredient_names(RECIPE["ingredients"], limit=3)
        self.assertEqual(names, ["peito de frango", "páprica defumada", "tortilhas integrais"])
        for name in names:
            self.assertNotRegex(name, r"\d")

    def test_steps_are_verbs_only_in_order(self):
        self.assertEqual(step_verbs(RECIPE["preparation"]), ["Tempere", "Aqueça", "Doure", "Monte"])
        self.assertEqual(len(step_verbs("Bata tudo.")), 3)


class PreviewOverlayTests(unittest.TestCase):
    def test_four_cards_inside_duration_and_caption_band_is_free(self):
        with tempfile.TemporaryDirectory() as directory:
            overlays = build_preview_overlays(RECIPE, 34.0, Path(directory), site="https://viverleve.site/?utm_source=youtube")
            self.assertEqual([Path(o["path"]).stem for o in overlays],
                             ["01-abertura", "02-ingredientes", "03-preparo", "04-ebook"])
            previous_end = -1
            for item in overlays:
                self.assertGreaterEqual(item["start"], previous_end)
                self.assertLessEqual(item["end"], 34.0)
                previous_end = item["end"]
                with Image.open(item["path"]) as card:
                    self.assertEqual(card.size, (1920, 1080))
                    self.assertEqual(card.mode, "RGBA")
                    # synced captions live in the bottom band: nothing drawn there
                    band = card.crop((0, 820, 1920, 1080)).getchannel("A")
                    self.assertEqual(band.getextrema()[1], 0)

    def test_render_with_cards_and_original_scenes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clips, credits = make_motion_scenes(RECIPE, root / "scenes", seconds=4, site="https://viverleve.site/")
            self.assertEqual(len(clips), 3)
            self.assertTrue(all(c["license"] and c["url"] for c in credits))
            audio = root / "a.m4a"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=12",
                            "-c:a", "aac", str(audio)], check=True)
            overlays = build_preview_overlays(RECIPE, 12.0, root / "preview")
            out = root / "v.mp4"
            render_video_clips(clips, audio, out, 12.0, overlays=overlays)
            probe = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(out)], text=True))
            video = next(s for s in probe["streams"] if s["codec_type"] == "video")
            self.assertEqual((video["width"], video["height"]), (1920, 1080))


class ThumbnailWithIngredientsTests(unittest.TestCase):
    def test_uses_clean_frame_and_ingredient_chips(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            flat = root / "flat.jpg"
            Image.new("RGB", (1920, 1080), (60, 120, 60)).save(flat)
            detailed = root / "detailed.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080",
                            "-frames:v", "1", str(detailed)], check=True)
            self.assertIsNotNone(pick_clean_frame([flat, detailed, root / "missing.jpg"]))
            target = root / "thumb.jpg"
            make_thumbnail(root / "unused.mp4", RECIPE["title"], target, frames=[flat],
                           ingredients=["peito de frango", "páprica"])
            with Image.open(target) as image:
                self.assertEqual(image.size, (1280, 720))


class PublisherLanguageTests(unittest.TestCase):
    def test_upload_declares_portuguese_and_notifies_on_public(self):
        source = (CLOUD / "publish_youtube_private.py").read_text(encoding="utf-8")
        self.assertIn('"defaultLanguage": "pt-BR"', source)
        self.assertIn('"defaultAudioLanguage": "pt-BR"', source)
        self.assertIn('notifySubscribers=privacy_status == "public"', source)


if __name__ == "__main__":
    unittest.main()
