import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "affiliate"))

from publish_youtube_private import build_description, description_link  # noqa: E402
from sales_copy import ebook_link  # noqa: E402
import publish_instagram as pi  # noqa: E402

COLECAO = "https://viverleve.site/ebooks/colecao-1000-receitas.html"


class EbookLinkTests(unittest.TestCase):
    def test_normal_video_links_to_its_ebook_page(self):
        meta = {"title": "Omelete de Espinafre", "source_ebook": "colecao-1000-receitas",
                "video_format": "landscape_16_9"}
        description = build_description(meta)
        first = description.splitlines()[0]
        self.assertIn(COLECAO + "?utm_source=youtube", first)
        self.assertEqual(description.count(COLECAO), 2)  # topo e fim
        self.assertNotIn("https://viverleve.site/?utm_source=youtube", description)

    def test_juice_recipe_links_to_juice_ebook(self):
        link = description_link({"source_ebook": "sucos-naturais"})
        self.assertTrue(link.startswith("https://viverleve.site/ebooks/sucos-naturais.html?"))
        self.assertIn("utm_campaign=sucos-naturais", link)

    def test_unknown_ebook_keeps_the_site(self):
        self.assertEqual(ebook_link("vivaleve-original", fallback="https://viverleve.site/?utm_source=youtube"),
                         "https://viverleve.site/?utm_source=youtube")

    def test_open_recipe_links_to_colecao(self):
        self.assertTrue(description_link({"content_type": "open_recipe"}).startswith(COLECAO))


class InstagramRetryTests(unittest.TestCase):
    def test_rate_limit_is_detected(self):
        exc = RuntimeError("Facebook API 403: Application request limit reached (code=4, subcode=2207051, type=X)")
        self.assertTrue(pi.is_rate_limited(exc))
        self.assertFalse(pi.is_rate_limited(RuntimeError("Instagram recusou a mídia: ERROR")))

    def test_retries_after_rate_limit_then_succeeds(self):
        calls = []

        def action():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("Application request limit reached (code=4, subcode=2207051)")
            return "media-1"

        with mock.patch.object(pi.time, "sleep") as sleep:
            self.assertEqual(pi.with_rate_limit_retry(action, "T", waits=(5, 10)), "media-1")
        self.assertEqual(len(calls), 2)
        sleep.assert_called_once_with(5)

    def test_other_errors_are_not_retried(self):
        def action():
            raise RuntimeError("Instagram recusou a mídia: ERROR")

        with mock.patch.object(pi.time, "sleep") as sleep, self.assertRaises(RuntimeError):
            pi.with_rate_limit_retry(action, "T", waits=(5,))
        sleep.assert_not_called()

    def test_polling_backs_off(self):
        states = iter([{"status_code": "IN_PROGRESS"}] * 3 + [{"status_code": "FINISHED"}])
        with mock.patch.object(pi, "graph", side_effect=lambda *a, **k: next(states)), \
                mock.patch.object(pi.time, "sleep") as sleep:
            pi.wait_container("c", "t")
        waits = [c.args[0] for c in sleep.call_args_list]
        self.assertEqual(waits[0], pi.POLL_FIRST)
        self.assertTrue(all(b >= a for a, b in zip(waits, waits[1:])))
        self.assertGreater(waits[-1], waits[0])

    def test_quota_is_read(self):
        with mock.patch.object(pi, "graph", return_value={"data": [{"quota_usage": 7, "config": {"quota_total": 100}}]}):
            self.assertEqual(pi.publishing_quota("ig", "t"), (7, 100))


if __name__ == "__main__":
    unittest.main()
