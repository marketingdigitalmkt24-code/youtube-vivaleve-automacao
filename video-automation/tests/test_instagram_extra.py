import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "affiliate"))

import instagram_extra as ix  # noqa: E402


def schedule(times, vertical=(), opened=()):
    return {"times": [tuple(int(x) for x in t.split(":")) for t in times],
            "vertical": set(vertical), "open": set(opened)}


class InstagramExtraPlanTests(unittest.TestCase):
    def test_fills_day_to_target_without_clashing_with_channel(self):
        sched = schedule(["07:00", "10:00", "13:00", "16:00", "19:00", "21:00"], vertical=(1, 3, 5), opened=(4,))
        channel = ix.channel_formats(sched)
        times = ix.extra_times([m for m, _ in channel], 22 - len(channel))
        self.assertEqual(len(times), 16)
        self.assertEqual(len(set(times)), 16)
        for m in times:
            self.assertTrue(ix.FIRST <= m <= ix.LAST)
            self.assertTrue(all(abs(m - t) >= 15 for t, _ in channel))

    def test_formats_are_balanced_and_interleaved(self):
        sched = schedule(["07:00", "10:00", "13:00", "16:00", "19:00", "21:00"], vertical=(1, 3, 5), opened=(4,))
        channel = ix.channel_formats(sched)
        times = ix.extra_times([m for m, _ in channel], 16)
        formats = ix.balance_formats(channel, times, 22)
        timeline = sorted(channel + list(zip(times, formats)))
        counts = {f: sum(1 for _, x in timeline if x == f) for f in (ix.REELS, ix.CAROUSEL, ix.IMAGE)}
        self.assertEqual(sum(counts.values()), 22)
        self.assertTrue(all(6 <= c <= 8 for c in counts.values()), counts)
        repeats = sum(1 for a, b in zip(timeline, timeline[1:]) if a[1] == b[1])
        self.assertLessEqual(repeats, 2)

    def test_plan_from_config_reaches_22_posts(self):
        for day in (date(2026, 12, 18), date(2027, 6, 1)):
            plan = ix.day_plan(day, {"enabled": True, "daily_target": 22})
            from schedule_config import schedule_for
            self.assertEqual(len(plan) + len(schedule_for(day)["times"]), 22)
            self.assertEqual([p["index"] for p in plan], list(range(1, len(plan) + 1)))

    def test_disabled_config_makes_no_extras(self):
        self.assertEqual(ix.day_plan(date(2026, 12, 18), {"enabled": False, "daily_target": 22}), [])

    def test_due_extra_picks_oldest_pending_inside_window(self):
        plan = [{"index": 1, "minute": 450}, {"index": 2, "minute": 540}, {"index": 3, "minute": 600}]
        self.assertEqual(ix.due_extra(plan, 560, set()), 1)
        self.assertEqual(ix.due_extra(plan, 560, {1}), 2)
        self.assertEqual(ix.due_extra(plan, 560, {1, 2}), 0)
        self.assertEqual(ix.due_extra(plan, 800, {2, 3}), 0)  # x01 passou da janela de recuperação

    def test_ledger_marker_round_trip(self):
        name = ix.marker_name("2026-12-18", 7, "col-0001")
        self.assertEqual(name, "instagram-extra-uploaded-2026-12-18-x07-col-0001.json")
        names = {name, "instagram-uploaded-2026-12-18-slot-7-col-0001.json",
                 ix.marker_name("2026-12-18", 8, "c", test=True), ix.marker_name("2026-12-17", 9, "c")}
        self.assertEqual(ix.published_indexes(names, "2026-12-18"), {7})

    def test_extra_recipes_skip_channel_recipes(self):
        recipes = [{"id": f"r{i}"} for i in range(50)]
        first = next(ix.extra_recipe_candidates(recipes, date(2026, 12, 18), 1, set()))
        other = next(ix.extra_recipe_candidates(recipes, date(2026, 12, 18), 1, {first["id"]}))
        self.assertNotEqual(first["id"], other["id"])
        a = next(ix.extra_recipe_candidates(recipes, date(2026, 12, 18), 1, set()))["id"]
        b = next(ix.extra_recipe_candidates(recipes, date(2026, 12, 18), 2, set()))["id"]
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
