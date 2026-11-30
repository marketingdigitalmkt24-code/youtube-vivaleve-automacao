import sys
import unittest
from pathlib import Path

CLOUD_DIR = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD_DIR))

from publish_youtube_private import select_target_channel


class SelectTargetChannelTests(unittest.TestCase):
    def test_selects_exact_configured_channel(self):
        channels = [
            {"id": "UCwrong", "contentDetails": {"relatedPlaylists": {"uploads": "wrong"}}},
            {"id": "UCY3xA7DHiiD-8gTeVAcWNgg", "contentDetails": {"relatedPlaylists": {"uploads": "target"}}},
        ]
        selected = select_target_channel(channels, "UCY3xA7DHiiD-8gTeVAcWNgg")
        self.assertEqual(selected["id"], "UCY3xA7DHiiD-8gTeVAcWNgg")
        self.assertEqual(selected["contentDetails"]["relatedPlaylists"]["uploads"], "target")

    def test_refuses_when_oauth_returns_another_channel(self):
        with self.assertRaisesRegex(RuntimeError, "No video was uploaded"):
            select_target_channel([{"id": "UCwrong"}], "UCY3xA7DHiiD-8gTeVAcWNgg")

    def test_refuses_missing_expected_channel_id(self):
        with self.assertRaisesRegex(ValueError, "YOUTUBE_CHANNEL_ID"):
            select_target_channel([{"id": "UCwrong"}], "")



class FakeResponse:
    ok = True

    def __init__(self, payload):
        self.payload = payload
        self.text = ""

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def request(self, method, url, timeout=90, **kwargs):
        self.calls.append((method, url))
        page = int(url.rsplit("page=", 1)[1])
        return FakeResponse(self.pages[page - 1])


class MonthlyReleaseLookupTests(unittest.TestCase):
    def test_reuses_existing_draft_release(self):
        from archive_github_release import find_release_by_tag

        draft = {"id": 123, "tag_name": "vivaleve-archive-2026-11", "draft": True}
        session = FakeSession([[draft]])
        found = find_release_by_tag(session, "owner/repo", "vivaleve-archive-2026-11")
        self.assertEqual(found["id"], 123)
        self.assertEqual(len(session.calls), 1)

    def test_prefers_draft_when_duplicate_tags_already_exist(self):
        from archive_github_release import find_release_by_tag

        published = {"id": 100, "tag_name": "vivaleve-archive-2026-11", "draft": False}
        draft = {"id": 101, "tag_name": "vivaleve-archive-2026-11", "draft": True}
        session = FakeSession([[published, draft]])
        found = find_release_by_tag(session, "owner/repo", "vivaleve-archive-2026-11")
        self.assertEqual(found["id"], 101)

    def test_returns_none_when_monthly_release_is_absent(self):
        from archive_github_release import find_release_by_tag

        session = FakeSession([[{"id": 1, "tag_name": "another-release", "draft": True}]])
        self.assertIsNone(find_release_by_tag(session, "owner/repo", "vivaleve-archive-2026-11"))

    def test_prefers_newest_draft_across_all_pages(self):
        from archive_github_release import find_release_by_tag

        older = {"id": 100, "tag_name": "vivaleve-archive-2026-11", "draft": True, "created_at": "2026-11-28T22:16:41Z"}
        newer = {"id": 101, "tag_name": "vivaleve-archive-2026-11", "draft": True, "created_at": "2026-11-28T22:37:22Z"}
        first_page = [older] + [
            {"id": i, "tag_name": f"unrelated-{i}", "draft": True, "created_at": "2026-11-01T00:00:00Z"}
            for i in range(99)
        ]
        session = FakeSession([first_page, [newer]])
        found = find_release_by_tag(session, "owner/repo", "vivaleve-archive-2026-11")
        self.assertEqual(found["id"], 101)
        self.assertEqual(len(session.calls), 2)



    def test_finds_all_duplicate_monthly_releases_across_pages(self):
        from archive_github_release import find_releases_by_tag

        older = {"id": 100, "tag_name": "vivaleve-archive-2026-11", "draft": True}
        newer = {"id": 101, "tag_name": "vivaleve-archive-2026-11", "draft": True}
        first_page = [older] + [
            {"id": i, "tag_name": f"unrelated-{i}", "draft": True}
            for i in range(99)
        ]
        session = FakeSession([first_page, [newer]])
        found = find_releases_by_tag(session, "owner/repo", "vivaleve-archive-2026-11")
        self.assertEqual([item["id"] for item in found], [100, 101])
        self.assertEqual(len(session.calls), 2)

    def test_aggregates_publication_markers_from_every_duplicate_release(self):
        from archive_github_release import list_release_asset_names

        class AssetSession:
            def __init__(self):
                self.calls = []

            def request(self, method, url, timeout=90, **kwargs):
                self.calls.append((method, url))
                release_id = int(url.split("/releases/")[1].split("/")[0])
                payload = {
                    100: [{"name": "facebook-published-2026-11-28-slot-1-vl-c01-r01.json"}],
                    101: [{"name": "youtube-uploaded-2026-11-28-slot-2-vl-c01-r02.json"}],
                }[release_id]
                return FakeResponse(payload)

        session = AssetSession()
        releases = [{"id": 100}, {"id": 101}]
        names = list_release_asset_names(session, "owner/repo", releases)
        self.assertEqual(len(names), 2)
        self.assertIn("facebook-published-2026-11-28-slot-1-vl-c01-r01.json", names)
        self.assertIn("youtube-uploaded-2026-11-28-slot-2-vl-c01-r02.json", names)
        self.assertEqual(len(session.calls), 2)



