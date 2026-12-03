"""Exercise release asset evidence with complete synthetic Ads Search pages."""

from copy import deepcopy
from unittest import TestCase

import official_ads_asset_associations as associations
import official_ads_asset_sets as asset_sets
from check_offplan_ad_destinations import timestamp
from release_review_assets import DOCUMENT, SCHEMA, verify_inherited_assets
from test_release_review_ads import evidence, pin, utc
from test_release_review_conversion_goals import page


def search_pages(requests, rows):
    return {name: [page(request, rows.get(name, []))] for name, request in requests.items()}


def inherited_assets_fixture(scope, scope_sha256, review, review_sha256, *, linked=False):
    association_args = scope, scope_sha256, review, review_sha256
    association_requests = associations.prepare(*association_args)["requests"]
    set_args = scope, scope_sha256
    set_requests = asset_sets.prepare(*set_args)["requests"]
    asset = associations.native_name("assets", "900001")
    asset_set = associations.native_name("assetSets", "900002")
    association_rows = {}
    set_rows = {}
    if linked:
        association_rows["account_assets"] = [{
            "customer": {"id": associations.CUSTOMER},
            "customerAsset": {
                "resourceName": associations.native_name("customerAssets", "900001~SITELINK"),
                "asset": asset, "fieldType": "SITELINK", "status": "ENABLED",
                "primaryStatus": "ELIGIBLE", "source": "ADVERTISER",
            },
        }]
        set_rows["customer_asset_set"] = [{
            "customer": {"id": associations.CUSTOMER},
            "customerAssetSet": {
                "resourceName": associations.native_name("customerAssetSets", "900002"),
                "assetSet": asset_set, "status": "ENABLED",
            },
        }]
    shared = {"account_id": scope["account_id"], "scope_sha256": scope_sha256, "changes_made": False}
    direct = dict(shared, schema=associations.CAPTURE_SCHEMA, ad_review_sha256=review_sha256,
                  observed_at_utc=utc("19:04:00"), requests=search_pages(association_requests, association_rows))
    links = dict(shared, schema=asset_sets.SCHEMA, phase="links", observed_at_utc=utc("19:04:00"),
                 requests=search_pages(set_requests, set_rows))
    result = {"schema": SCHEMA, "direct_associations": direct, "direct_details": None,
              "asset_set_links": links, "asset_set_details": None}
    if linked:
        requests = associations.prepare(*association_args, capture=direct)["requests"]
        result["direct_details"] = {
            "observed_at_utc": utc("19:04:15"),
            "requests": search_pages(requests, {"asset_details_1": [{"asset": {
                "resourceName": asset, "type": "SITELINK", "source": "ADVERTISER",
                "finalUrls": [review["ads"][0]["final_url"]], "sitelinkAsset": {"linkText": "Off-plan enquiry"},
            }}]}),
        }
        requests = asset_sets.prepare(*set_args, links=links)["requests"]
        member = associations.native_name("assets", "900003")
        rows = {
            "metadata_1": [{"assetSet": {
                "resourceName": asset_set, "id": "900002", "status": "ENABLED", "type": "LOCATION_SYNC",
            }}],
            "members_1": [{
                "assetSetAsset": {
                    "resourceName": associations.native_name("assetSetAssets", "900002~900003"),
                    "assetSet": asset_set, "asset": member, "status": "ENABLED",
                },
                "asset": {"resourceName": member, "type": "LOCATION"},
            }],
        }
        result["asset_set_details"] = dict(shared, schema=asset_sets.SCHEMA, phase="details",
                                           observed_at_utc=utc("19:04:30"), requests=search_pages(requests, rows))
    return result


