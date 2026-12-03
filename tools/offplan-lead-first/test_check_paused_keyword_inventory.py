"""Replay synthetic Google Ads Search captures for an exact paused keyword batch."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_paused_keyword_inventory as inventory
import test_native_paused_children as native_fixtures
import test_purchase_keyword_review as purchase_fixtures
from check_native_paused_children import SCHEMA as GROUP_SCHEMA
from check_offplan_ad_destinations import capture_time
from test_check_paused_rsa_inventory import field_mask


WINDOW_START = native_fixtures.WINDOW_START
AFTER_START = "2026-11-30 07:08:00 UTC"
NOW = capture_time("2026-11-30 07:15:00 UTC")
BEFORE_PIN = "d" * 64
AFTER_PIN = "e" * 64


class PausedKeywordInventoryTests(TestCase):
    def setUp(self):
        native = native_fixtures.PausedChildPreflightTest()
        native.setUp()
        _, groups, self.review = purchase_fixtures.fixture()
        for group in groups.values():
            group["campaign_id"] = native.parents[group["country"]]
            self.review["group_slots"][group["locale"]]["campaign_id"] = group["campaign_id"]
        self.scope = {"schema": GROUP_SCHEMA, "account_id": native.account, "groups": list(groups.values())}
        self.customer = native.account.replace("-", "")
        self.children = {
            country: native.capture("keywords", self.scope, country) for country in purchase_fixtures.MARKETS
        }
        self.arguments = {
            "scope_sha256": "a" * 64,
            "review_sha256": "b" * 64,
            "child_pins": dict.fromkeys(self.children, "c" * 64),
            "not_before": WINDOW_START,
            "now": NOW,
        }
        self.request = inventory.prepare_request(self.customer, groups)
        self.before = self.capture()
        self.rows = []
        self.expected = []
        for group in groups.values():
            slot = self.review["group_slots"][group["locale"]]
            criteria = [(term["keyword"], placement["match"])
                        for term in slot["purchase_intent_terms"] for placement in term["placements"]]
            for number, (text, match) in enumerate(criteria, 1):
                # The same numeric IDs in different ad groups are distinct Ads criteria.
                criterion_id = str(990000003000 + number)
                row, expected = self.keyword_row(group, criterion_id, text, match)
                self.rows.append(row)
                self.expected.append(expected)
        self.after = self.capture(after_rows=self.rows)

    def verify(self, **options):
        return inventory.verify(self.scope, self.review, self.children, **(self.arguments | options))

    def reconcile(self, **options):
        phases = {"before": self.before, "before_sha256": BEFORE_PIN, "after": self.after,
                  "after_sha256": AFTER_PIN, "after_not_before": AFTER_START}
        return self.verify(**(phases | options))

    def keyword_row(self, group, criterion_id, text, match):
        group_id = group["ad_group_id"]
        campaign_id = group["campaign_id"]
        resource_name = f"customers/{self.customer}/adGroupCriteria/{group_id}~{criterion_id}"
        row = {"customer": {"id": self.customer}, "campaign": {"id": campaign_id, "status": "PAUSED"},
               "adGroup": {"id": group_id, "status": "PAUSED"},
               "adGroupCriterion": {"resourceName": resource_name, "criterionId": criterion_id, "status": "PAUSED",
                                    "type": "KEYWORD", "keyword": {"text": text, "matchType": match}}}
        return row, {"criterion_id": criterion_id, "criterion_resource_name": resource_name,
                     "campaign_id": campaign_id, "ad_group_id": group_id, "locale": group["locale"],
                     "keyword": text, "match_type": match, "status": "PAUSED"}

    def capture(self, *, after_rows=None):
        response = {"fieldMask": field_mask(self.request["body"]["query"])}
        if after_rows is not None:
            response.update(totalResultsCount=str(len(after_rows)), results=deepcopy(after_rows))
        return {"schema": inventory.SCHEMA, "source": inventory.SOURCE, "account_id": self.scope["account_id"],
                "changes_made": False,
                "started_at_utc": "2026-11-30 07:04:00 UTC" if after_rows is None else "2026-11-30 07:09:00 UTC",
                "completed_at_utc": "2026-11-30 07:05:00 UTC" if after_rows is None else "2026-11-30 07:10:00 UTC",
                "pages": [{"request": deepcopy(self.request), "http_status": 200, "response": response}]}

    def test_request_is_read_only_and_scoped_to_all_statuses_of_the_three_saved_groups(self):
        result = self.verify()
        self.assertEqual(result["status"], "KEYWORD_SEARCH_REQUEST_ONLY")
        self.assertEqual(result["request"], self.request)
        self.assertEqual(self.request["method"], "POST")
        self.assertEqual(self.request["url"], "https://googleads.googleapis.com/v26/customers/5730384686/googleAds:search")
        self.assertTrue(self.request["body"]["searchSettings"]["returnTotalResultsCount"])
        select, where = self.request["body"]["query"].split(" WHERE ")
        self.assertTrue(select.endswith(" FROM ad_group_criterion"))
        for field in ("resource_name", "criterion_id", "status", "type", "negative", "keyword.text", "keyword.match_type",
                      "final_urls", "final_mobile_urls", "tracking_url_template", "final_url_suffix",
                      "url_custom_parameters"):
            self.assertIn(f"ad_group_criterion.{field}", select)
        parent_ids = ", ".join(sorted(group["campaign_id"] for group in self.scope["groups"]))
        group_ids = ", ".join(sorted(group["ad_group_id"] for group in self.scope["groups"]))
        self.assertIn(f"campaign.id IN ({parent_ids})", where)
        self.assertIn(f"ad_group.id IN ({group_ids})", where)
        self.assertIn("ad_group_criterion.status IN ('ENABLED', 'PAUSED', 'REMOVED')", where)
        self.assertIn("ad_group_criterion.type = 'KEYWORD'", where)
        self.assertIn("ad_group_criterion.negative = FALSE", where)
        self.assertNotIn("ad_group_criterion.criterion_id", where)
        self.assertFalse(result["apply_authorized"])
        self.assertEqual(result["provider_requests_executed"], 0)

    def test_null_group_ids_hold_before_request_preparation(self):
        for group in self.scope["groups"]:
            group["ad_group_id"] = None
        with patch.object(inventory, "prepare_request") as request, self.assertRaises(ValueError):
            self.verify()
        request.assert_not_called()

    def test_baseline_accepts_both_explicit_and_protojson_empty_views(self):
        omitted = self.verify(before=self.before, before_sha256=BEFORE_PIN)
        self.assertEqual(omitted["status"], "MATCHED_EMPTY_PAUSED_KEYWORD_BASELINE")
        explicit = deepcopy(self.before)
        explicit["pages"][0]["response"].update(totalResultsCount="0", results=[])
        self.assertEqual(self.verify(before=explicit, before_sha256=BEFORE_PIN), omitted)
        with self.assertRaises(ValueError):
            self.verify(before=self.before, before_sha256="not-a-pin")
        removed = deepcopy(self.rows[0])
        removed["adGroupCriterion"]["status"] = "REMOVED"
        explicit["pages"][0]["response"].update(totalResultsCount="1", results=[removed])
        with self.assertRaises(ValueError):
            self.verify(before=explicit, before_sha256=BEFORE_PIN)

    def test_match_all_eighteen_criteria_across_pages_with_repeat_ids_and_optional_false(self):
        page = self.after["pages"][0]
        response = page["response"]
        rows = response["results"][::-1]
        rows[0]["adGroupCriterion"]["negative"] = False
        rows[0]["adGroupCriterion"].update(finalUrls=[], finalMobileUrls=[], finalUrlSuffix="",
                                           trackingUrlTemplate="", urlCustomParameters=[])
        response.update(results=rows[:7], nextPageToken="another-page")
        self.after["pages"].append({
            "request": {**self.request, "body": self.request["body"] | {"pageToken": "another-page"}},
            "http_status": 200, "response": {"fieldMask": response["fieldMask"], "totalResultsCount": "18",
                                            "results": rows[7:]},
        })
        result = self.reconcile()
        self.assertEqual(result["status"], "MATCHED_PAUSED_KEYWORD_CREATION_DELTA")
        self.assertCountEqual(result["keywords"], self.expected)
        self.assertEqual(len({row["criterion_id"] for row in result["keywords"]}), 6)
        self.assertEqual(len({row["criterion_resource_name"] for row in result["keywords"]}), 18)
        self.assertEqual(result["before_sha256"], BEFORE_PIN)
        self.assertEqual(result["after_sha256"], AFTER_PIN)
        self.assertFalse(result["apply_authorized"])
        self.assertFalse(result["activation_authorized"])
        self.assertEqual(result["provider_requests_executed"], 0)

    def test_refuses_missing_or_falsely_terminal_pages_and_unbound_requests(self):
        for phase in ("before", "after"):
            changes = (
                ("missing field mask", lambda page: page["response"].pop("fieldMask")),
                ("changed field mask", lambda page: page["response"].update(fieldMask="adGroupCriterion.criterionId")),
                ("nonterminal page", lambda page: page["response"].update(nextPageToken="missing-page")),
                ("incorrect total", lambda page: page["response"].update(totalResultsCount="19")),
                ("filtered request", lambda page: page["request"]["body"].update(
                    query=page["request"]["body"]["query"].replace("'ENABLED', 'PAUSED', 'REMOVED'", "'PAUSED'"))),
            )
            for description, mutate in changes:
                with self.subTest(phase=phase, case=description), self.assertRaises(ValueError):
                    capture = deepcopy(getattr(self, phase))
                    mutate(capture["pages"][0])
                    self.reconcile(**{phase: capture})

    def test_refuses_wrong_identity_status_boolean_or_exact_reviewed_text(self):
        first = self.rows[0]
        changes = (
            (("customer", "id"), "1112223333"),
            (("campaign", "id"), self.scope["groups"][1]["campaign_id"]),
            (("adGroup", "id"), self.scope["groups"][1]["ad_group_id"]),
            (("campaign", "status"), "ENABLED"),
            (("adGroup", "status"), "REMOVED"),
            (("adGroupCriterion", "status"), "ENABLED"),
            (("adGroupCriterion", "type"), "AGE_RANGE"),
            (("adGroupCriterion", "negative"), True),
            (("adGroupCriterion", "negative"), 0),
            (("adGroupCriterion", "negative"), "false"),
            (("adGroupCriterion", "criterionId"), "990000000008"),
            (("adGroupCriterion", "resourceName"), self.rows[6]["adGroupCriterion"]["resourceName"]),
            (("adGroupCriterion", "keyword", "matchType"), "BROAD"),
            (("adGroupCriterion", "keyword", "matchType"), "PHRASE"),
            (("adGroupCriterion", "keyword", "text"), first["adGroupCriterion"]["keyword"]["text"][:-1] + "9"),
        )
        for path, replacement in changes:
            with self.subTest(field=path, changed_to=replacement), self.assertRaises(ValueError):
                capture = self.capture(after_rows=self.rows)
                target = capture["pages"][0]["response"]["results"][0]
                for field in path[:-1]:
                    target = target[field]
                target[path[-1]] = replacement
                self.reconcile(after=capture)
        for field in ("resourceName", "keyword"):
            with self.subTest(missing=field), self.assertRaises(ValueError):
                capture = self.capture(after_rows=self.rows)
                del capture["pages"][0]["response"]["results"][0]["adGroupCriterion"][field]
                self.reconcile(after=capture)

    def test_refuses_extra_missing_or_duplicate_keyword_identities(self):
        duplicate = deepcopy(self.rows)
        first = duplicate[0]["adGroupCriterion"]
        second = duplicate[1]["adGroupCriterion"]
        second.update(resourceName=first["resourceName"], criterionId=first["criterionId"])
        shapes = (("missing", self.rows[:-1]), ("extra", self.rows + [self.rows[0]]), ("duplicate", duplicate))
        for description, rows in shapes:
            with self.subTest(case=description), self.assertRaises(ValueError):
                self.reconcile(after=self.capture(after_rows=rows))

    def test_refuses_click_destination_overrides_even_when_the_path_is_the_reviewed_page(self):
        page = "https://blackswanrealestate.ae/off-plan-dubai-en-de/"
        for field, value in (
            ("finalUrls", [page]), ("finalMobileUrls", [page]), ("trackingUrlTemplate", "{lpurl}?tracking=1"),
            ("finalUrlSuffix", "tracking=1"), ("urlCustomParameters", [{"key": "tracking", "value": "1"}]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                capture = self.capture(after_rows=self.rows)
                capture["pages"][0]["response"]["results"][0]["adGroupCriterion"][field] = value
                self.reconcile(after=capture)

    def test_requires_pinned_groups_and_a_chronological_current_window(self):
        missing_evidence = (
            {"scope_sha256": "invalid"}, {"review_sha256": "invalid"}, {"child_pins": {}},
            {"before": None, "before_sha256": None}, {"after_sha256": "invalid"}, {"after_not_before": None},
            {"after_not_before": self.before["completed_at_utc"]},
        )
        for options in missing_evidence:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.reconcile(**options)
        for phase, field, timestamp in (
            ("before", "started_at_utc", "2026-11-30 07:02:59 UTC"),
            ("before", "completed_at_utc", "2026-11-30 07:08:00 UTC"),
            ("after", "started_at_utc", "2026-11-30 07:07:59 UTC"),
            ("after", "completed_at_utc", "2026-11-30 07:16:00 UTC"),
            ("after", "completed_at_utc", "2026-11-30 07:08:59 UTC"),
        ):
            with self.subTest(phase=phase, field=field, timestamp=timestamp), self.assertRaises(ValueError):
                self.reconcile(**{phase: deepcopy(getattr(self, phase)) | {field: timestamp}})

    def test_cli_checks_original_capture_bytes_and_returns_hold_with_no_request(self):
        documents = {"scope": self.scope, "review": self.review, "before": self.before, "after": self.after,
                     **self.children}
        with TemporaryDirectory() as directory, patch.object(inventory, "datetime") as clock:
            clock.now.return_value = NOW
            pins = {}
            for name, value in documents.items():
                path = Path(directory) / (name + ".json")
                data = json.dumps(value, ensure_ascii=False).encode("utf-8")
                path.write_bytes(data)
                pins[name] = [str(path), sha256(data).hexdigest()]
            args = ["keywords", "--scope", *pins["scope"], "--purchase-review", *pins["review"],
                    "--not-before", WINDOW_START, "--before", *pins["before"], "--after", *pins["after"],
                    "--after-not-before", AFTER_START]
            for country in self.children:
                args += ["--children", country, *pins[country]]

            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(inventory.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "MATCHED_PAUSED_KEYWORD_CREATION_DELTA")

            after = Path(pins["after"][0])
            after.write_bytes(after.read_bytes() + b"\n")
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(inventory.main(), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "HOLD")
            self.assertIn("SHA-256 mismatch", result["reason"])
            self.assertNotIn("request", result)
