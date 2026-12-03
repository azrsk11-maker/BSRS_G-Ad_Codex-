from copy import deepcopy
import unittest

from assess_contact_windows import assess
from check_ads_settings_readback import read_plan
from check_staffed_schedules import DAYS


class ContactWindowReviewTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.applied = read_plan()
        self.preview = {
            "account_id": self.plan["account_id"],
            "time_zone": "Asia/Dubai",
            "status": "LOCAL_PREVIEW_AWAITING_SCOPED_APPROVAL",
            "provider_preview_run": False,
            "provider_changed": False,
            "expected_interval_additions": 28,
            "preserve_uae_campaign_id": "24372566774",
            "staged_aggregate_average_daily_budget_aed": 2500,
            "weekly_intervals": [{"day": day, "start": "10:00", "end": "19:00", "bid_adjustment_percent": 0}
                                 for day in DAYS],
            "proposed_campaigns": [{"market": row["country"], "campaign_id": row["id"], "campaign_name": row["name"],
                                    "existing_interval_count": 0, "interval_count": 7}
                                   for row in self.applied["campaigns"] if row["country"] != "AE"],
        }

    def test_conditional_window_does_not_change_approved_schedule_or_budget(self):
        result = assess(self.plan, self.applied, self.preview)
        self.assertEqual(result["planned_staff_shift"], ["10:00", "19:00"])
        self.assertEqual(result["aggregate_average_daily_budget_aed"], 2500)
        self.assertEqual(result["daily_enquiry_target"], 345)
        self.assertIs(result["approved_schedule_changed"], False)
        self.assertIs(result["campaign_mutation_authorized"], False)
        self.assertIs(result["jurisdiction_and_callback_scope_confirmed"], False)
        window = result["scenario_if_marketing_rules_apply"]
        self.assertEqual(window["full_first_contact_target_window"], ["10:00", "17:30"])
        self.assertEqual(window["shorter_remaining_window"], ["17:30", "18:00"])
        self.assertEqual(window["outside_covered_contact_window"], ["18:00", "19:00"])
        self.assertEqual(window["campaign_minutes_per_week_without_full_target_window"], 3150)
        self.assertEqual(window["campaign_minutes_per_week_with_no_remaining_covered_call_window"], 2100)
        self.assertEqual(window["uniform_target_per_covered_contact_hour"], 43.125)

    def test_different_account_or_applied_preview_rejected(self):
        for key, value in (("account_id", "000-000-0000"), ("provider_changed", True), ("provider_preview_run", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                assess(self.plan, self.applied, self.preview | {key: value})

    def test_different_week_or_market_rows_rejected(self):
        incorrect = deepcopy(self.preview)
        incorrect["weekly_intervals"][0]["end"] = "18:00"
        with self.assertRaisesRegex(ValueError, "Different staffed week"):
            assess(self.plan, self.applied, incorrect)
        incorrect = deepcopy(self.preview)
        incorrect["proposed_campaigns"][0]["campaign_id"] = self.preview["preserve_uae_campaign_id"]
        with self.assertRaisesRegex(ValueError, "Different preview scope"):
            assess(self.plan, self.applied, incorrect)


if __name__ == "__main__":
    unittest.main()
