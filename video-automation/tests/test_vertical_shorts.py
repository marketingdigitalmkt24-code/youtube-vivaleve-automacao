import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from generate_slideshow import build_short_narration
from publish_youtube_private import build_seo_title, is_publication_eligible
from recipe_preview import build_vertical_overlays
from title_style import catchy_title, dish_emoji, title_case
from video_clips import VERTICAL_SUBTITLE_STYLE, render_video_clips

RECIPE = {"title": "Tapioca com espinafre e cogumelos",
          "ingredients": ["3 colheres (sopa) de goma de tapioca", "2 colheres (sopa) de queijo cottage",
                          "1 xícara de espinafre", "½ xícara de cogumelos", "½ tomate picado"],
          "preparation": "Espalhe a goma em frigideira quente. Recheie com cottage. Dobre e sirva."}


class TitleStyleTests(unittest.TestCase):
    def test_short_title_follows_best_performing_pattern(self):
        title = catchy_title("Tapioca com espinafre e cogumelos", ["goma de tapioca", "queijo cottage", "espinafre",
                                                                   "cogumelos", "tomate"], vertical=True)
        self.assertEqual(title, "Tapioca com Espinafre e Cogumelos 🌯 Com Queijo Cottage e Tomate | VivaLeve")

    def test_horizontal_title_keeps_search_intent_and_no_weak_terms(self):
        title = catchy_title("Sopa de legumes com frango", ["frango"], vertical=False)
        self.assertTrue(title.startswith("Sopa de Legumes com Frango 🍲 Receita Fácil"))
        for weak in ("prática", "leve", "saudável"):
            self.assertNotIn(weak, title.split(" | ")[0].lower())
        self.assertLessEqual(len(title), 100)

    def test_size_words_are_not_ingredients(self):
        title = catchy_title("Sopa de legumes com frango", ["batata pequena", "cenoura média"], vertical=True)
        self.assertIn("Com Batata e Cenoura", title)

    def test_emoji_comes_from_the_dish_type_first(self):
        self.assertEqual(dish_emoji("Sopa de legumes com frango"), "🍲")
        self.assertEqual(dish_emoji("Omelete com tomate"), "🍳")
        self.assertEqual(title_case("pão integral tostado com batata-doce"), "Pão Integral Tostado com Batata-Doce")

    def test_publisher_uses_format_specific_title(self):
        meta = {"title": "Omelete de atum com pimentão", "ingredient_names": ["ovos", "atum", "cebola"]}
        # Horizontal também usa o padrão dos vencedores; "Receita Fácil" só sem ingrediente extra.
        self.assertIn("Com Ovos e Cebola", build_seo_title(meta))
        self.assertIn("Receita Fácil", build_seo_title({**meta, "ingredient_names": []}))
        self.assertIn("Com Ovos e Cebola", build_seo_title({**meta, "video_format": "vertical_9_16"}))


class VerticalShortTests(unittest.TestCase):
    def test_short_narration_starts_with_recipe_and_sends_to_profile_link(self):
        text = build_short_narration(RECIPE)
        self.assertTrue(text.startswith(RECIPE["title"]))
        self.assertIn("Visite o nosso canal VivaLeve e acesse o link do site", text)
        self.assertNotIn("cottage", text.lower())

    def test_vertical_teaser_is_eligible(self):
        meta = {"content_type": "recipe_teaser", "ebook_cta": True, "video_format": "vertical_9_16",
                "video_width": 1080, "video_height": 1920, "captions_synced": True, "full_recipe_disclosed": False}
        self.assertTrue(is_publication_eligible(meta))
        self.assertFalse(is_publication_eligible({**meta, "video_width": 1920}))

    def test_vertical_cards_leave_caption_and_ui_area_free(self):
        with tempfile.TemporaryDirectory() as directory:
            overlays = build_vertical_overlays(RECIPE, 24.0, Path(directory))
            self.assertEqual(len(overlays), 4)
            for item in overlays:
                with Image.open(item["path"]) as card:
                    self.assertEqual(card.size, (1080, 1920))
                    self.assertEqual(card.crop((0, 1000, 1080, 1920)).getchannel("A").getextrema()[1], 0)

    def test_full_screen_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clips = []
            for i in range(2):
                clip = root / f"c{i}.mp4"
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30",
                                "-t", "3", str(clip)], check=True)
                clips.append(clip)
            audio = root / "a.m4a"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=5", str(audio)], check=True)
            srt = root / "a.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:05,000\nTapioca.\n", encoding="utf-8")
            out = root / "v.mp4"
            render_video_clips(clips, audio, out, 5.0, srt, overlays=build_vertical_overlays(RECIPE, 5.0, root / "p"),
                               size=(1080, 1920), subtitle_style=VERTICAL_SUBTITLE_STYLE)
            dims = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                            "stream=width,height", "-of", "csv=p=0", str(out)], text=True).strip()
            self.assertEqual(dims, "1080,1920")


if __name__ == "__main__":
    unittest.main()
