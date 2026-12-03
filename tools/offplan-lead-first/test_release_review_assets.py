"""Exercise release asset evidence with complete synthetic Ads Search pages."""

from copy import deepcopy
from unittest import TestCase

import official_ads_asset_associations as associations
import official_ads_asset_sets as asset_sets
from check_offplan_ad_destinations import timestamp
from release_review_assets import (
    AUTOMATED_ASSET_SOURCE, AUTOMATED_CONTROLS, DOCUMENT, SCHEMA, SERVING_DOCUMENT, verify_inherited_assets,
)
from test_release_review_ads import evidence, pin, utc
from test_release_review_conversion_goals import page


def search_pages(requests, rows):
    return {name: [page(request, rows.get(name, []))] for name, request in requests.items()}


def inherited_assets_fixture(scope, scope_sha256, review, review_sha256, *, linked=False, asset_set_linked=False):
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
    if asset_set_linked:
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
              "asset_set_links": links, "asset_set_details": None,
              "automated_asset_controls": {"account_id": scope["account_id"], "source": AUTOMATED_ASSET_SOURCE,
                                           "captured_at_utc": utc("19:04:10"),
                                           **dict.fromkeys(AUTOMATED_CONTROLS, "Off")}}
    if linked:
        requests = associations.prepare(*association_args, capture=direct)["requests"]
        result["direct_details"] = {
            "observed_at_utc": utc("19:04:15"),
            "requests": search_pages(requests, {"asset_details_1": [{"asset": {
                "resourceName": asset, "type": "SITELINK", "source": "ADVERTISER",
                "finalUrls": [review["ads"][0]["final_url"]], "sitelinkAsset": {"linkText": "Off-plan enquiry"},
            }}]}),
        }
    if asset_set_linked:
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


def account_link(capture):
    return capture["direct_associations"]["requests"]["account_assets"][0]["response"]["results"][0]["customerAsset"]


def direct_asset(capture):
    return capture["direct_details"]["requests"]["asset_details_1"][0]["response"]["results"][0]["asset"]


def with_passive_asset(capture, asset_type, payload_field, payload):
    result = deepcopy(capture)
    association = account_link(result)
    association["resourceName"] = associations.native_name("customerAssets", f"900001~{asset_type}")
    association["fieldType"] = asset_type
    detail = direct_asset(result)
    detail.pop("sitelinkAsset")
    detail.pop("finalUrls")
    detail.update(type=asset_type)
    detail[payload_field] = payload
    return result


