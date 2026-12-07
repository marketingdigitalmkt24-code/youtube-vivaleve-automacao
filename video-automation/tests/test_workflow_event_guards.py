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

    def test_publication_slots_follow_the_dated_schedule(self):
        self.assertIn('cron: "3 10-23,0 * * *"', self.workflow)
        self.assertIn('cron: "33 11,14,17,20,23 * * *"', self.workflow)
        self.assertIn("  schedule:", self.workflow)
        self.assertNotIn("  schedule:", self.dispatcher)
        self.assertIn("def verify_uploaded_video(", self.publisher)
        self.assertIn("YOUTUBE_UPLOAD_VERIFIED:", self.publisher)
        self.assertIn("videos().list", self.publisher)
        self.assertIn('YOUTUBE_UPLOAD_ENABLED: "true"', self.workflow)
        # O horário devido vem da agenda por data (config/schedule.json), com 60 min de tolerância.
        self.assertIn("python video-automation/scripts/next_due_slot.py", self.workflow)
        self.assertIn("python video-automation/scripts/next_due_slot.py", self.dispatcher)
        for slot in ('"08:00"', '"11:00"', '"14:00"', '"16:30"', '"17:00"', '"20:00"'):
            self.assertIn(slot, self.schedule)
        self.assertIn('"from": "2026-12-06"', self.schedule)
        self.assertIn('"from": "2026-12-13"', self.schedule)
        # The one-time 2026-11-30 19:45 test trigger was removed after it ran.
        self.assertNotIn('cron: "45 22 30 11 *"', self.workflow)
        self.assertNotIn("ONE_TIME_1945_TEST", self.workflow)

    def test_all_slots_up_to_twenty_are_forwarded_to_youtube_publisher(self):
        publish_step = self.workflow.split("- name: Validar ou publicar no YouTube", 1)[1]
        self.assertIn('[[ "$VIDEO_SLOT" =~ ^([1-9]|1[0-9]|20)$ ]]', publish_step)
        self.assertNotIn('^[1-6]$', self.workflow)
        archive = (Path(__file__).resolve().parents[2] / "video-automation" / "cloud" / "archive_github_release.py").read_text(encoding="utf-8")
        self.assertIn("not 1 <= slot <= 20", self.publisher)
        self.assertIn("not 1 <= slot <= 20", archive)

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


class HeartbeatOAuthRecoveryTests(unittest.TestCase):
    def test_heartbeat_restarts_after_repeated_oauth_failures(self):
        hb = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "vivaleve-heartbeat.yml").read_text(encoding="utf-8")
        self.assertIn('grep -q "OAUTH_STATUS: falha"', hb)
        self.assertIn('if [ "$oauth_failures" -ge 3 ]; then', hb)
        self.assertIn("always()", hb.split("Disparar a próxima execução do relógio", 1)[1])
