import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))

from trend_discovery import _duration_seconds, _hook_type, _norm


class TrendDiscoveryTests(unittest.TestCase):
    def test_duration_parser_handles_shorts(self):
        self.assertEqual(_duration_seconds("PT1M23S"), 83)
        self.assertEqual(_duration_seconds("PT45S"), 45)

    def test_hook_patterns_are_classified(self):
        self.assertEqual(_hook_type("O truque que ninguém te conta"), "curiosity")
        self.assertEqual(_hook_type("Todo mundo está fazendo essa receita"), "social_proof")
        self.assertEqual(_hook_type("Receita pronta em 5 minutos"), "speed")
        self.assertEqual(_hook_type("Receita simples de hoje"), "direct_recipe")

    def test_text_normalization_removes_accents(self):
        self.assertEqual(_norm("Receita saudável"), "receita saudavel")


if __name__ == "__main__":
    unittest.main()
