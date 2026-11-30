import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from generate_slideshow import fit_slide_content


class VideoSlideLayoutTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (1080, 1920))
        self.draw = ImageDraw.Draw(self.image)

    def test_short_content_keeps_standard_typography(self):
        layout = fit_slide_content(self.draw, "Receita do dia", ["Uma receita simples e saborosa."], 850)

        self.assertEqual(layout["heading_font"].size, 62)
        self.assertEqual(layout["body_font"].size, 39)
        self.assertLessEqual(layout["content_height"], 1250)

    def test_long_content_shrinks_to_fit_safe_area(self):
        body = ["Ingredientes e preparo detalhado " * 6 for _ in range(3)]
        layout = fit_slide_content(self.draw, "Como preparar uma receita com várias etapas", body, 850)

        self.assertLess(layout["body_font"].size, 39)
        self.assertLessEqual(layout["content_height"], 1250)
        self.assertEqual(len(layout["prepared"]), len(body))

    def test_extreme_content_is_rejected_instead_of_overlapping_footer(self):
        body = ["Instruções muito extensas " * 100 for _ in range(12)]

        with self.assertRaisesRegex(ValueError, "split the content into more slides"):
            fit_slide_content(self.draw, "Receita", body, 850)


if __name__ == "__main__":
    unittest.main()
