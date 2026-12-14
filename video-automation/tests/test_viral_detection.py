"""Detecção de virais do próprio canal (formato, tipo de prato, ≥2× mediana) e termos virais limpos."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "affiliate"))
sys.path.insert(0, str(ROOT / "seo"))
sys.path.insert(0, str(ROOT / "cloud"))

import seo_performance_review as review  # noqa: E402
import generate_slideshow  # noqa: E402

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


def video(vid, title, views, description=""):
    return {"id": vid, "status": {"privacyStatus": "public"},
            "snippet": {"title": title, "description": description,
                        "publishedAt": (NOW - timedelta(days=4)).isoformat().replace("+00:00", "Z")},
            "statistics": {"viewCount": str(views), "likeCount": "0", "commentCount": "0"}}


class ViralDetectionTests(unittest.TestCase):
    def test_format_and_category(self):
        self.assertEqual(review.video_format({"title": "Suco Verde #Shorts | VivaLeve"}), "short")
        self.assertEqual(review.video_format({"title": "Suco Verde", "description": "x\n#Shorts #VivaLeve"}), "short")
        self.assertEqual(review.video_format({"title": "Salada de Atum 🥗 Com Milho | VivaLeve"}), "horizontal")
        self.assertTrue(review.video_category("Smoothie Bowl de Açaí 🍓 Com Frutas | VivaLeve").startswith("Sucos"))
        self.assertTrue(review.video_category("Salada de Atum com Milho 🥗 Desse Jeito | VivaLeve").startswith("Receitas de Salada"))
        self.assertTrue(review.video_category("Frango Grelhado | VivaLeve").startswith("Almoço e Jantar"))

    def test_outliers_need_twice_the_median_and_real_views(self):
        videos = [video(str(i), f"Salada {i} | VivaLeve", 20) for i in range(6)]
        videos += [video("hit", "Sorvete de Fruta 🍨 Com Chia #Shorts | VivaLeve", 400),
                   video("ok", "Sopa de Abóbora | VivaLeve", 44)]
        data = review.summarize(videos, "vivaleve", now=NOW)
        ids = [o["id"] for o in data["outliers"]]
        self.assertEqual(ids, ["hit", "ok"])
        self.assertEqual(data["outliers"][0]["level"], "prioritario")
        self.assertEqual(data["outliers"][0]["format"], "short")
        self.assertEqual(data["outliers"][1]["level"], "candidato")
        self.assertIn("short", data["format_scores"])
        report = review.report_markdown(data)
        self.assertIn("Desempenho por formato", report)
        self.assertIn("Acima de 2× a mediana", report)

    def test_zero_median_does_not_flag_tiny_videos(self):
        videos = [video(str(i), f"Chá {i}", 0) for i in range(6)] + [video("x", "Suco", 8)]
        self.assertEqual(review.summarize(videos, "vivaleve", now=NOW)["outliers"], [])

    def test_viral_terms_ignore_hashtags_and_single_creator_series(self):
        refs = [
            {"title": "MANUAL BÁSICO DO JOVEM DE 18 ANOS: BATATA #camilabeatriz", "views": 10**7, "channel_id": "A"},
            {"title": "MANUAL BÁSICO DO JOVEM DE 18 ANOS: BRIGADEIRO #camilabeatriz", "views": 10**7, "channel_id": "A"},
            {"title": "Brigadeiro de colher #victorfoods", "views": 10**6, "channel_id": "B"},
            {"title": "Batata frita na airfryer", "views": 10**6, "channel_id": "C"},
        ]
        terms = review.viral_terms_from(refs)
        self.assertIn("brigadeiro", terms)
        self.assertIn("batata", terms)
        for noise in ("camilabeatriz", "victorfoods", "manual", "jovem", "anos", "basico"):
            self.assertNotIn(noise, terms)

    def test_weak_channel_terms_discount_viral_terms(self):
        learnings = {"boost_terms": {"frutas": 1.5}, "viral_terms": {"leite": 1.0, "batata": 0.8},
                     "weak_terms": {"leite": -1.0}}
        with tempfile.TemporaryDirectory() as tmp:
            seo = Path(tmp) / "seo"
            seo.mkdir()
            (seo / "learnings-vivaleve.json").write_text(json.dumps(learnings), encoding="utf-8")
            with mock.patch.object(generate_slideshow, "ROOT", Path(tmp)):
                terms = generate_slideshow.load_priority_terms()
        self.assertEqual(terms["leite"], 0.0)
        self.assertEqual(terms["batata"], 0.8)
        self.assertEqual(terms["frutas"], 1.5)


if __name__ == "__main__":
    unittest.main()