class FacebookPublicationLedgerTests(unittest.TestCase):
    def test_marker_name_is_stable_for_date_slot_and_recipe(self):
        from publish_facebook_reels import facebook_marker_name

        metadata = {"date": "2026-11-28", "slot": 2, "recipe_id": "vl-c01-r02"}
        self.assertEqual(
            facebook_marker_name(metadata),
            "facebook-published-2026-11-28-slot-2-vl-c01-r02.json",
        )

    def test_existing_marker_skips_duplicate_publication(self):
        from publish_facebook_reels import has_facebook_marker

        marker = "facebook-published-2026-11-28-slot-2-vl-c01-r02.json"
        self.assertTrue(has_facebook_marker({marker, "other.json"}, marker))
        self.assertFalse(has_facebook_marker({"other.json"}, marker))




class YouTubePrivacyDefaultsTests(unittest.TestCase):
    def test_upload_defaults_to_private(self):
        from publish_youtube_private import resolve_privacy_status
        self.assertEqual(resolve_privacy_status(False, False), "private")

    def test_public_upload_requires_explicit_approval(self):
        from publish_youtube_private import resolve_privacy_status
        with self.assertRaisesRegex(PermissionError, "autorização explícita"):
            resolve_privacy_status(True, False)

    def test_public_upload_allowed_only_when_approved(self):
        from publish_youtube_private import resolve_privacy_status
        self.assertEqual(resolve_privacy_status(True, True), "public")


class YouTubeRealUploadSafetyTests(unittest.TestCase):
    def test_real_uploads_are_disabled_without_explicit_gate(self):
        import os
        from unittest.mock import patch
        from publish_youtube_private import require_real_uploads_enabled

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(PermissionError, "desativados"):
                require_real_uploads_enabled()

    def test_real_uploads_require_exact_true_gate(self):
        import os
        from unittest.mock import patch
        from publish_youtube_private import require_real_uploads_enabled

        for value in ("", "false", "1", "yes"):
            with self.subTest(value=value), patch.dict(os.environ, {"YOUTUBE_REAL_UPLOADS_ALLOWED": value}, clear=True):
                with self.assertRaises(PermissionError):
                    require_real_uploads_enabled()
        with patch.dict(os.environ, {"YOUTUBE_REAL_UPLOADS_ALLOWED": "true"}, clear=True):
            require_real_uploads_enabled()

    def test_only_validated_teaser_is_publication_eligible(self):
        from publish_youtube_private import is_publication_eligible

        valid_teaser = {
            "content_type": "recipe_teaser",
            "ebook_cta": True,
            "video_format": "landscape_16_9",
            "video_width": 1920,
            "video_height": 1080,
            "captions_synced": True,
            "full_recipe_disclosed": False,
            "editorial_status": "details_transcribed_pending_editorial_review",
        }
        self.assertTrue(is_publication_eligible(valid_teaser))
        valid_teaser["content_type"] = "full_recipe"
        self.assertFalse(is_publication_eligible(valid_teaser))
        valid_teaser["content_type"] = "recipe_teaser"
        valid_teaser["captions_synced"] = False
        self.assertFalse(is_publication_eligible(valid_teaser))
        self.assertFalse(is_publication_eligible({}))


