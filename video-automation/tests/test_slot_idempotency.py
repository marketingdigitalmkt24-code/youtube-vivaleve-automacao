"""Proteção contra duplicidade por horário e isolamento de testes privados (VivaLeve)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))

from publish_youtube_private import ledger_marker_name, slot_already_published  # noqa: E402

META = {"date": "2026-12-01", "slot": 3, "recipe_id": "vl-c01-r05", "video_format": "landscape_16_9"}


class SlotIdempotencyTests(unittest.TestCase):
    def test_public_marker_keeps_existing_ledger_format(self):
        self.assertEqual(ledger_marker_name(META, "public"),
                         "youtube-uploaded-2026-12-01-slot-3-vl-c01-r05-landscape.json")

    def test_private_test_marker_never_occupies_production_slot(self):
        name = ledger_marker_name(META, "private")
        self.assertTrue(name.startswith("youtube-private-test-"))
        self.assertIsNone(slot_already_published({name}, META))

    def test_other_recipe_in_same_slot_blocks_second_public_upload(self):
        existing = {"youtube-uploaded-2026-12-01-slot-3-vl-c09-r01-landscape.json"}
        self.assertEqual(slot_already_published(existing, META), next(iter(existing)))

    def test_slot_prefix_does_not_confuse_other_slots_or_dates(self):
        existing = {"youtube-uploaded-2026-12-01-slot-30-x.json", "youtube-uploaded-2026-12-02-slot-3-x.json"}
        self.assertIsNone(slot_already_published(existing, META))

    def test_publisher_records_ledger_before_verification_and_tolerates_thumbnail(self):
        source = (Path(__file__).resolve().parents[1] / "cloud" / "publish_youtube_private.py").read_text(encoding="utf-8")
        body = source.split("upload_request.execute()", 1)[1]
        self.assertLess(body.index("record_youtube_upload("), body.index("verify_uploaded_video("))
        self.assertIn("YOUTUBE_THUMBNAIL_WARNING", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