class ReleaseInheritedAssetsTests(TestCase):
    def setUp(self):
        self.documents = evidence("AE")
        self.pins = {name: pin(data) for name, data in self.documents.items()}
        self.fixture_args = (self.documents["ads_scope"], self.pins["ads_scope"],
                             self.documents["ads_destination_review"], self.pins["ads_destination_review"])
        self.capture = inherited_assets_fixture(*self.fixture_args, linked=True)

    def verify(self, capture, name=DOCUMENT):
        return verify_inherited_assets(
            {**self.documents, name: capture}, {**self.pins, name: pin(capture)},
            not_before=timestamp(utc("19:00:00")), now=timestamp(utc("19:05:00")), document_name=name,
        )

    def test_complete_enabled_sitelink_to_the_owned_native_route_matches(self):
        result = self.verify(self.capture)
        self.assertEqual(result["inherited_assets_sha256"], pin(self.capture))
        self.assertEqual(result["latest_readback_utc"], utc("19:04:15"))
        self.assertEqual(result["direct_association_counts"], {
            "account_assets": 1, "campaign_assets": 0, "group_assets": 0, "rsa_assets": 0,
        })
        self.assertEqual(result["distinct_direct_assets"], 1)
        self.assertEqual(result["enabled_asset_sets"], 0)
        self.assertIsNone(result["asset_set_details"])
        self.assertIs(result["automated_asset_controls_verified"], True)
        self.assertIs(result["automation_verified"], False)
        self.assertIs(result["launch_authorized"], False)

    def test_complete_empty_search_pages_need_no_detail_capture(self):
        capture = inherited_assets_fixture(*self.fixture_args)
        result = self.verify(capture)
        self.assertEqual(result["inherited_assets_sha256"], pin(capture))
        self.assertEqual(result["latest_readback_utc"], utc("19:04:10"))
        self.assertEqual(result["distinct_direct_assets"], 0)
        self.assertEqual(result["enabled_asset_sets"], 0)
        self.assertIsNone(result["asset_set_details"])
        self.assertIs(result["launch_authorized"], False)

    def test_callout_edits_under_the_same_asset_id_change_the_review_fingerprint(self):
        staged = with_passive_asset(self.capture, "CALLOUT", "calloutAsset", {"calloutText": "Original synthetic"})
        serving = deepcopy(staged)
        direct_asset(serving)["calloutAsset"]["calloutText"] = "Revised synthetic"
        self.assertNotEqual(self.verify(staged)["effective_route_scope_sha256"],
                            self.verify(serving, SERVING_DOCUMENT)["effective_route_scope_sha256"])

    def test_structured_snippet_header_and_values_are_bound_to_the_review_fingerprint(self):
        original = {"header": "Types", "values": ["Apartments", "Villas", "Townhouses"]}
        staged = with_passive_asset(self.capture, "STRUCTURED_SNIPPET", "structuredSnippetAsset", original)
        before = self.verify(staged)["effective_route_scope_sha256"]
        for revised in ({**original, "header": "Styles"}, {**original, "values": ["Apartments", "Villas", "Penthouses"]}):
            with self.subTest(revised=revised):
                serving = with_passive_asset(self.capture, "STRUCTURED_SNIPPET", "structuredSnippetAsset", revised)
                self.assertNotEqual(before, self.verify(serving, SERVING_DOCUMENT)["effective_route_scope_sha256"])

    def test_missing_mutable_copy_and_old_capture_schema_hold(self):
        for asset_type, field, content in (
            ("CALLOUT", "calloutAsset", {}),
            ("STRUCTURED_SNIPPET", "structuredSnippetAsset", {"header": "Types", "values": ["Apartments"]}),
        ):
            with self.subTest(asset_type=asset_type):
                with self.assertRaises(ValueError):
                    self.verify(with_passive_asset(self.capture, asset_type, field, content))
        with self.assertRaises(ValueError):
            self.verify(dict(self.capture, schema="bsre.offplan.current-inherited-assets.v2"))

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
                capture = inherited_assets_fixture(*self.fixture_args, linked=True, asset_set_linked=True)
                capture[phase]["requests"][name][0]["response"]["nextPageToken"] = "missing-page"
                with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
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
        for phase in ("direct_associations", "direct_details", "asset_set_links", "automated_asset_controls"):
            for observed in (utc("18:59:59"), utc("19:05:01")):
                with self.subTest(phase=phase, observed=observed):
                    capture = deepcopy(self.capture)
                    time_key = "captured_at_utc" if phase == "automated_asset_controls" else "observed_at_utc"
                    capture[phase][time_key] = observed
                    with self.assertRaises(ValueError):
                        self.verify(capture)

    def test_linked_assets_and_enabled_sets_require_matching_detail_captures(self):
        for phase in ("direct_details", "asset_set_details"):
            with self.subTest(phase=phase):
                capture = inherited_assets_fixture(*self.fixture_args, linked=True, asset_set_linked=True)
                capture[phase] = None
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_detail_observations_cannot_precede_their_own_links(self):
        for phase in ("direct_details", "asset_set_details"):
            with self.subTest(phase=phase):
                capture = inherited_assets_fixture(*self.fixture_args, linked=True, asset_set_linked=True)
                capture[phase]["observed_at_utc"] = utc("19:03:59")
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_other_desktop_or_mobile_destinations_and_all_overrides_hold(self):
        for field, value in (
            ("finalUrls", ["https://example.invalid/off-funnel"]),
            ("finalMobileUrls", ["https://example.invalid/off-funnel"]),
            ("trackingUrlTemplate", "https://example.invalid/?u={lpurl}"),
            ("finalUrlSuffix", "source=other"),
            ("urlCustomParameters", [{"key": "source", "value": "other"}]),
        ):
            with self.subTest(field=field):
                capture = deepcopy(self.capture)
                direct_asset(capture)[field] = value
                with self.assertRaisesRegex(ValueError, "outside the reviewed enquiry funnel"):
                    self.verify(capture)

    def test_account_sitelink_holds_across_markets_but_exact_campaign_scope_matches(self):
        self.documents = evidence("AE", "DE")
        self.pins = {name: pin(data) for name, data in self.documents.items()}
        capture = inherited_assets_fixture(self.documents["ads_scope"], self.pins["ads_scope"],
                                           self.documents["ads_destination_review"], self.pins["ads_destination_review"],
                                           linked=True)
        with self.assertRaisesRegex(ValueError, "outside the reviewed enquiry funnel"):
            self.verify(capture)
        requests = capture["direct_associations"]["requests"]
        row = account_link(capture)
        uae = next(ad for ad in self.documents["ads_destination_review"]["ads"] if ad["country"] == "AE")
        campaign = uae["campaign_id"]
        row.update(resourceName=associations.native_name("campaignAssets", f"{campaign}~900001~SITELINK"),
                   campaign=associations.native_name("campaigns", campaign))
        requests["account_assets"] = [page(requests["account_assets"][0]["request"], [])]
        requests["campaign_assets"] = [page(requests["campaign_assets"][0]["request"], [{"campaignAsset": row}])]
        direct_asset(capture)["finalUrls"] = [uae["final_url"]]
        self.assertEqual(self.verify(capture)["direct_association_counts"]["campaign_assets"], 1)

    def test_enabled_contacts_lead_forms_locations_and_unexpected_types_hold(self):
        for kind in ("CALL", "BUSINESS_MESSAGE", "LEAD_FORM", "LOCATION", "APP", "PROMOTION", "UNEXPECTED"):
            with self.subTest(kind=kind):
                capture = deepcopy(self.capture)
                account_link(capture).update(fieldType=kind,
                                             resourceName=associations.native_name("customerAssets", f"900001~{kind}"))
                direct_asset(capture).update(type=kind, finalUrls=[])
                with self.assertRaisesRegex(ValueError, "outside the reviewed enquiry funnel"):
                    self.verify(capture)

    def test_passive_branding_and_inactive_links_do_not_supply_alternative_routes(self):
        for kind, field in (("TEXT", "BUSINESS_NAME"), ("IMAGE", "BUSINESS_LOGO")):
            with self.subTest(kind=kind):
                capture = deepcopy(self.capture)
                account_link(capture).update(fieldType=field,
                                             resourceName=associations.native_name("customerAssets", f"900001~{field}"))
                direct_asset(capture).update(type=kind, finalUrls=[])
                self.assertIn("effective_route_scope_sha256", self.verify(capture))
        inactive = deepcopy(self.capture)
        account_link(inactive)["status"] = "PAUSED"
        direct_asset(inactive)["finalUrls"] = ["https://example.invalid/off-funnel"]
        self.assertEqual(self.verify(inactive)["effective_route_scope_sha256"],
                         self.verify(inherited_assets_fixture(*self.fixture_args))["effective_route_scope_sha256"])

    def test_enabled_location_set_holds_after_complete_native_replay(self):
        capture = inherited_assets_fixture(*self.fixture_args, asset_set_linked=True)
        with self.assertRaisesRegex(ValueError, "outside the reviewed enquiry funnel"):
            self.verify(capture)

    def test_automated_route_controls_require_current_authenticated_off_values(self):
        capture = deepcopy(self.capture)
        del capture["automated_asset_controls"]
        with self.assertRaises(ValueError):
            self.verify(capture)
        for field, value in (("source", "UNVERIFIED"), ("account_id", "000-000-0000"),
                             *((key, "On") for key in AUTOMATED_CONTROLS)):
            with self.subTest(field=field):
                capture = deepcopy(self.capture)
                capture["automated_asset_controls"][field] = value
                with self.assertRaisesRegex(ValueError, "require complete authenticated Off readback"):
                    self.verify(capture)

    def test_stage_refresh_keeps_route_digest_with_new_times_and_delivery_status(self):
        staged = self.verify(self.capture)
        serving = deepcopy(self.capture)
        serving["automated_asset_controls"]["captured_at_utc"] = "2026-11-27T19:04:30.757Z"
        account_link(serving)["primaryStatus"] = "LIMITED"
        result = self.verify(serving, SERVING_DOCUMENT)
        self.assertEqual(result["latest_readback_utc"], "2026-11-27T19:04:30.757Z")
        self.assertNotEqual(result["inherited_assets_sha256"], staged["inherited_assets_sha256"])
        self.assertEqual(result["effective_route_scope_sha256"], staged["effective_route_scope_sha256"])

    def test_same_asset_id_with_changed_sitelink_text_or_source_changes_route_digest(self):
        staged = self.verify(self.capture)["effective_route_scope_sha256"]
        for field, value in (("linkText", "Edited site link"), ("description1", "Edited description")):
            with self.subTest(field=field):
                serving = deepcopy(self.capture)
                direct_asset(serving)["sitelinkAsset"][field] = value
                self.assertNotEqual(self.verify(serving, SERVING_DOCUMENT)["effective_route_scope_sha256"], staged)
        for target in (direct_asset, account_link):
            serving = deepcopy(self.capture)
            target(serving)["source"] = "AUTOMATICALLY_CREATED"
            self.assertNotEqual(self.verify(serving, SERVING_DOCUMENT)["effective_route_scope_sha256"], staged)

    def test_same_rsa_asset_id_with_edited_headline_or_pin_changes_route_digest(self):
        capture = deepcopy(self.capture)
        requests = capture["direct_associations"]["requests"]
        ad = self.documents["ads_destination_review"]["ads"][0]
        group_ad = f"{ad['ad_group_id']}~{ad['ad_id']}"
        requests["account_assets"] = [page(requests["account_assets"][0]["request"], [])]
        relation = {"resourceName": associations.native_name("adGroupAdAssetViews", f"{group_ad}~900001~HEADLINE"),
                    "adGroupAd": associations.native_name("adGroupAds", group_ad),
                    "asset": associations.native_name("assets", "900001"), "fieldType": "HEADLINE", "enabled": True}
        requests["rsa_assets"] = [page(requests["rsa_assets"][0]["request"], [{"adGroupAdAssetView": relation}])]
        asset = direct_asset(capture)
        asset.pop("sitelinkAsset")
        asset.update(type="TEXT", finalUrls=[], textAsset={"text": "Dubai Off-Plan Property"})
        staged = self.verify(capture)["effective_route_scope_sha256"]
        asset["textAsset"]["text"] = "Dubai Buyer Enquiries"
        self.assertNotEqual(self.verify(capture, SERVING_DOCUMENT)["effective_route_scope_sha256"], staged)
        asset["textAsset"]["text"] = "Dubai Off-Plan Property"
        relation["pinnedField"] = "HEADLINE_1"
        self.assertNotEqual(self.verify(capture, SERVING_DOCUMENT)["effective_route_scope_sha256"], staged)