class YouTubePublicationLedgerTests(unittest.TestCase):
    def test_marker_name_is_stable_for_date_slot_and_recipe(self):
        from publish_youtube_private import youtube_marker_name

        metadata = {"date": "2026-11-28", "slot": 3, "recipe_id": "vl-c01-r02"}
        self.assertEqual(
            youtube_marker_name(metadata),
            "youtube-uploaded-2026-11-28-slot-3-vl-c01-r02.json",
        )

    def test_landscape_video_has_a_separate_publication_marker(self):
        from publish_youtube_private import youtube_marker_name

        metadata = {
            "date": "2026-11-29",
            "slot": 2,
            "recipe_id": "vl-c04-r05",
            "video_format": "landscape_16_9",
        }
        self.assertEqual(
            youtube_marker_name(metadata),
            "youtube-uploaded-2026-11-29-slot-2-vl-c04-r05-landscape.json",
        )

    def test_existing_marker_skips_duplicate_upload(self):
        from publish_youtube_private import has_youtube_marker

        marker = "youtube-uploaded-2026-11-28-slot-3-vl-c01-r02.json"
        self.assertTrue(has_youtube_marker({marker}, marker))
        self.assertFalse(has_youtube_marker(set(), marker))

    def test_invalid_metadata_is_rejected(self):
        from publish_youtube_private import youtube_marker_name

        with self.assertRaisesRegex(ValueError, "ISO date"):
            youtube_marker_name({"date": "28-11-2026", "slot": 4, "recipe_id": ""})


class FakeYouTubeListRequest:
    def __init__(self, payload):
        self.payload = payload

    def execute(self):
        return self.payload


class FakeYouTubePlaylistItems:
    def __init__(self, pages):
        self.pages = pages
        self.tokens = []

    def list(self, part, playlistId, maxResults, pageToken=None):
        self.tokens.append(pageToken)
        index = 0 if pageToken is None else int(pageToken)
        return FakeYouTubeListRequest(self.pages[index])


class FakeYouTube:
    def __init__(self, pages):
        self.items = FakeYouTubePlaylistItems(pages)

    def playlistItems(self):
        return self.items


class YouTubePlaylistRecoveryTests(unittest.TestCase):
    def test_finds_marker_on_later_playlist_page(self):
        from publish_youtube_private import find_uploaded_marker

        marker = "VIVALEVE_UPLOAD_ID:2026-11-28:3:vl-c01-r02"
        youtube = FakeYouTube([
            {"items": [{"snippet": {"description": "other"}}], "nextPageToken": "1"},
            {"items": [{"snippet": {"description": f"internal {marker}", "resourceId": {"videoId": "abc123"}}}]},
        ])
        self.assertEqual(find_uploaded_marker(youtube, "uploads", marker), "abc123")
        self.assertEqual(youtube.items.tokens, [None, "1"])

    def test_returns_none_when_marker_is_absent(self):
        from publish_youtube_private import find_uploaded_marker

        youtube = FakeYouTube([{"items": [{"snippet": {"description": "not this upload"}}]}])
        self.assertIsNone(find_uploaded_marker(youtube, "uploads", "missing-marker"))




class FacebookEditorialGateTests(unittest.TestCase):
    def test_publication_requires_explicit_editorial_approval(self):
        from publish_facebook_reels import is_editorially_approved

        self.assertTrue(is_editorially_approved({"editorial_status": "approved"}))
        self.assertFalse(is_editorially_approved({"editorial_status": "details_transcribed_pending_editorial_review"}))
        self.assertFalse(is_editorially_approved({}))




