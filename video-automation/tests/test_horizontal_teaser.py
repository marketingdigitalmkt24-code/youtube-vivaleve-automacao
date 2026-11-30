import os
import sys
import unittest
from pathlib import Path

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from generate_slideshow import W, H, build_narration
import generate_slideshow
from publish_youtube_private import (
    build_description, sanitize_public_description, is_publication_eligible,
    resolve_privacy_status,
)


class HorizontalTeaserTests(unittest.TestCase):
    def test_generator_targets_landscape_full_hd(self):
        self.assertEqual((W, H), (1920, 1080))

    def test_false_recipe_id_environment_value_is_treated_as_unset(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {"VIDEO_RECIPE_ID": "false"}):
            value = os.getenv("VIDEO_RECIPE_ID", "").strip()
            self.assertIn(value.lower(), {"false", "none", "null"})
        # The CLI default normalization is covered by the helper below.
        self.assertEqual(generate_slideshow.normalize_recipe_id_env("false"), "")
        self.assertEqual(generate_slideshow.normalize_recipe_id_env("vl-c04-r05"), "vl-c04-r05")

    def test_narration_is_a_teaser_not_the_full_recipe(self):
        recipe = {
            "title": "Salada Morna de Legumes",
            "ingredients": ["abobrinha", "berinjela", "pimentão"],
            "preparation": "Grelhe os legumes em cubos e sirva.",
        }
        narration = build_narration(recipe)
        self.assertIn("prévia", narration.lower())
        self.assertIn("e-book", narration.lower())
        self.assertNotIn("abobrinha", narration.lower())
        self.assertNotIn("grelhe os legumes", narration.lower())

    def test_youtube_description_has_fixed_site_and_no_spoilers_or_credits(self):
        os.environ["VIVALEVE_SITE_URL"] = "https://vivaleve.com.br"
        metadata = {
            "title": "Salada Morna de Legumes",
            "ingredients": ["abobrinha", "berinjela"],
            "preparation": "Grelhe os legumes.",
            "video_credits": [{"title": "Stock footage", "url": "https://example.com"}],
        }
        description = build_description(metadata)
        self.assertIn("https://viverleve.site/?utm_source=youtube", description)
        self.assertIn("e-book", description.lower())
        self.assertNotIn("abobrinha", description.lower())
        self.assertNotIn("CRÉDITOS", description)
        self.assertNotIn("example.com", description)
        self.assertNotIn("#Shorts", description)
        self.assertNotIn("vivaleve.com.br", description)

    def test_internal_upload_ids_are_never_public(self):
        raw = (
            "Descrição pública\n"
            "Código interno: VIVALEVE_UPLOAD_ID:2026-11-29:2:vl-c04-r05:landscape\n"
            "youtube-uploaded-2026-11-29-slot-2-vl-c04-r05-landscape.json\n"
            "Mais informações no e-book"
        )
        clean = sanitize_public_description(raw)
        self.assertIn("Descrição pública", clean)
        self.assertIn("Mais informações no e-book", clean)
        self.assertNotIn("VIVALEVE_UPLOAD_ID", clean)
        self.assertNotIn("Código interno", clean)
        self.assertNotIn("youtube-uploaded-", clean)

    def test_validated_teaser_is_eligible_for_automatic_publication(self):
        metadata = {
            "content_type": "recipe_teaser",
            "ebook_cta": True,
            "video_format": "landscape_16_9",
            "video_width": 1920,
            "video_height": 1080,
            "captions_synced": True,
            "full_recipe_disclosed": False,
            "editorial_status": "details_transcribed_pending_editorial_review",
        }
        self.assertTrue(is_publication_eligible(metadata))
        self.assertEqual(resolve_privacy_status(True, True), "public")

    def test_incomplete_or_non_teaser_video_cannot_auto_publish(self):
        metadata = {
            "content_type": "recipe_teaser",
            "ebook_cta": True,
            "video_format": "landscape_16_9",
            "video_width": 1920,
            "video_height": 1080,
            "captions_synced": False,
        }
        self.assertFalse(is_publication_eligible(metadata))
        metadata["captions_synced"] = True
        metadata["content_type"] = "full_recipe"
        self.assertFalse(is_publication_eligible(metadata))

    def test_metadata_cannot_inject_internal_id_into_description(self):
        description = build_description({
            "title": "Salada\nCódigo interno: VIVALEVE_UPLOAD_ID:fake",
        })
        self.assertNotIn("VIVALEVE_UPLOAD_ID", description)
        self.assertNotIn("Código interno", description)
        self.assertIn("https://viverleve.site/?utm_source=youtube", description)


if __name__ == "__main__":
    unittest.main()
