import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
import archive_github_release as agr


class ArchiveRolloverTests(unittest.TestCase):
    """15/12/2026: o arquivo de dezembro chegou a 1.000 arquivos e travou todas as publicações."""

    def test_parts_share_the_month(self):
        self.assertTrue(agr.tag_matches("vivaleve-archive-2026-12", "vivaleve-archive-2026-12"))
        self.assertTrue(agr.tag_matches("vivaleve-archive-2026-12-p2", "vivaleve-archive-2026-12"))
        self.assertFalse(agr.tag_matches("vivaleve-archive-2026-11", "vivaleve-archive-2026-12"))
        self.assertFalse(agr.tag_matches("vivaleve-archive-2026-12-x", "vivaleve-archive-2026-12"))

    def test_newest_part_is_chosen(self):
        releases = [{"tag_name": "vivaleve-archive-2026-12", "draft": True, "created_at": "2026-12-01"},
                    {"tag_name": "vivaleve-archive-2026-12-p2", "draft": True, "created_at": "2026-12-15"}]
        with mock.patch.object(agr, "find_releases_by_tag", return_value=releases):
            self.assertEqual(agr.find_release_by_tag(None, "r", "vivaleve-archive-2026-12")["tag_name"],
                             "vivaleve-archive-2026-12-p2")

    def test_full_release_opens_next_part(self):
        full = {"tag_name": "vivaleve-archive-2026-12", "draft": True, "created_at": "2026-12-01", "id": 1}
        created = {}

        def fake_request(session, method, url, json=None, **kw):
            created.update(json)
            return mock.Mock(json=lambda: {"id": 2, "tag_name": json["tag_name"], "draft": True,
                                           "upload_url": "u{?name}"})

        with mock.patch.object(agr, "find_release_by_tag", return_value=full), \
                mock.patch.object(agr, "list_release_asset_names", return_value={f"a{i}" for i in range(1000)}), \
                mock.patch.object(agr, "request", side_effect=fake_request):
            release = agr.writable_release(None, "r", "vivaleve-archive-2026-12", "2026-12")
        self.assertEqual(release["tag_name"], "vivaleve-archive-2026-12-p2")
        self.assertTrue(created["draft"])

    def test_release_with_room_is_reused(self):
        part = {"tag_name": "vivaleve-archive-2026-12-p2", "draft": True, "id": 2}
        with mock.patch.object(agr, "find_release_by_tag", return_value=part), \
                mock.patch.object(agr, "list_release_asset_names", return_value={"a", "b"}), \
                mock.patch.object(agr, "request", side_effect=AssertionError("não deve criar")):
            self.assertEqual(agr.writable_release(None, "r", "vivaleve-archive-2026-12", "2026-12")["id"], 2)


if __name__ == "__main__":
    unittest.main()
