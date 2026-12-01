""""Regression tests for the public VivaLeve automation workflow."""

import unittest
from pathlib import Path


class WorkflowEventGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2]
        cls.workflow = (root / ".github" / "workflows" / "vivaleve-cloud-videos.yml").read_text(encoding="utf-8")
        cls.dispatcher = (root / ".github" / "workflows" / "vivaleve-schedule-dispatcher.yml").read_text(encoding="utf-8")
        cls.schedule = (root / "video-automation" / "config" / "schedule.json").read_text(encoding="utf-8")
        cls.publisher = (root / "video-automation" / "cloud" / "publish_youtube_private.py").read_text(encoding="utf-8")

    def test_six_daily_brasilia_publication_slots_are_scheduled(self):
        self.assertIn('cron: "3 11 * * *"', self.workflow)
        self.assertIn("  schedule:", self.workflow)
        self.assertNotIn("  schedule:", self.dispatcher)
        self.assertIn("def verify_uploaded_video(", self.publisher)
        self.assertIn("YOUTUBE_UPLOAD_VERIFIED:", self.publisher)
        self.assertIn("videos().list", self.publisher)
        self.assertIn('YOUTUBE_UPLOAD_ENABLED: "true"', self.workflow)
        self.assertIn('times = [(8,0),(11,0),(14,0),(16,30),(17,0),(20,0)]', self.workflow)
        for slot in ('"08:00"', '"11:00"', '"14:00"', '"16:30"', '"17:00"', '"20:00"'):
            self.assertIn(slot, self.schedule)
        self.assertIn('"daily_videos": 6', self.schedule)
        self.assertIn("<= 60", self.workflow)
        self.assertIn("due.sort(key=lambda item: item[1], reverse=True)", self.workflow)
        # The one-time 2026-11-30 19:45 test trigger was removed after it ran.
        self.assertNotIn('cron: "45 22 30 11 *"', self.workflow)
        self.assertNotIn("ONE_TIME_1945_TEST", self.workflow)

    def test_all_six_slots_are_forwarded_to_youtube_publisher(self):
        publish_step = self.workflow.split("- name: Validar ou publicar no YouTube", 1)[1]
        self.assertIn('[[ "$VIDEO_SLOT" =~ ^[1-6]$ ]]', publish_step)
        self.assertNotIn('[[ "$VIDEO_SLOT" =~ ^[1-3]$ ]]', publish_step)
        archive = (Path(__file__).resolve().parents[2] / "video-automation" / "cloud" / "archive_github_release.py").read_text(encoding="utf-8")
        self.assertIn("slot not in (1, 2, 3, 4, 5, 6)", self.publisher)
        self.assertIn("slot not in (1, 2, 3, 4, 5, 6)", archive)

    def test_public_repo_never_stores_private_catalog_or_video_artifacts(self):
        # Somente arquivos de dados do catálogo saem do repositório privado.
        self.assertIn("sparse-checkout: |\n            video-automation/data/recipes.json\n"
                      "            video-automation/data/extra/*.json\n", self.workflow)
        gitignore = (Path(__file__).resolve().parents[2] / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("video-automation/data/recipes.json", gitignore)
        self.assertIn("video-automation/data/extra/", gitignore)
        self.assertIn("private-source/video-automation/data/recipes.json", self.workflow)
        self.assertIn("actions/upload-artifact@v4", self.workflow)
        self.assertIn("retention-days: 7", self.workflow)
        self.assertIn("Disponibilizar vídeo para revisão", self.workflow)
        self.assertNotIn("publicly accessible", self.workflow.lower())

    def test_manual_runs_default_to_dry_run_and_no_publication(self):
        self.assertIn("default: true", self.workflow)
        self.assertIn("default: false", self.workflow)
        self.assertIn('INPUT_DRY_RUN', self.workflow)
        self.assertIn('INPUT_PUBLISH_PUBLIC', self.workflow)

    def test_private_archive_uses_separate_private_repository_token(self):
        self.assertIn("VIVALEVE_PRIVATE_REPOSITORY", self.workflow)
        self.assertIn("VIVALEVE_SOURCE_TOKEN", self.workflow)
        self.assertIn("archive_github_release.py", self.workflow)
