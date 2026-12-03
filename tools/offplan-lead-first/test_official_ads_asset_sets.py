"""Verify scoped link and member acquisition with synthetic Search responses."""

from copy import deepcopy
from unittest import TestCase

from official_ads_asset_sets import ACCOUNT, CUSTOMER, SCHEMA, native_name, prepare
from test_release_review_ads import evidence, pin, utc
from test_release_review_conversion_goals import page


class AssetSetSearchTests(TestCase):
    def setUp(self):
        documents = evidence("AE")
        scope = documents["ads_scope"]
        self.args = scope, pin(scope)
        ad = documents["ads_destination_review"]["ads"][0]
        self.campaign = native_name("campaigns", ad["campaign_id"])
        self.group = native_name("adGroups", ad["ad_group_id"])
        self.active = native_name("assetSets", "900001")
        self.initial = prepare(*self.args)["requests"]
        self.link_rows = {
            "customer_asset_set": [{"customer": {"id": CUSTOMER}, "customerAssetSet": {
                "resourceName": native_name("customerAssetSets", "900001"),
                "assetSet": self.active, "status": "ENABLED",
            }}],
            "campaign_asset_set": [{"campaignAssetSet": {
                "resourceName": native_name("campaignAssetSets", f"{ad['campaign_id']}~900002"),
                "campaign": self.campaign, "assetSet": native_name("assetSets", "900002"), "status": "REMOVED",
            }}],
            "ad_group_asset_set": [{"adGroup": {"campaign": self.campaign}, "adGroupAssetSet": {
                "resourceName": native_name("adGroupAssetSets", f"{ad['ad_group_id']}~900001"),
                "adGroup": self.group, "assetSet": self.active, "status": "ENABLED",
            }}],
        }

    def capture(self, phase, requests, rows, when="19:04:00"):
        return {"schema": SCHEMA, "phase": phase, "account_id": ACCOUNT, "scope_sha256": self.args[1],
                "changes_made": False, "observed_at_utc": utc(when),
                "requests": {key: [page(request, rows[key])] for key, request in requests.items()}}

    def links(self):
        return self.capture("links", self.initial, self.link_rows)

    def detail_capture(self, links):
        requests = prepare(*self.args, links=links)["requests"]
        member = native_name("assets", "900071")
        rows = {
            "metadata_1": [{"assetSet": {"resourceName": self.active, "id": "900001", "status": "ENABLED",
                                         "type": "LOCATION_SYNC"}}],
            "members_1": [{"assetSetAsset": {"resourceName": native_name("assetSetAssets", "900001~900071"),
                                             "asset": member, "assetSet": self.active, "status": "ENABLED"},
                           "asset": {"resourceName": member, "type": "LOCATION"}}],
        }
        return self.capture("details", requests, rows, "19:04:30")

    def test_initial_queries_bind_the_real_estate_account_and_selected_branch(self):
        self.assertEqual(len(self.initial), 3)
        for request in self.initial.values():
            self.assertEqual(request["url"], f"https://googleads.googleapis.com/v26/customers/{CUSTOMER}/googleAds:search")
            self.assertNotIn("status =", request["body"]["query"])
        group_query = self.initial["ad_group_asset_set"]["body"]["query"]
        self.assertIn(self.group, group_query)
        self.assertIn("ad_group.campaign", group_query)
        self.assertIn(self.campaign, self.initial["campaign_asset_set"]["body"]["query"])

    def test_enabled_asset_set_is_read_once_and_removed_link_is_retained(self):
        output = prepare(*self.args, links=self.links())
        self.assertEqual(output["enabled_asset_sets"], 1)
        self.assertEqual(output["link_counts"]["campaign_asset_set"], {"rows": 1, "enabled": 0})
        self.assertEqual(set(output["requests"]), {"metadata_1", "members_1"})
        for request in output["requests"].values():
            self.assertTrue(request["body"]["query"].endswith(f"IN ('{self.active}')"))
        self.assertIn("asset.page_feed_asset.page_url", output["requests"]["members_1"]["body"]["query"])

    def test_no_enabled_links_needs_no_follow_up_read(self):
        self.link_rows["ad_group_asset_set"] = []
        self.link_rows["customer_asset_set"] = []
        result = prepare(*self.args, links=self.links())
        self.assertEqual(result["status"], "NO_ENABLED_ASSET_SET_LINKS_OBSERVED")
        self.assertEqual(result["requests"], {})
        self.assertIs(result["automation_verified"], False)
        self.assertIs(result["launch_authorized"], False)

    def test_full_detail_read_reconciles_members_without_approving_them(self):
        links = self.links()
        result = prepare(*self.args, links=links, details=self.detail_capture(links))
        self.assertEqual(result["status"], "ASSET_SET_DETAILS_COLLECTED_FOR_REVIEW")
        self.assertEqual(result["details"], {"metadata_rows": 1, "member_rows": 1, "enabled_members": 1})
        self.assertIs(result["launch_authorized"], False)

    def test_crossed_parent_foreign_owner_and_unknown_status_hold(self):
        baseline = deepcopy(self.link_rows)
        for alteration in ("parent", "ownership", "status"):
            with self.subTest(alteration=alteration):
                self.link_rows = deepcopy(baseline)
                row = self.link_rows["ad_group_asset_set"][0]
                if alteration == "parent":
                    row["adGroup"]["campaign"] = native_name("campaigns", "100")
                elif alteration == "ownership":
                    row["adGroupAssetSet"]["assetSet"] = "customers/1111111111/assetSets/900001"
                else:
                    row["adGroupAssetSet"]["status"] = "UNKNOWN"
                with self.assertRaises(ValueError):
                    prepare(*self.args, links=self.links())

    def test_incomplete_links_and_mismatched_member_hold(self):
        links = self.links()
        missing = deepcopy(links)
        missing["requests"]["customer_asset_set"][0]["response"]["nextPageToken"] = "uncollected"
        with self.assertRaises(ValueError):
            prepare(*self.args, links=missing)
        details = self.detail_capture(links)
        details["requests"]["members_1"][0]["response"]["results"][0]["asset"]["resourceName"] += "1"
        with self.assertRaisesRegex(ValueError, "Mismatched or repeated"):
            prepare(*self.args, links=links, details=details)

    def test_missing_enabled_metadata_or_reverse_chronology_holds(self):
        links = self.links()
        details = self.detail_capture(links)
        details["observed_at_utc"] = utc("19:03:59")
        with self.assertRaisesRegex(ValueError, "must follow"):
            prepare(*self.args, links=links, details=details)
        details = self.detail_capture(links)
        request = details["requests"]["metadata_1"][0]["request"]
        details["requests"]["metadata_1"] = [page(request, [])]
        with self.assertRaisesRegex(ValueError, "Missing enabled"):
            prepare(*self.args, links=links, details=details)