class FacebookFailClosedReservationTests(unittest.TestCase):
    def setUp(self):
        self.metadata = {"date": "2026-11-28", "slot": 2, "recipe_id": "vl-c01-r02"}

    def test_new_publication_has_no_existing_reservation(self):
        from publish_facebook_reels import facebook_publication_state

        self.assertEqual(facebook_publication_state(set(), self.metadata), "new")

    def test_completed_publication_is_skipped(self):
        from publish_facebook_reels import facebook_marker_name, facebook_publication_state

        marker = facebook_marker_name(self.metadata)
        self.assertEqual(facebook_publication_state({marker}, self.metadata), "published")

    def test_interrupted_publication_reservation_blocks_automatic_retry(self):
        from publish_facebook_reels import facebook_pending_marker_name, facebook_publication_state

        pending = facebook_pending_marker_name(self.metadata)
        self.assertTrue(pending.startswith("facebook-publishing-"))
        self.assertEqual(facebook_publication_state({pending}, self.metadata), "pending")

    def test_completed_marker_takes_precedence_over_stale_reservation(self):
        from publish_facebook_reels import facebook_marker_name, facebook_pending_marker_name, facebook_publication_state

        names = {facebook_marker_name(self.metadata), facebook_pending_marker_name(self.metadata)}
        self.assertEqual(facebook_publication_state(names, self.metadata), "published")


class FacebookReservationPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.metadata = {"date": "2026-11-28", "slot": 2, "recipe_id": "vl-c01-r02"}

    def test_reservation_is_persisted_as_pending_asset_before_publish(self):
        import json
        from unittest.mock import patch
        from publish_facebook_reels import record_facebook_reservation, facebook_pending_marker_name

        release = {"upload_url": "https://uploads.github.com/repos/example/repo/releases/123/assets{?name,label}"}
        with patch("publish_facebook_reels.github_request") as request:
            record_facebook_reservation(object(), release, self.metadata, "page-123")

        args, kwargs = request.call_args
        self.assertEqual(args[1], "POST")
        self.assertIn(facebook_pending_marker_name(self.metadata), args[2])
        payload = json.loads(kwargs["data"].decode("utf-8"))
        self.assertEqual(payload["state"], "publishing")
        self.assertEqual(payload["page_id"], "page-123")
        self.assertEqual(payload["recipe_id"], "vl-c01-r02")

    def test_pending_marker_name_is_distinct_from_published_marker(self):
        from publish_facebook_reels import facebook_marker_name, facebook_pending_marker_name

        self.assertNotEqual(facebook_marker_name(self.metadata), facebook_pending_marker_name(self.metadata))
        self.assertTrue(facebook_pending_marker_name(self.metadata).startswith("facebook-publishing-"))


class FacebookInterruptedPublicationGuardTests(unittest.TestCase):
    def test_pending_reservation_prevents_meta_publish_retry(self):
        import json
        import os
        import tempfile
        from contextlib import ExitStack
        from unittest.mock import patch
        from publish_facebook_reels import main, facebook_pending_marker_name

        metadata = {
            "date": "2026-11-28",
            "slot": 2,
            "recipe_id": "vl-c01-r02",
            "title": "Receita teste",
            "editorial_status": "approved",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "test.mp4"
            video.write_bytes(b"0" * 100_001)
            video.with_suffix(".json").write_text(json.dumps(metadata), encoding="utf-8")
            pending = facebook_pending_marker_name(metadata)
            with ExitStack() as stack:
                stack.enter_context(patch.dict(os.environ, {
                    "FACEBOOK_PUBLISH_ENABLED": "true",
                    "META_PAGE_ID": "page-123",
                    "META_PAGE_ACCESS_TOKEN": "test-token",
                }))
                stack.enter_context(patch("sys.argv", ["publish_facebook_reels.py", "--directory", directory]))
                stack.enter_context(patch("publish_facebook_reels.facebook_release_state", return_value=(object(), {}, {pending})))
                publish_one = stack.enter_context(patch("publish_facebook_reels.publish_one"))
                result = main()

        self.assertEqual(result, 1)
        publish_one.assert_not_called()

if __name__ == "__main__":
    unittest.main()
