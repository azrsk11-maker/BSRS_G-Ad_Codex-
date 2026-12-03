"""Check all-campaign paused-parent absence with synthetic native captures."""

from copy import deepcopy
from datetime import datetime
from unittest import TestCase

from check_account_group_inventory import verify_empty_account_parents
from check_ads_settings_readback import FORMAT


ACCOUNT = "573-038-4686"
PARENTS = {"24546407422", "24546407401", "24540258368", "24546407404"}
UAE = "24372566774"
PROTECTED = ("204397706154", "204397706314")
SETTINGS_AT = "2026-12-03 08:16:59 UTC"
GROUPS_AT = "2026-12-03T08:17:01.103Z"
START = "2026-12-03 08:16:00 UTC"
NOW = datetime.fromisoformat("2026-12-03T08:17:01.103+00:00")


def account_inventory_fixture():
    legacy = [str(24155000000 + index) for index in range(19)]
    campaigns = [{"campaign_id": parent, "campaign_state": "Paused"} for parent in sorted(PARENTS | {UAE})]
    campaigns += [{"campaign_id": parent, "campaign_state": "Paused" if index < 16 else "Removed"}
                  for index, parent in enumerate(legacy)]
    roster = {"capture": FORMAT, "account_id": ACCOUNT, "captured_at_utc": SETTINGS_AT, "no_ads_running": True,
              "observed_campaign_states": {"Paused": 21, "Removed": 3}, "campaigns": campaigns}
    groups = [{"ad_group_id": group, "campaign_id": UAE, "status": "Paused"} for group in PROTECTED]
    groups += [{"ad_group_id": str(202000000000 + index), "campaign_id": legacy[index % len(legacy)],
                "status": "Not eligible"} for index in range(37)]
    inventory = {
        "schema": "bsre.offplan.native-account-adgroup-inventory.v1",
        "account_id": ACCOUNT,
        "source": "Authenticated Google Ads all-campaign Ad groups table, five native viewports",
        "campaign_or_ad_group_changes": False,
        "captured_utc": GROUPS_AT,
        "ids": groups,
        "scroll_samples": 5,
        "range": "- generic: 1 - 39 of 39",
        "campaign_filter": '- \'button "Campaign status: All"\': "Campaign status: All"',
        "group_filter": '- \'button "Ad group status: All"\': "Ad group status: All"',
        "scope": {"account": True, "campaignId": None, "path": "/aw/adgroups", "view_filter_count": 2, "other_filters": []},
    }
    return inventory, roster


class AccountGroupInventoryTests(TestCase):
    def setUp(self):
        self.inventory, self.roster = account_inventory_fixture()

    def verify(self, inventory=None, roster=None, **overrides):
        parameters = {"account_id": ACCOUNT, "parent_ids": PARENTS, "protected_parent_id": UAE,
                      "protected_group_ids": PROTECTED, "not_before": START, "now": NOW}
        parameters.update(overrides)
        return verify_empty_account_parents(self.inventory if inventory is None else inventory,
                                            self.roster if roster is None else roster, **parameters)

    def test_matches_full_account_inventory_and_preserves_raw_times(self):
        result = self.verify()
        self.assertEqual(result, {
            "native_readback_method": "ACCOUNT_WIDE_ALL_STATUS_INVENTORY",
            "earliest_native_readback_utc": SETTINGS_AT, "latest_native_readback_utc": GROUPS_AT,
            "native_campaign_roster_observed_at_utc": SETTINGS_AT, "native_group_inventory_observed_at_utc": GROUPS_AT,
            "account_ad_group_count": 39,
        })
        self.inventory["captured_utc"] = "2026-12-03T08:16:58.757Z"
        self.assertEqual(self.verify()["earliest_native_readback_utc"], self.inventory["captured_utc"])

    def test_group_absence_requires_all_filters_complete_range_and_account_scope(self):
        scope = self.inventory["scope"]
        for field, value in (
            ("schema", "bsre.other.v1"), ("account_id", "000-000-0000"), ("campaign_or_ad_group_changes", True),
            ("campaign_filter", "Campaign status: Paused"), ("group_filter", "Ad group status: Enabled"),
            ("range", "- generic: 2 - 39 of 39"), ("range", "- generic: 1 - 39 of 40"),
            ("range", "- generic: 1 - 38 of 38"), ("scroll_samples", True), ("scroll_samples", 4),
            ("scope", dict(scope, campaignId="24546407422")), ("scope", dict(scope, account=1)),
            ("scope", dict(scope, path="/aw/campaigns")), ("scope", dict(scope, view_filter_count=2.0)),
            ("scope", dict(scope, view_filter_count=3)), ("scope", dict(scope, other_filters=["Ad group name contains Dubai"])),
            ("extra", "invented field"),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.verify(dict(self.inventory, **{field: value}))

    def test_saved_group_under_selected_parent_holds_at_every_native_status(self):
        for status in ("Not eligible", "Paused", "Removed", "Enabled"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "already has a saved ad group"):
                capture = deepcopy(self.inventory)
                capture["ids"][-1].update(campaign_id="24546407422", status=status)
                self.verify(capture)

    def test_requires_unique_bound_group_ids_and_preserves_protected_group_parent(self):
        for index, changed, error in (
            (-1, {"ad_group_id": PROTECTED[0]}, "duplicate or unbound"),
            (-1, {"campaign_id": "99999999999"}, "duplicate or unbound"),
            (-1, {"ad_group_id": 202000000000}, "duplicate or unbound"),
            (-1, {"status": "Unobserved"}, "duplicate or unbound"),
            (0, {"campaign_id": "24155000000"}, "protected UAE group"),
            (0, {"ad_group_id": "999999999999"}, "protected UAE group"),
        ):
            with self.subTest(index=index, changed=changed), self.assertRaisesRegex(ValueError, error):
                capture = deepcopy(self.inventory)
                capture["ids"][index].update(changed)
                self.verify(capture)

    def test_validates_roster_and_selected_states(self):
        wrong = dict(self.roster, account_id="000-000-0000")
        with self.assertRaisesRegex(ValueError, "account Settings roster"):
            self.verify(roster=wrong)
        missing = dict(self.roster, campaigns=self.roster["campaigns"][:-1])
        with self.assertRaisesRegex(ValueError, "account Settings roster"):
            self.verify(roster=missing)
        with self.assertRaisesRegex(ValueError, "Every selected parent"):
            self.verify(parent_ids={"24155000018"})
        with self.assertRaisesRegex(ValueError, "protected UAE parent"):
            self.verify(parent_ids={UAE})

    def test_requires_current_times_for_both_sources_and_rejects_a_prior_dubai_day(self):
        with self.assertRaisesRegex(ValueError, "Dubai verification window"):
            self.verify(dict(self.inventory, captured_utc="2026-12-03T08:17:01.104Z"))
        with self.assertRaisesRegex(ValueError, "Dubai verification window"):
            self.verify(roster=dict(self.roster, captured_at_utc="2026-12-03 08:15:59 UTC"))
        with self.assertRaisesRegex(ValueError, "Dubai verification window"):
            self.verify(dict(self.inventory, captured_utc="2026-12-03T20:00:00.000Z"),
                        roster=dict(self.roster, captured_at_utc="2026-12-03 20:00:00 UTC"),
                        not_before="2026-12-03 19:59:59 UTC", now=datetime.fromisoformat("2026-12-03T20:01:00+00:00"))
