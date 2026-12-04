"""Verify association preparation with complete synthetic Search pages."""

from copy import deepcopy
from unittest import TestCase

from official_ads_asset_associations import ACCOUNT, CAPTURE_SCHEMA, CUSTOMER, native_name, prepare
from test_release_review_ads import evidence, pin, utc
from test_release_review_conversion_goals import page


class AssetAssociationTests(TestCase):
    def setUp(self):
        documents = evidence("AE")
        self.scope = documents["ads_scope"]
        self.review = documents["ads_destination_review"]
        self.args = self.scope, pin(self.scope), self.review, pin(self.review)
        ad = self.review["ads"][0]
        self.group = native_name("adGroups", ad["ad_group_id"])
        self.campaign = native_name("campaigns", ad["campaign_id"])
        self.asset = native_name("assets", "900001")
        self.initial = prepare(*self.args)["requests"]
        self.rows = {key: [] for key in self.initial}
        self.rows["account_assets"] = [{"customer": {"id": CUSTOMER}, "customerAsset": {
            "resourceName": native_name("customerAssets", "900001~SITELINK"),
            "asset": self.asset, "fieldType": "SITELINK", "status": "PAUSED",
        }}]
        self.rows["group_assets"] = [{"adGroup": {"campaign": self.campaign}, "adGroupAsset": {
            "resourceName": native_name("adGroupAssets", f"{ad['ad_group_id']}~900001~SITELINK"),
            "asset": self.asset, "adGroup": self.group, "fieldType": "SITELINK", "status": "ENABLED",
        }}]

    def capture(self):
        return {"schema": CAPTURE_SCHEMA, "account_id": ACCOUNT, "scope_sha256": self.args[1],
                "ad_review_sha256": self.args[3], "observed_at_utc": utc("19:04:00"), "changes_made": False,
                "requests": {
                    key: [page(request, self.rows[key])] for key, request in self.initial.items()}}

    def test_initial_reads_are_scoped_and_keep_all_statuses(self):
        self.assertEqual(len(self.initial), 4)
        for request in self.initial.values():
            self.assertTrue(request["url"].endswith(f"/{CUSTOMER}/googleAds:search"))
            self.assertNotIn("status =", request["body"]["query"])
        self.assertIn(self.group, self.initial["group_assets"]["body"]["query"])
        self.assertIn(self.campaign, self.initial["campaign_assets"]["body"]["query"])
        self.assertIn("adGroupAds/", self.initial["rsa_assets"]["body"]["query"])

    def test_linked_asset_is_requested_once_across_levels(self):
        output = prepare(*self.args, capture=self.capture())
        self.assertEqual(output["association_counts"], {
            "account_assets": 1, "campaign_assets": 0, "group_assets": 1, "rsa_assets": 0,
        })
        self.assertEqual(output["distinct_account_owned_assets"], 1)
        self.assertTrue(output["requests"]["asset_details_1"]["body"]["query"].endswith(f"IN ('{self.asset}')"))
        self.assertIs(output["automation_or_asset_sets_verified"], False)
        self.assertIs(output["launch_authorized"], False)

    def test_incomplete_capture_does_not_prepare_detail_reads(self):
        capture = self.capture()
        capture["requests"]["account_assets"][0]["response"]["nextPageToken"] = "more"
        with self.assertRaises(ValueError):
            prepare(*self.args, capture=capture)

    def test_crossed_or_duplicate_relationships_hold(self):
        original = deepcopy(self.rows)
        for alteration in ("campaign", "external", "identity", "duplicate"):
            with self.subTest(alteration=alteration):
                self.rows = deepcopy(original)
                group = self.rows["group_assets"][0]
                if alteration == "campaign":
                    group["adGroup"]["campaign"] = native_name("campaigns", "100")
                elif alteration == "external":
                    group["adGroupAsset"]["asset"] = "customers/1111111111/assets/900001"
                elif alteration == "identity":
                    group["adGroupAsset"]["resourceName"] += "9"
                else:
                    self.rows["group_assets"].append(group)
                with self.assertRaises(ValueError):
                    prepare(*self.args, capture=self.capture())
