"""Exercise the before/after inventory with synthetic Ads Search captures only."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_paused_rsa_inventory as inventory
import test_native_paused_children as fixtures


NOW = inventory.capture_time("2026-11-30 07:15:00 UTC")
AFTER_START = "2026-11-30 07:08:00 UTC"


def field_mask(query):
    select = query.split(" FROM ", 1)[0].removeprefix("SELECT ")
    return re.sub(r"_([a-z0-9])", lambda match: match[1].upper(), select.replace(" ", ""))


class PausedRsaInventoryTest(TestCase):
    def setUp(self):
        child = fixtures.PausedChildPreflightTest()
        child.setUp()
        self.scope, drafts = child.fixture("ads")
        self.review = child.rsa_review(self.scope, drafts)
        self.review["ads"][0]["headlines"][-1]["pinned_field"] = "HEADLINE_1"
        self.review["ads"][1]["descriptions"][0]["pinned_field"] = "DESCRIPTION_1"
        self.children = {"DE": child.capture("ads", self.scope)}
        self.request = self.verify()["request"]
        self.before = self.capture(False)
        self.after = self.capture(True)

    def verify(self, **options):
        return inventory.verify(
            self.scope, self.review, self.children, scope_sha256="a" * 64, review_sha256="b" * 64,
            child_pins={"DE": "c" * 64}, not_before=fixtures.WINDOW_START, now=NOW, **options,
        )

    def reconcile(self, *, before=None, after=None, after_start=AFTER_START):
        return self.verify(before=self.before if before is None else before, before_sha256="d" * 64,
                           after=self.after if after is None else after, after_sha256="e" * 64,
                           after_not_before=after_start)

    def row(self, group, review, ad_id):
        customer = self.scope["account_id"].replace("-", "")
        group_id = group["ad_group_id"]
        ad = {"id": ad_id, "type": "RESPONSIVE_SEARCH_AD", "finalUrls": [review["final_url"]],
              "responsiveSearchAd": {
                  kind: [{"text": asset["text"]} |
                         ({"pinnedField": asset["pinned_field"]} if asset["pinned_field"] else {})
                         for asset in review[kind]] for kind in ("headlines", "descriptions")
              }}
        return {"customer": {"id": customer},
                "campaign": {"id": group["campaign_id"], "status": "PAUSED"},
                "adGroup": {"id": group_id, "status": "PAUSED"},
                "adGroupAd": {"resourceName": f"customers/{customer}/adGroupAds/{group_id}~{ad_id}",
                              "status": "PAUSED", "ad": ad}}

    def capture(self, after):
        response = {"fieldMask": field_mask(self.request["body"]["query"])}
        if after:
            rows = [self.row(group, review, f"99000000100{i}")
                    for i, (group, review) in enumerate(zip(self.scope["groups"], self.review["ads"], strict=True), 1)]
            response.update(totalResultsCount=str(len(rows)), results=rows)
        return {"schema": inventory.SCHEMA, "source": inventory.SOURCE, "account_id": self.scope["account_id"],
                "changes_made": False, "started_at_utc": "2026-11-30 07:09:00 UTC" if after else "2026-11-30 07:04:00 UTC",
                "completed_at_utc": "2026-11-30 07:10:00 UTC" if after else "2026-11-30 07:05:00 UTC",
                "pages": [{"request": deepcopy(self.request), "http_status": 200, "response": response}]}

    def test_request_scopes_every_saved_group_with_all_statuses_and_no_type_or_ad_id_filter(self):
        self.assertEqual(self.request["method"], "POST")
        self.assertIn("/v26/customers/5730384686/googleAds:search", self.request["url"])
        query = self.request["body"]["query"]
        self.assertIn("ad_group_ad.ad.responsive_search_ad.headlines", query)
        self.assertIn("ad_group_ad.ad.responsive_search_ad.descriptions", query)
        groups = ", ".join(sorted(group["ad_group_id"] for group in self.scope["groups"]))
        self.assertEqual(query.split(" WHERE ")[1], f"campaign.id IN ({self.scope['groups'][0]['campaign_id']})"
                         f" AND ad_group.id IN ({groups}) AND ad_group_ad.status IN ('ENABLED', 'PAUSED', 'REMOVED')")
        self.assertTrue(self.request["body"]["searchSettings"]["returnTotalResultsCount"])

    def test_before_proves_both_explicit_and_protojson_terminal_empty_views(self):
        result = self.verify(before=self.before, before_sha256="d" * 64)
        self.assertEqual(result["status"], "MATCHED_EMPTY_PAUSED_RSA_BASELINE")
        self.assertEqual(result["preexisting_ad_count"], 0)
        self.assertFalse(result["apply_authorized"])
        explicit = deepcopy(self.before)
        explicit["pages"][0]["response"].update(totalResultsCount="0", results=[])
        self.assertEqual(self.verify(before=explicit, before_sha256="d" * 64)["preexisting_ad_count"], 0)
        for failure in ("missing mask", "missing pages", "wrong request", "nonterminal empty", "count mismatch"):
            with self.subTest(failure=failure), self.assertRaises(ValueError):
                before = deepcopy(self.before)
                page = before["pages"][0]
                if failure == "missing mask":
                    del page["response"]["fieldMask"]
                elif failure == "missing pages":
                    before["pages"] = []
                elif failure == "wrong request":
                    page["request"]["body"]["query"] += " AND ad_group_ad.ad.type = 'RESPONSIVE_SEARCH_AD'"
                elif failure == "nonterminal empty":
                    page["response"].update(nextPageToken="next-page", totalResultsCount="0")
                else:
                    page["response"]["totalResultsCount"] = "1"
                self.verify(before=before, before_sha256="d" * 64)

    def test_reconciles_exact_copy_and_pins_and_records_provider_order(self):
        page = self.after["pages"][0]
        first, second = page["response"]["results"]
        row = first
        ad = row["adGroupAd"]["ad"]
        ad["finalMobileUrls"] = list(ad["finalUrls"])
        headlines = ad["responsiveSearchAd"]["headlines"]
        headlines[0]["pinnedField"] = "UNSPECIFIED"
        headlines[0]["assetPerformanceLabel"] = "PENDING"
        headlines.reverse()

        page["response"].update(results=[second], nextPageToken="second")
        self.after["pages"].append({"request": {**self.request, "body": self.request["body"] | {"pageToken": "second"}},
                                    "http_status": 200, "response": {
                                        "totalResultsCount": "2", "fieldMask": page["response"]["fieldMask"],
                                        "results": [first],
                                    }})
        result = self.reconcile()
        self.assertEqual(result["status"], "MATCHED_PAUSED_RSA_CREATION_DELTA")
        self.assertEqual([row["ad_id"] for row in result["ads"]], ["990000001001", "990000001002"])
        self.assertEqual(result["ads"][0]["provider_order_in_review"], {"headlines": [3, 2, 1], "descriptions": [1, 2]})
        self.assertEqual(result["before_sha256"], "d" * 64)
        self.assertEqual(result["after_sha256"], "e" * 64)
        self.assertEqual(result["provider_requests_executed"], 0)
        self.assertFalse(result["apply_authorized"])
        self.assertFalse(result["activation_authorized"])

    def test_after_requires_the_original_empty_baseline_and_rejects_missing_or_extra_ads(self):
        with self.assertRaisesRegex(ValueError, "requires original before and after"):
            self.verify(after=self.after, after_sha256="e" * 64, after_not_before=AFTER_START)
        with self.assertRaisesRegex(ValueError, "Expected complete original"):
            self.reconcile(before={"status": "MATCHED_EMPTY_PAUSED_RSA_BASELINE"})
        before = deepcopy(self.before)
        response = before["pages"][0]["response"]
        existing = deepcopy(self.after["pages"][0]["response"]["results"][0])
        existing["adGroupAd"]["status"] = "REMOVED"
        existing["adGroupAd"]["ad"]["type"] = "TEXT_AD"
        response.update(totalResultsCount="1", results=[existing])
        with self.assertRaisesRegex(ValueError, "no pre-existing ad rows"):
            self.reconcile(before=before)
        for count in (1, 3):
            with self.subTest(after_rows=count):
                after = deepcopy(self.after)
                response = after["pages"][0]["response"]
                response.update(totalResultsCount=str(count), results=(response["results"] * 2)[:count])
                with self.assertRaisesRegex(ValueError, "exactly one new ad"):
                    self.reconcile(after=after)
        after = deepcopy(self.after)
        rows = after["pages"][0]["response"]["results"]
        rows[1] = deepcopy(rows[0])
        with self.assertRaisesRegex(ValueError, "duplicate saved RSA group"):
            self.reconcile(after=after)

    def test_after_rejects_wrong_owner_identity_status_and_asset_pin(self):
        changes = (
            (("customer", "id"), "1112223333", "another account"),
            (("campaign", "id"), "99999", "another account"),
            (("adGroup", "id"), "99999", "Unexpected or duplicate saved RSA group"),
            (("campaign", "status"), "ENABLED", "must remain explicitly Paused"),
            (("adGroup", "status"), "REMOVED", "must remain explicitly Paused"),
            (("adGroupAd", "resourceName"), "customers/1/adGroupAds/88~99", "differs from its identity"),
            (("adGroupAd", "status"), "REMOVED", "explicitly Paused responsive search ad"),
            (("adGroupAd", "ad", "type"), "TEXT_AD", "explicitly Paused responsive search ad"),
            (("adGroupAd", "ad", "responsiveSearchAd", "headlines", 0, "text"), "Different headline", "text and pin pairs differ"),
            (("adGroupAd", "ad", "responsiveSearchAd", "headlines", -1, "pinnedField"), "UNSPECIFIED", "text and pin pairs differ"),
            (("adGroupAd", "ad", "responsiveSearchAd", "headlines", 0, "pinnedField"), "DESCRIPTION_1", "Invalid saved RSA text or pin"),
        )
        for path, value, reason in changes:
            with self.subTest(field=path, value=value), self.assertRaisesRegex(ValueError, reason):
                after = deepcopy(self.after)
                target = after["pages"][0]["response"]["results"][0]
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                self.reconcile(after=after)
        after = deepcopy(self.after)
        first, second = after["pages"][0]["response"]["results"]
        ad_id = first["adGroupAd"]["ad"]["id"]
        second["adGroupAd"]["ad"]["id"] = ad_id
        second["adGroupAd"]["resourceName"] = second["adGroupAd"]["resourceName"].split("~")[0] + "~" + ad_id
        with self.assertRaisesRegex(ValueError, "Duplicate saved RSA ID"):
            self.reconcile(after=after)

    def test_after_rejects_all_unreviewed_ad_level_url_overrides(self):
        for field, value in (
            ("finalUrls", [self.review["ads"][0]["final_url"] + "?other=value"]),
            ("finalMobileUrls", ["https://other.example/"]),
            ("trackingUrlTemplate", "{lpurl}?x=1"),
            ("finalUrlSuffix", "x=y"),
            ("urlCustomParameters", [{"key": "k", "value": "v"}]),
            ("finalAppUrls", [{"url": "https://other.example/"}]),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unsafe ad-level URL overrides"):
                after = deepcopy(self.after)
                ad = after["pages"][0]["response"]["results"][0]["adGroupAd"]["ad"]
                ad[field] = value
                self.reconcile(after=after)

    def test_all_observations_fit_distinct_action_windows(self):
        for phase, field, value in (
            ("before", "started_at_utc", "2026-11-30 07:02:59 UTC"),
            ("before", "completed_at_utc", "2026-11-30 07:08:00 UTC"),
            ("after", "started_at_utc", "2026-11-30 07:07:59 UTC"),
            ("after", "completed_at_utc", "2026-11-30 07:16:00 UTC"),
        ):
            with self.subTest(phase=phase, field=field), self.assertRaisesRegex(ValueError, "window"):
                changed = deepcopy(getattr(self, phase))
                changed[field] = value
                self.reconcile(**{phase: changed})

    def test_cli_requires_original_capture_bytes_and_gives_a_held_receipt_on_digest_mismatch(self):
        documents = {"scope": self.scope, "review": self.review, "children": self.children["DE"],
                     "before": self.before, "after": self.after}
        with TemporaryDirectory() as directory, patch.object(inventory, "datetime") as clock:
            clock.now.return_value = NOW
            arguments = {}
            for name, value in documents.items():
                path = Path(directory) / (name + ".json")
                raw = json.dumps(value).encode()
                path.write_bytes(raw)
                arguments[name] = [str(path), sha256(raw).hexdigest()]
            argv = ["rsa", "--scope", *arguments["scope"], "--rsa-review", *arguments["review"],
                    "--children", "DE", *arguments["children"], "--not-before", fixtures.WINDOW_START,
                    "--before", *arguments["before"], "--after", *arguments["after"], "--after-not-before", AFTER_START]
            with patch("sys.argv", argv), redirect_stdout(StringIO()) as output:
                self.assertEqual(inventory.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "MATCHED_PAUSED_RSA_CREATION_DELTA")
            argv[argv.index("--before") + 2] = "0" * 64
            with patch("sys.argv", argv), redirect_stdout(StringIO()) as output:
                self.assertEqual(inventory.main(), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "HOLD")
            self.assertIn("SHA-256 mismatch", result["reason"])
            self.assertFalse(result["apply_authorized"])
