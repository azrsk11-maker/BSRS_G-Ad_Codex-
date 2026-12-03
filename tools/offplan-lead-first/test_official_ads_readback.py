"""Synthetic official MCP rows only. These fixtures are never sent to Google."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_ads_settings_readback import FORMAT, read_plan
import check_official_ads_readback as readback


class OfficialAdsReadbackTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        plan, applied = read_plan()
        pools = [(int(row["id"]), row["name"], row["average_daily_budget_AED"], "Paused")
                 for row in applied["campaigns"]]
        other = [(21000000000 + position, f"Synthetic {position}", 10, "Paused" if position < 16 else "Removed")
                 for position in range(19)]
        self.campaigns = []
        reference_campaigns = []
        for position, (identifier, name, amount, state) in enumerate(pools + other):
            budget = f"customers/{readback.CUSTOMER}/campaignBudgets/{10000 + position}"
            self.campaigns.append({
                "customer.id": int(readback.CUSTOMER), "customer.currency_code": "AED",
                "campaign.id": identifier, "campaign.name": name,
                "campaign.resource_name": f"customers/{readback.CUSTOMER}/campaigns/{identifier}",
                "campaign.status": state.upper(), "campaign.campaign_budget": budget,
                "campaign_budget.resource_name": budget, "campaign_budget.amount_micros": amount * 1_000_000,
                "campaign_budget.period": "DAILY",
            })
            reference_campaigns.append({
                "campaign_id": str(identifier), "campaign_name": name, "campaign_state": state,
                "daily_amount_display": f"AED{amount:,.2f}/day",
            })
        self.action = [readback.ACTION_FIELDS.copy()]
        self.reference, self.reference_pin = self.save("synthetic-reference", {
            "account_id": plan["account_id"], "no_ads_running": True, "capture": FORMAT,
            "captured_at_utc": "2026-11-27 17:40:19 UTC",
            "observed_campaign_states": {"Paused": 21, "Removed": 3}, "campaigns": reference_campaigns,
        })

    def save(self, name, document):
        encoded = json.dumps(document).encode("utf-8")
        path = self.directory / (name + ".json")
        path.write_bytes(encoded)
        return path, sha256(encoded).hexdigest()

    def verify(self, campaign_pin=None, reference_pin=None):
        campaigns, actual_pin = self.save("synthetic-campaigns", self.campaigns)
        action, action_pin = self.save("synthetic-action", self.action)
        with patch.object(readback, "REFERENCE_SHA256", reference_pin or self.reference_pin):
            return readback.verify(campaigns, campaign_pin or actual_pin, action, action_pin, self.reference)

    def test_two_customer_scoped_queries_include_an_unfiltered_uncapped_roster(self):
        pack = readback.query_pack()
        self.assertEqual(set(pack), {"campaigns", "conversion_action"})
        for request in pack.values():
            args = request["arguments"]
            self.assertEqual(request["name"], "search_search")
            self.assertEqual(args["customer_id"], "5730384686")
            self.assertNotIn("login_customer_id", args)
            self.assertNotIn("limit", args)
        self.assertNotIn("conditions", pack["campaigns"]["arguments"])
        self.assertEqual(pack["conversion_action"]["arguments"]["conditions"], ["conversion_action.id = 7873290954"])

    def test_exact_roster_budgets_and_action_are_configuration_only(self):
        self.campaigns.reverse()
        result = self.verify()
        assignments = result["assignments"]
        self.assertEqual(result["campaigns_compared"], 24)
        self.assertEqual(result["configured_average_daily_budget_aed"], 2500)
        self.assertNotEqual(assignments["DE"]["budget_resource_name"], assignments["TW"]["budget_resource_name"])
        self.assertEqual(assignments["DE"]["amount_micros"], assignments["TW"]["amount_micros"])
        self.assertEqual(assignments["AE"]["nonremoved_attached_campaign_ids"], ["24372566774"])
        for field in ("authenticated_capture_verified", "provider_action_health_verified", "actual_serving_verified",
                      "launch_authorized"):
            self.assertFalse(result[field])

    def test_binary_digest_mismatches_hold_both_roster_and_raw_inputs(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.verify(campaign_pin="0" * 64)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.verify(reference_pin="0" * 64)
        campaigns, campaign_pin = self.save("synthetic-campaigns", self.campaigns)
        action, _ = self.save("synthetic-action", self.action)
        with patch.object(readback, "REFERENCE_SHA256", self.reference_pin), self.assertRaisesRegex(ValueError, "SHA-256"):
            readback.verify(campaigns, campaign_pin, action, "0" * 64, self.reference)

    def test_exact_identity_state_and_count_hold(self):
        original = self.campaigns[0].copy()
        self.campaigns[0] = self.campaigns[1].copy()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.verify()
        for field, value, message in (
            ("campaign.id", 21000010000, "Unexpected"),
            ("campaign.id", str(original["campaign.id"]), "Unexpected"),
            ("campaign.resource_name", "customers/1111111111/campaigns/24372566774", "account"),
            ("customer.currency_code", "USD", "currency"),
            ("campaign.status", "ENABLED", "state"),
        ):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, message):
                self.campaigns[0] = original | {field: value}
                self.verify()
        self.campaigns.pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.verify()

    def test_budget_must_be_daily_correctly_joined_and_exclusively_attached(self):
        original = self.campaigns[0].copy()
        budget = original["campaign.campaign_budget"]
        for key, value in (
            ("campaign_budget.amount_micros", "1000000000"),
            ("campaign_budget.amount_micros", 1_100_000_000),
            ("campaign_budget.period", "CUSTOM_PERIOD"),
            ("campaign_budget.resource_name", self.campaigns[1]["campaign_budget.resource_name"]),
        ):
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "budget"):
                self.campaigns[0] = original | {key: value}
                self.verify()
        self.campaigns[0] = original
        self.campaigns[5]["campaign.campaign_budget"] = budget
        with self.assertRaisesRegex(ValueError, "budget"):
            self.verify()
        self.campaigns[5]["campaign.campaign_budget"] = f"customers/{readback.CUSTOMER}/campaignBudgets/99999"
        self.campaigns[-1]["campaign.campaign_budget"] = budget
        self.assertEqual(self.verify()["assignments"]["AE"]["nonremoved_attached_campaign_ids"], ["24372566774"])

    def test_action_drift_holds_even_when_numeric_values_compare_equal(self):
        original = self.action[0].copy()
        for field, value in (
            ("conversion_action.id", str(readback.ACTION)),
            ("conversion_action.owner_customer", "customers/1111111111"),
            ("conversion_action.status", "REMOVED"),
            ("conversion_action.type", "GOOGLE_ANALYTICS_4_CUSTOM"),
            ("conversion_action.primary_for_goal", 0),
            ("conversion_action.counting_type", "MANY_PER_CLICK"),
            ("conversion_action.value_settings.default_value", False),
            ("conversion_action.value_settings.always_use_default_value", True),
            ("conversion_action.value_settings.default_currency_code", "USD"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                self.action[0] = original | {field: value}
                self.verify()
        self.action = [original, original]
        with self.assertRaisesRegex(ValueError, "one owned"):
            self.verify()

    def test_duplicate_oversize_or_different_field_rows_hold(self):
        campaigns, campaign_pin = self.save("synthetic-campaigns", self.campaigns)
        for raw, message in ((b'[{"a": 1, "a": 2}]', "Duplicate"), (b" " * (96 * 1024 + 1), "size")):
            action = self.directory / "synthetic-captured-rows.json"
            action.write_bytes(raw)
            with patch.object(readback, "REFERENCE_SHA256", self.reference_pin), self.assertRaisesRegex(ValueError, message):
                readback.verify(campaigns, campaign_pin, action, sha256(raw).hexdigest(), self.reference)
        self.action[0]["conversion_action.tag_snippets"] = []
        with self.assertRaisesRegex(ValueError, "Unexpected official conversion fields"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
