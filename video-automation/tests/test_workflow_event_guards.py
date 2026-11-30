""""Regression tests for the public VivaLeve automation workflow."""

import unittest
from pathlib import Path


class WorkflowEventGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2]
        cls.workflow = (root / ".github" / "workflows" / "vivaleve-cloud-videos.yml").read_text(encoding="utf-8")
        cls.schedule = (root / "video-automation" / "config" / "schedule.json").read_text(encoding="utf-8")

    def test_schedule_is_paused_but_brasilia_slots_are_preserved(self):
        self.assertIn('# Agendamento automático será reativado após o teste manual dry-run.', self.workflow)
        self.assertNotIn('    - cron: "0 12,16,22 * * *"', self.workflow)
        for slot in ('"09:00"', '"13:00"', '"19:00"'):
            self.assertIn(slot, self.schedule)

    def test_public_repo_never_stores_private_catalog_or_video_artifacts(self):
        self.assertIn("sparse-checkout: video-automation/data/recipes.json", self.workflow)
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
