import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "seo"))
from schedule_config import due_slot, schedule_for
from generate_slideshow import recipe_score, select_recipe_for_slot
from title_style import catchy_title, viral_hook
from seo_performance_review import viral_terms_from

SP = ZoneInfo("America/Sao_Paulo")


class ScheduleRampTests(unittest.TestCase):
    def test_ramp_changes_only_at_midnight(self):
        self.assertEqual(len(schedule_for(date(2026, 12, 5))["times"]), 6)
        week1 = schedule_for(date(2026, 12, 6))
        self.assertEqual(len(week1["times"]), 10)
        self.assertEqual(len(week1["vertical"]), 7)  # 3 normais + 7 Shorts
        # Data fora do volume_plan.json (que o seo-review reescreve todo dia): vale a agenda base de 15/dia.
        week2 = schedule_for(date(2027, 6, 1))
        self.assertEqual(len(week2["times"]), 15)
        self.assertEqual(len(week2["vertical"]), 10)  # 5 normais + 10 Shorts

    def test_formats_alternate_through_the_day(self):
        for day in (date(2026, 12, 6), date(2026, 12, 13)):
            plan = schedule_for(day)
            kinds = ["S" if s in plan["vertical"] else "H" for s in range(1, len(plan["times"]) + 1)]
            self.assertNotIn("HH", "".join(kinds), day)
            self.assertNotIn("SSS", "".join(kinds), day)

    def test_due_slot_window(self):
        self.assertEqual(due_slot(datetime(2026, 12, 6, 8, 40, tzinfo=SP)), ("2026-12-06", 2))
        self.assertEqual(due_slot(datetime(2026, 12, 6, 6, 30, tzinfo=SP)), ("2026-12-06", 0))
        self.assertEqual(due_slot(datetime(2026, 12, 5, 16, 45, tzinfo=SP)), ("2026-12-05", 4))


class PriorityRotationTests(unittest.TestCase):
    RECIPES = [{"id": f"r{i}", "title": t} for i, t in enumerate(
        ["Sopa de lentilha", "Smoothie de banana", "Salada verde", "Bowl de chia", "Omelete simples",
         "Suco de laranja", "Panqueca de banana", "Tapioca", "Wrap de frango", "Mingau de aveia"])]

    def test_each_slot_picks_from_its_own_pair_without_repeats(self):
        priority = {"banana": 1.0, "chia": 0.8}
        day = date(2026, 12, 7)
        picks = [select_recipe_for_slot(self.RECIPES, day, s, 5, priority)["id"] for s in range(1, 6)]
        self.assertEqual(len(set(picks)), 5)

    def test_score_counts_priority_terms(self):
        self.assertGreater(recipe_score({"title": "Smoothie de Banana"}, {"banana": 1.0}), 0)
        self.assertEqual(recipe_score({"title": "Sopa"}, {"banana": 1.0}), 0)


class ViralSignalTests(unittest.TestCase):
    REFS = [
        {"title": "Panqueca de banana fit em 5 minutos", "views": 900000, "hook_type": "speed",
         "viral_score": 20, "matched_recipe_terms": ["banana"]},
        {"title": "Panqueca de banana que todo mundo ama", "views": 300000, "hook_type": "social_proof",
         "viral_score": 5, "matched_recipe_terms": []},
        {"title": "Bolo de banana sem farinha", "views": 120000, "hook_type": "direct_recipe",
         "viral_score": 3, "matched_recipe_terms": []},
    ]

    def test_hook_and_title(self):
        hook = viral_hook(self.REFS)
        self.assertEqual(hook, "Fácil e Rápida")
        title = catchy_title("Panqueca de banana", ["aveia", "ovos"], vertical=True, hook="Fica Perfeito", hook_first=True)
        self.assertEqual(title, "Panqueca de Banana 🥞 Fica Perfeito | VivaLeve")

    def test_viral_terms_repeat_and_skip_banned(self):
        terms = viral_terms_from(self.REFS + [{"title": "Suco detox de banana", "views": 50000}])
        self.assertIn("banana", terms)
        self.assertIn("panqueca", terms)
        self.assertNotIn("detox", terms)
        self.assertNotIn("minutos", terms)


if __name__ == "__main__":
    unittest.main()
