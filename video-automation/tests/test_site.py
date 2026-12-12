import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build_site  # noqa: E402

BASE = "https://exemplo.github.io/vivaleve/"


class SiteTest(unittest.TestCase):
    def build(self, videos=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        urls = build_site.build(out, BASE, videos)
        return out, urls

    def test_every_open_recipe_gets_a_page_with_valid_recipe_data(self):
        out, urls = self.build()
        pages = list((out / "receitas").glob("*.html"))
        self.assertEqual(len(pages), 60)
        self.assertEqual(len(urls), 61)
        html = pages[0].read_text(encoding="utf-8")
        data = [json.loads(m) for m in re.findall(r'ld\+json">(.*?)</script>', html)]
        recipe = next(d for d in data if d["@type"] == "Recipe")
        self.assertTrue(recipe["recipeIngredient"] and recipe["recipeInstructions"])
        self.assertIn("utm_source=github_pages", html)
        self.assertIn("sitemap.xml", (out / "robots.txt").read_text())
        home = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="google-site-verification" content="beT1ZbbRm_t2OeN6bof-4y6w-l4RurKpFu8fMcUfpTE">', home)

    def test_matching_channel_video_is_embedded(self):
        video = {"id": "abc123", "title": "Pão de Queijo de Frigideira 🍞 Receita Completa | VivaLeve",
                 "published": "2026-12-01T10:00:00Z"}
        out, _ = self.build([video])
        html = (out / "receitas" / "pao-de-queijo-de-frigideira.html").read_text(encoding="utf-8")
        self.assertIn("youtube-nocookie.com/embed/abc123", html)
        self.assertIn('"VideoObject"', html)
        self.assertIn("abc123", (out / "index.html").read_text(encoding="utf-8"))

    def test_no_health_promises(self):
        out, _ = self.build()
        text = " ".join(p.read_text(encoding="utf-8").lower() for p in out.rglob("*.html"))
        for word in ("emagrec", "perder peso", "queima gordura", "detox"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