class ReleaseInheritedAssetsTests(TestCase):
    def setUp(self):
        self.documents = evidence("AE")
        self.pins = {name: pin(data) for name, data in self.documents.items()}
        self.fixture_args = (self.documents["ads_scope"], self.pins["ads_scope"],
                             self.documents["ads_destination_review"], self.pins["ads_destination_review"])
        self.capture = inherited_assets_fixture(*self.fixture_args, linked=True)

    def verify(self, capture):
        return verify_inherited_assets(
            {**self.documents, DOCUMENT: capture}, {**self.pins, DOCUMENT: pin(capture)},
            not_before=timestamp(utc("19:00:00")), now=timestamp(utc("19:05:00")),
        )

    def test_complete_nonempty_direct_and_set_captures_match(self):
        result = self.verify(self.capture)
        self.assertEqual(result["inherited_assets_sha256"], pin(self.capture))
        self.assertEqual(result["latest_readback_utc"], utc("19:04:30"))
        self.assertEqual(result["direct_association_counts"], {
            "account_assets": 1, "campaign_assets": 0, "group_assets": 0, "rsa_assets": 0,
        })
        self.assertEqual(result["distinct_direct_assets"], 1)
        self.assertEqual(result["enabled_asset_sets"], 1)
        self.assertEqual(result["asset_set_details"], {"metadata_rows": 1, "member_rows": 1, "enabled_members": 1})
        self.assertIs(result["automation_verified"], False)
        self.assertIs(result["launch_authorized"], False)

    def test_complete_empty_search_pages_need_no_detail_capture(self):
        capture = inherited_assets_fixture(*self.fixture_args)
        result = self.verify(capture)
        self.assertEqual(result["inherited_assets_sha256"], pin(capture))
        self.assertEqual(result["latest_readback_utc"], utc("19:04:00"))
        self.assertEqual(result["distinct_direct_assets"], 0)
        self.assertEqual(result["enabled_asset_sets"], 0)
        self.assertIsNone(result["asset_set_details"])
        self.assertIs(result["launch_authorized"], False)

    def test_missing_duplicate_or_wrong_direct_asset_holds(self):
        request = self.capture["direct_details"]["requests"]["asset_details_1"][0]
        expected = request["response"]["results"][0]
        wrong = {"asset": dict(expected["asset"], resourceName=associations.native_name("assets", "900009"))}
        for rows in ([], [expected, expected], [wrong]):
            with self.subTest(rows=rows):
                capture = deepcopy(self.capture)
                capture["direct_details"]["requests"]["asset_details_1"] = [page(request["request"], rows)]
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_direct_association_status_must_be_known(self):
        for status in (None, "UNKNOWN"):
            with self.subTest(status=status):
                capture = deepcopy(self.capture)
                requests = capture["direct_associations"]["requests"]
                association = requests["account_assets"][0]["response"]["results"][0]["customerAsset"]
                if status is None:
                    del association["status"]
                else:
                    association["status"] = status
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_unresolved_page_token_holds_each_capture_phase(self):
        for phase, name in (("direct_associations", "account_assets"), ("direct_details", "asset_details_1"),
                            ("asset_set_links", "customer_asset_set"), ("asset_set_details", "members_1")):
            with self.subTest(phase=phase):
                capture = deepcopy(self.capture)
                capture[phase]["requests"][name][0]["response"]["nextPageToken"] = "missing-page"
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_repinning_cannot_replace_the_exact_query_or_rsa_review(self):
        filtered = deepcopy(self.capture)
        request = filtered["direct_associations"]["requests"]["account_assets"][0]["request"]
        request["body"]["query"] += " AND customer_asset.status = 'ENABLED'"
        wrong_review = deepcopy(self.capture)
        wrong_review["direct_associations"]["ad_review_sha256"] = "e" * 64
        for label, capture in (("narrower query", filtered), ("different RSA review", wrong_review)):
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.verify(capture)

    def test_every_phase_must_be_within_the_review_window(self):
        for phase in ("direct_associations", "direct_details", "asset_set_links", "asset_set_details"):
            for observed in (utc("18:59:59"), utc("19:05:01")):
                with self.subTest(phase=phase, observed=observed):
                    capture = deepcopy(self.capture)
                    capture[phase]["observed_at_utc"] = observed
                    with self.assertRaises(ValueError):
                        self.verify(capture)

    def test_linked_assets_and_enabled_sets_require_matching_detail_captures(self):
        for phase in ("direct_details", "asset_set_details"):
            with self.subTest(phase=phase):
                capture = deepcopy(self.capture)
                capture[phase] = None
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_detail_observations_cannot_precede_their_own_links(self):
        for phase in ("direct_details", "asset_set_details"):
            with self.subTest(phase=phase):
                capture = deepcopy(self.capture)
                capture[phase]["observed_at_utc"] = utc("19:03:59")
                with self.assertRaises(ValueError):
                    self.verify(capture)
