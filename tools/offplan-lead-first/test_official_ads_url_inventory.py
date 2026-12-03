"""Test saved UAE URL-option Search evidence without contacting Ads."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import official_ads_url_inventory as inventory
from check_uae_activation_scope import timestamp


START = "2026-12-03 09:00:00 UTC"
OBSERVED = "2026-12-03 09:03:00 UTC"
NOW = timestamp("2026-12-03 09:04:00 UTC")
OWNER = f"customers/{inventory.CUSTOMER}"
OFFPLAN, RESALE = inventory.KNOWN_RSAS
OFFPLAN_RSA, RESALE_RSA = inventory.KNOWN_RSAS.values()
CONTROL = "https://blackswanrealestate.ae/enquire/off-plan/"
MASKS = {
    "customer": "customer.id,customer.autoTaggingEnabled,customer.trackingUrlTemplate,customer.finalUrlSuffix",
    "campaign": ("customer.id,campaign.id,campaign.status,campaign.trackingUrlTemplate,campaign.finalUrlSuffix,"
                 "campaign.urlCustomParameters,campaign.aiMaxSetting.enableAiMax"),
    "ad_groups": ("customer.id,campaign.id,adGroup.id,adGroup.status,adGroup.type,adGroup.trackingUrlTemplate,"
                  "adGroup.finalUrlSuffix,adGroup.urlCustomParameters"),
    "ads": ("customer.id,campaign.id,adGroup.id,adGroupAd.ad.id,adGroupAd.status,adGroupAd.ad.type,"
            "adGroupAd.ad.finalUrls,adGroupAd.ad.finalMobileUrls,adGroupAd.ad.trackingUrlTemplate,"
            "adGroupAd.ad.finalUrlSuffix,adGroupAd.ad.urlCustomParameters"),
    "positive_keywords": ("customer.id,campaign.id,adGroup.id,adGroupCriterion.criterionId,adGroupCriterion.status,"
                          "adGroupCriterion.type,adGroupCriterion.negative,adGroupCriterion.keyword.text,"
                          "adGroupCriterion.keyword.matchType,adGroupCriterion.finalUrls,adGroupCriterion.finalMobileUrls,"
                          "adGroupCriterion.trackingUrlTemplate,adGroupCriterion.finalUrlSuffix,"
                          "adGroupCriterion.urlCustomParameters"),
}


def parent_row():
    return {"customer": {"id": inventory.CUSTOMER, "resourceName": OWNER},
            "campaign": {"id": inventory.CAMPAIGN, "resourceName": f"{OWNER}/campaigns/{inventory.CAMPAIGN}"}}


def group_row(group_id):
    return {**parent_row(), "adGroup": {"id": group_id, "resourceName": f"{OWNER}/adGroups/{group_id}"}}


def ad_row(group_id, ad_id, status, *, ad_type="RESPONSIVE_SEARCH_AD"):
    row = group_row(group_id)
    row["adGroupAd"] = {
        "resourceName": f"{OWNER}/adGroupAds/{group_id}~{ad_id}", "status": status,
        "ad": {"id": ad_id, "type": ad_type},
    }
    return row


def keyword_row(group_id, criterion_id, status, **details):
    row = group_row(group_id)
    row["adGroupCriterion"] = {
        "resourceName": f"{OWNER}/adGroupCriteria/{group_id}~{criterion_id}",
        "criterionId": criterion_id, "status": status, "type": "KEYWORD",
        "keyword": {"text": f"synthetic keyword {criterion_id}", "matchType": "EXACT"}, **details,
    }
    return row


def evidence():
    parent = parent_row()
    parent["campaign"]["status"] = "PAUSED"
    groups = [group_row(group_id) for group_id in inventory.KNOWN_RSAS]
    for row in groups:
        row["adGroup"].update(status="PAUSED", type="SEARCH_STANDARD")
    ads = [ad_row(OFFPLAN, OFFPLAN_RSA, "PAUSED"), ad_row(RESALE, RESALE_RSA, "PAUSED")]
    ads[0]["adGroupAd"]["ad"]["finalUrls"] = [CONTROL]
    rows = {
        "customer": [{"customer": dict(parent["customer"])}],
        "campaign": [parent],
        "ad_groups": groups,
        "ads": ads,
        "positive_keywords": [keyword_row(OFFPLAN, "99001", "ENABLED", negative=False),
                              keyword_row(RESALE, "99001", "REMOVED")],
    }
    pages = {key: [{"request": request, "http_status": 200, "response": {
        "fieldMask": MASKS[key], "totalResultsCount": str(len(rows[key])), "results": rows[key],
    }}] for key, request in inventory.prepare_requests().items()}
    return {"schema": inventory.SCHEMA, "source": inventory.SOURCE, "account_id": inventory.ACCOUNT,
            "observed_at_utc": OBSERVED, "changes_made": False, "pages": pages}


class OfficialUaeUrlInventoryTests(TestCase):
    def verify(self, capture):
        return inventory.verify(capture, "a" * 64, START, now=NOW)

    def test_read_only_scope_and_protojson_defaults_with_unknown_boolean_state(self):
        capture = evidence()
        result = self.verify(capture)
        self.assertEqual(result["status"], "UAE_URL_OPTIONS_SOURCE_REVIEW")
        self.assertEqual(result["row_counts"], {"customer": 1, "campaign": 1, "ad_groups": 2,
                                              "ads": 2, "positive_keywords": 2})
        self.assertEqual(result["known_rsa_statuses"], {OFFPLAN_RSA: "PAUSED", RESALE_RSA: "PAUSED"})
        self.assertEqual(result["ads"][0]["final_urls"], [CONTROL])
        self.assertEqual(result["ads"][0]["final_mobile_urls"], [])
        self.assertEqual(result["ads"][0]["tracking_url_template"], "")
        self.assertEqual(result["ads"][0]["final_url_suffix"], "")
        self.assertEqual(result["ads"][0]["url_custom_parameters"], [])
        self.assertIsNone(result["customer"]["auto_tagging_enabled"])
        self.assertIsNone(result["campaign"]["ai_max_enabled"])
        self.assertIs(result["positive_keywords"][0]["negative"], False)
        self.assertIsNone(result["positive_keywords"][1]["negative"])
        self.assertIs(result["staged_scope_verified"], False)
        self.assertIs(result["activation_authorized"], False)
        self.assertEqual(result["provider_requests_executed"], 0)

    def test_keeps_literal_overrides_other_ad_types_and_all_lifecycle_rows(self):
        capture = evidence()
        capture["pages"]["customer"][0]["response"]["results"][0]["customer"]["autoTaggingEnabled"] = True
        campaign = capture["pages"]["campaign"][0]["response"]["results"][0]["campaign"]
        campaign.update(aiMaxSetting={"enableAiMax": False}, finalUrlSuffix="source=literal%20value")
        response = capture["pages"]["ads"][0]["response"]
        ad = response["results"][0]["adGroupAd"]["ad"]
        ad.update(finalMobileUrls=[CONTROL + "?m=1"], trackingUrlTemplate="{lpurl}?from=ad",
                  finalUrlSuffix="lang=EN", urlCustomParameters=[{"key": "empty"}, {"key": "source", "value": "Typed"}])
        response["results"].extend([ad_row(RESALE, "99123", "ENABLED", ad_type="TEXT_AD"),
                                    ad_row(OFFPLAN, "99124", "REMOVED", ad_type="EXPANDED_TEXT_AD")])
        response["totalResultsCount"] = "4"
        result = self.verify(capture)
        self.assertIs(result["customer"]["auto_tagging_enabled"], True)
        self.assertIs(result["campaign"]["ai_max_enabled"], False)
        self.assertEqual(result["campaign"]["final_url_suffix"], "source=literal%20value")
        self.assertEqual(result["ads"][0]["final_mobile_urls"], [CONTROL + "?m=1"])
        self.assertEqual(result["ads"][0]["tracking_url_template"], "{lpurl}?from=ad")
        self.assertEqual(result["ads"][0]["final_url_suffix"], "lang=EN")
        self.assertEqual(result["ads"][0]["url_custom_parameters"],
                         [{"key": "empty", "value": ""}, {"key": "source", "value": "Typed"}])
        self.assertEqual([(item["status"], item["type"]) for item in result["ads"][2:]],
                         [("ENABLED", "TEXT_AD"), ("REMOVED", "EXPANDED_TEXT_AD")])
        self.assertEqual(result["positive_keywords"][1]["status"], "REMOVED")

    def test_every_page_requires_the_exact_mask_before_inference(self):
        for key in MASKS:
            for substitute in (None, "customer.id"):
                with self.subTest(key=key, substitute=substitute):
                    capture = evidence()
                    response = capture["pages"][key][0]["response"]
                    if substitute is None:
                        del response["fieldMask"]
                    else:
                        response["fieldMask"] = substitute
                    with self.assertRaisesRegex(ValueError, "field mask"):
                        self.verify(capture)

    def test_requires_complete_pagination_and_retains_later_page(self):
        capture = evidence()
        first = capture["pages"]["ads"][0]
        final = deepcopy(first)
        last_row = first["response"]["results"].pop()
        first["response"]["nextPageToken"] = "next"
        final["request"]["body"]["pageToken"] = "next"
        final["response"]["results"] = [last_row]
        with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
            self.verify(capture)
        capture["pages"]["ads"].append(final)
        self.assertEqual(self.verify(capture)["ads"][1]["ad_id"], RESALE_RSA)
        final["response"]["totalResultsCount"] = "1"
        with self.assertRaisesRegex(ValueError, "different totalResultsCount"):
            self.verify(capture)

    def test_rejects_wrong_customer_parent_group_resource_or_duplicate(self):
        for key, field, bad in (
            ("customer", "id", "1234567890"), ("campaign", "id", "1234567890"),
            ("adGroup", "id", "123456789012"), ("adGroupAd", "resourceName", f"{OWNER}/adGroupAds/{RESALE}~{OFFPLAN_RSA}"),
            ("adGroupAd", "status", "UNKNOWN"),
        ):
            with self.subTest(key=key, field=field):
                capture = evidence()
                capture["pages"]["ads"][0]["response"]["results"][0][key][field] = bad
                with self.assertRaises(ValueError):
                    self.verify(capture)
        for resource in ("ad_groups", "ads", "positive_keywords"):
            with self.subTest(resource=resource):
                capture = evidence()
                response = capture["pages"][resource][0]["response"]
                response["results"].append(deepcopy(response["results"][0]))
                response["totalResultsCount"] = "3"
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    self.verify(capture)

    def test_requires_both_groups_but_known_ads_do_not_replace_provider_totals(self):
        capture = evidence()
        groups = capture["pages"]["ad_groups"][0]["response"]
        second = groups["results"].pop()
        groups["totalResultsCount"] = "1"
        with self.assertRaisesRegex(ValueError, "both exact UAE ad-group rows"):
            self.verify(capture)
        groups["results"].append(second)
        groups["totalResultsCount"] = "2"
        capture["pages"]["ads"][0]["response"] = {"fieldMask": MASKS["ads"], "totalResultsCount": "0"}
        result = self.verify(capture)
        self.assertEqual(result["ads"], [])
        self.assertEqual(result["known_rsa_statuses"], {OFFPLAN_RSA: None, RESALE_RSA: None})

    def test_rejects_wrong_url_types_instead_of_treating_them_as_omitted(self):
        for field, value in (
            ("finalMobileUrls", None), ("finalUrls", CONTROL), ("trackingUrlTemplate", False),
            ("finalUrlSuffix", []), ("urlCustomParameters", [{"key": "x"}, {"key": "x"}]),
            ("urlCustomParameters", [{"key": "x", "value": None}]),
        ):
            with self.subTest(field=field, value=value):
                capture = evidence()
                ad = capture["pages"]["ads"][0]["response"]["results"][0]["adGroupAd"]["ad"]
                ad[field] = value
                with self.assertRaises(ValueError):
                    self.verify(capture)
        capture = evidence()
        del capture["pages"]["ads"][0]["response"]["results"][0]["adGroupAd"]["ad"]
        with self.assertRaisesRegex(ValueError, "selected Ads entity"):
            self.verify(capture)

    def test_rejects_untyped_settings_and_negative_keyword_rows(self):
        capture = evidence()
        capture["pages"]["customer"][0]["response"]["results"][0]["customer"]["autoTaggingEnabled"] = "false"
        with self.assertRaisesRegex(ValueError, "boolean Ads setting"):
            self.verify(capture)
        del capture["pages"]["customer"][0]["response"]["results"][0]["customer"]["autoTaggingEnabled"]
        capture["pages"]["campaign"][0]["response"]["results"][0]["campaign"]["aiMaxSetting"] = {"enableAiMax": 0}
        with self.assertRaisesRegex(ValueError, "boolean Ads setting"):
            self.verify(capture)
        del capture["pages"]["campaign"][0]["response"]["results"][0]["campaign"]["aiMaxSetting"]
        capture["pages"]["positive_keywords"][0]["response"]["results"][0]["adGroupCriterion"]["negative"] = True
        with self.assertRaisesRegex(ValueError, "non-positive keyword"):
            self.verify(capture)

    def test_request_and_pinned_cli_fail_closed(self):
        output = StringIO()
        with patch("sys.argv", ["official_ads_url_inventory.py", "--request"]), redirect_stdout(output):
            self.assertEqual(inventory.main(), 0)
        requests = json.loads(output.getvalue())
        self.assertEqual(requests.keys(), MASKS.keys())
        for key, request in requests.items():
            self.assertEqual(request["body"]["searchSettings"], {"returnTotalResultsCount": True})
            self.assertEqual(request["url"], f"https://googleads.googleapis.com/v26/customers/{inventory.CUSTOMER}/googleAds:search")
            if key != "customer":
                self.assertIn("IN ('ENABLED', 'PAUSED', 'REMOVED')", request["body"]["query"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "capture.json"
            raw = json.dumps(evidence()).encode("utf-8")
            path.write_bytes(raw)
            for pin, exit_code in ((sha256(raw).hexdigest(), 0), ("0" * 64, 1)):
                with self.subTest(exit_code=exit_code):
                    output = StringIO()
                    args = ["official_ads_url_inventory.py", str(path), pin, "--not-before", START]
                    with patch("sys.argv", args), patch("official_ads_automation_inventory.datetime") as clock, redirect_stdout(output):
                        clock.now.return_value = NOW
                        self.assertEqual(inventory.main(), exit_code)
                    self.assertIs(json.loads(output.getvalue())["activation_authorized"], False)
