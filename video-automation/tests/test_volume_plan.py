import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))

import schedule_config  # noqa: E402
import volume_plan as vp  # noqa: E402

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def video(day_offset, views, hour=15, privacy="public"):
    published = (NOW - timedelta(days=day_offset)).replace(hour=hour)
    return {"snippet": {"publishedAt": published.isoformat().replace("+00:00", "Z")},
            "statistics": {"viewCount": str(views)}, "status": {"privacyStatus": privacy}}


class LayoutTest(unittest.TestCase):
    def test_every_candidate_fits_the_hourly_cron_grid(self):
        for count in vp.CANDIDATES:
            layout = vp.day_layout(count)
            self.assertEqual(len(layout["publish_times"]), count)
            self.assertEqual(len(set(layout["publish_times"])), count)
            self.assertTrue(all(t.endswith(":00") and "07:00" <= t <= "21:00" for t in layout["publish_times"]))
            self.assertEqual(len(layout["open_recipe_slots"]), 1)
            self.assertNotIn(layout["open_recipe_slots"][0], layout["vertical_slots"])
            self.assertGreater(len(layout["vertical_slots"]), count / 2)


class AnalyzeTest(unittest.TestCase):
    def test_groups_days_by_count_and_skips_young_and_private(self):
        videos = [video(5, 100) for _ in range(6)] + [video(4, 50) for _ in range(10)]
        videos += [video(1, 999), video(5, 999, privacy="private")]
        result = vp.analyze(videos, NOW)
        self.assertEqual(result["buckets"]["6"]["days"], 1)
        self.assertEqual(result["buckets"]["10"]["days"], 1)
        self.assertAlmostEqual(result["buckets"]["6"]["mean_daily_views"], 6 * 100 / 4.875, places=0)
        self.assertNotIn(NOW.date().isoformat(), result["days"])


class ChoosePlanTest(unittest.TestCase):
    def test_explores_unmeasured_counts_without_repeating_days(self):
        plan = vp.choose_plan({"buckets": {}}, date(2026, 12, 13), previous=6)
        values = list(plan.values())
        self.assertEqual(set(values), set(vp.CANDIDATES))
        self.assertNotEqual(values[0], 6)
        self.assertTrue(all(a != b for a, b in zip(values, values[1:])))

    def test_exploits_best_count_once_all_are_measured(self):
        buckets = {str(c): {"days": 5, "mean_daily_views": float(s)}
                   for c, s in zip(vp.CANDIDATES, [10, 30, 90, 40, 20])}
        values = list(vp.choose_plan({"buckets": buckets}, date(2026, 12, 13)).values())
        self.assertEqual(values.count(10), 3)          # melhor quantidade: 3 de 7 dias
        self.assertEqual(values.count(12), 2)          # 2ª melhor: 2 dias
        self.assertTrue(all(a != b for a, b in zip(values, values[1:])))

    def test_update_never_rewrites_today(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps({"days": {"2026-12-12": 10, "2026-12-13": 6}}))
            data = vp.update_plan({"buckets": {}}, date(2026, 12, 12), path)
            self.assertEqual(data["days"]["2026-12-12"], 10)
            self.assertEqual(len(data["days"]), 8)
            self.assertNotEqual(data["days"]["2026-12-13"], 10)


class ScheduleIntegrationTest(unittest.TestCase):
    def test_planned_day_overrides_schedule_json(self):
        with mock.patch.object(vp, "planned_count", return_value=8):
            day = schedule_config.schedule_for(date(2030, 1, 1))
        self.assertEqual(len(day["times"]), 8)

    def test_unplanned_day_uses_schedule_json(self):
        with mock.patch.object(vp, "planned_count", return_value=None):
            day = schedule_config.schedule_for(date(2030, 1, 1))
        self.assertEqual(len(day["times"]), 15)


if __name__ == "__main__":
    unittest.main()
