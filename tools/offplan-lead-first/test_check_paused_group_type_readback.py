"""Test the native Standard Search group bridge without provider access."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_paused_rsa_validation as rsa_validation
import check_native_paused_children as preflight
import check_paused_group_type_readback as bridge
import check_paused_rsa_inventory as rsa_inventory
import test_native_paused_child_apply as group_fixtures
from test_check_account_group_inventory import account_inventory_fixture
from test_check_paused_rsa_inventory import field_mask


START = "2026-12-03 08:16:00 UTC"
AFTER_START = "2026-12-03 08:19:00 UTC"
NOW = bridge.capture_time("2026-12-03 08:25:00 UTC")


class PausedGroupTypeBridgeTest(TestCase):
    def setUp(self):
        fixture = group_fixtures.PausedGroupCreationDeltaTest()
        fixture.setUp()
        self.account = fixture.account
        self.scope = fixture.scope
        self.expected = fixture.saved
        self.parents = fixture.parents
        self.raw = fixture.group_csv(self.scope)
        _, self.roster = account_inventory_fixture()
        self.request = self.verify()["request"]
        self.before = self.capture(False)
        self.after = self.capture(True)

    def verify(self, *, roster=None, **kwargs):
        return bridge.verify(self.raw, self.scope, self.roster if roster is None else roster,
                             csv_sha256=sha256(self.raw).hexdigest(), scope_sha256="a" * 64,
                             roster_sha256="b" * 64, not_before=START, now=NOW, **kwargs)

    def reconcile(self, *, before=None, after=None, after_start=AFTER_START):
        return self.verify(before=self.before if before is None else before, before_sha256="c" * 64,
                           after=self.after if after is None else after, after_sha256="d" * 64,
                           after_not_before=after_start)

    def row(self, group):
        owner = f"customers/{self.account.replace('-', '')}"
        ad_group_id = group["ad_group_id"]
        return {"customer": {"id": self.account.replace("-", "")},
                "campaign": {"id": group["campaign_id"], "status": "PAUSED"},
                "adGroup": {"id": ad_group_id, "resourceName": f"{owner}/adGroups/{ad_group_id}",
                            "name": group["ad_group_name"], "type": "SEARCH_STANDARD", "status": "PAUSED"}}

    def capture(self, after):
        response = {"fieldMask": field_mask(self.request["body"]["query"])}
        if after:
            response.update(totalResultsCount=str(len(self.expected)), results=[self.row(group) for group in self.expected])
        return {"schema": bridge.SCHEMA, "source": bridge.SOURCE, "account_id": self.account, "changes_made": False,
                "started_at_utc": "2026-12-03 08:20:00 UTC" if after else "2026-12-03 08:17:00 UTC",
                "completed_at_utc": "2026-12-03 08:21:00 UTC" if after else "2026-12-03 08:18:00 UTC",
                "pages": [{"request": deepcopy(self.request), "http_status": 200, "response": response}]}

    def test_one_request_has_exact_parents_explicit_type_and_all_statuses(self):
        self.assertEqual(self.request["method"], "POST")
        self.assertEqual(self.request["url"], "https://googleads.googleapis.com/v26/customers/5730384686/googleAds:search")
        select, where = self.request["body"]["query"].split(" WHERE ")
        self.assertIn("ad_group.type", select)
        self.assertIn("campaign.status", select)
        parents = ", ".join(sorted(parent for market, parent in self.parents.items() if market != "AE"))
        self.assertEqual(where, f"campaign.id IN ({parents}) AND ad_group.status IN ('ENABLED', 'PAUSED', 'REMOVED')")
        self.assertTrue(self.request["body"]["searchSettings"]["returnTotalResultsCount"])

    def test_saved_scope_and_children_pass_pinned_rsa_consumers(self):
        first = self.after["pages"][0]
        last = deepcopy(first)
        last["request"]["body"]["pageToken"] = "continued"
        last["response"]["results"] = first["response"]["results"][3:]
        first["response"]["results"] = first["response"]["results"][:3]
        first["response"]["nextPageToken"] = "continued"
        self.after["pages"].append(last)
        result = self.reconcile()
        self.assertEqual(result["status"], "MATCHED_PAUSED_SEARCH_STANDARD_GROUP_DELTA")
        self.assertEqual(result["group_types_by_id"],
                         {row["ad_group_id"]: "SEARCH_STANDARD" for row in self.expected})
        saved_artifact = result["saved_scope"]
        self.assertEqual(saved_artifact["sha256"], sha256(saved_artifact["utf8_json"].encode("utf-8")).hexdigest())
        saved = json.loads(saved_artifact["utf8_json"])
        self.assertEqual(saved["groups"], self.expected)
        children, pins = {}, {}
        for market, artifact in result["native_group_readbacks"].items():
            children[market] = json.loads(artifact["utf8_json"])
            pins[market] = artifact["sha256"]
            self.assertEqual(pins[market], sha256(artifact["utf8_json"].encode("utf-8")).hexdigest())
        review = {"schema": preflight.RSA_REVIEW_SCHEMA, "account_id": self.account,
                  "status": "HOLD", "apply_authorized": False, "ads": [
                      {key: group[key] for key in ("country", "locale", "campaign_id", "ad_group_name")} |
                      {"final_url": f"{preflight.SITE}/off-plan-dubai-{group['locale'].lower()}/", "source_sha256": "e" * 64,
                       "headlines": [{"text": f"Fixture headline {i}", "pinned_field": "HEADLINE_1" if i == 0 else None}
                                     for i in range(3)],
                       "descriptions": [{"text": f"Fixture description {i}", "pinned_field": None}
                                        for i in range(2)]} for group in saved["groups"]
                  ]}
        arguments = {"scope_sha256": saved_artifact["sha256"], "review_sha256": "f" * 64,
                     "not_before": START, "now": NOW}
        preview = rsa_validation.build(saved, review, children, capture_pins=pins, **arguments)
        self.assertTrue(preview["body"]["validateOnly"])
        self.assertEqual(len(preview["body"]["operations"]), 7)
        requests = rsa_inventory.verify(saved, review, children, child_pins=pins, **arguments)
        self.assertEqual(requests["status"], "RSA_SEARCH_REQUEST_ONLY")
        for flag in ("provider_preview_verified", "apply_authorized", "activation_authorized"):
            self.assertFalse(result[flag])

    def test_empty_original_baseline_must_be_terminal_and_full(self):
        result = self.verify(before=self.before, before_sha256="c" * 64)
        self.assertEqual(result["status"], "MATCHED_EMPTY_PAUSED_GROUP_TYPE_BASELINE")
        self.assertNotIn("saved_scope", result)
        for error in ("missing mask", "nonterminal", "unexpected filter", "pre-existing removed group"):
            with self.subTest(error=error), self.assertRaises(ValueError):
                capture = deepcopy(self.before)
                page = capture["pages"][0]
                if error == "missing mask":
                    del page["response"]["fieldMask"]
                elif error == "nonterminal":
                    page["response"].update(nextPageToken="pending", totalResultsCount="0")
                elif error == "unexpected filter":
                    page["request"]["body"]["query"] += " AND ad_group.type = 'SEARCH_STANDARD'"
                else:
                    row = self.row(self.expected[0])
                    row["adGroup"]["status"] = "REMOVED"
                    page["response"].update(results=[row], totalResultsCount="1")
                self.reconcile(before=capture)

    def test_after_holds_missing_wrong_or_extra_names_types_and_states(self):
        for label, expected_error in (
            ("omitted type", "Unexpected or missing Ads entity fields"),
            ("different type", "SEARCH_STANDARD"),
            ("nonpaused group", "expressly Paused"),
            ("nonpaused parent", "expressly Paused"),
            ("different name", "exact reviewed paused additions"),
            ("extra group", "exact reviewed paused additions"),
            ("protected group ID", "protected parents"),
            ("duplicate ID", "duplicate saved ad-group ID"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, expected_error):
                capture = deepcopy(self.after)
                response = capture["pages"][0]["response"]
                rows = response["results"]
                if label == "omitted type":
                    rows[0]["adGroup"].pop("type")
                elif label == "different type":
                    rows[0]["adGroup"]["type"] = "SEARCH_DYNAMIC_ADS"
                elif label == "nonpaused group":
                    rows[0]["adGroup"]["status"] = "ENABLED"
                elif label == "nonpaused parent":
                    rows[0]["campaign"]["status"] = "ENABLED"
                elif label == "different name":
                    rows[0]["adGroup"]["name"] += " other"
                elif label == "extra group":
                    rows.append(self.row(dict(self.expected[0], ad_group_id="990001234567", ad_group_name="Unexpected")))
                    response["totalResultsCount"] = str(len(rows))
                elif label == "protected group ID":
                    rows[0] = self.row(dict(self.expected[0], ad_group_id="204397706314"))
                else:
                    rows[1]["adGroup"] = deepcopy(rows[0]["adGroup"])
                self.reconcile(after=capture)

    def test_rejects_missing_post_pages_and_wrong_account_parent_or_resource(self):
        for label, expected_error in (
            ("partial", "pagination is incomplete"),
            ("account", "another account"),
            ("parent", "Unexpected parent"),
            ("resource", "differs from its identity"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, expected_error):
                capture = deepcopy(self.after)
                page = capture["pages"][0]["response"]
                row = page["results"][0]
                if label == "partial":
                    page["nextPageToken"] = "missing"
                elif label == "account":
                    row["customer"]["id"] = "9388383121"
                elif label == "parent":
                    row["campaign"]["id"] = self.parents["AE"]
                else:
                    row["adGroup"]["resourceName"] = "customers/5730384686/adGroups/204397706314"
                self.reconcile(after=capture)

    def test_requires_current_paused_roster_and_separate_capture_windows(self):
        old_roster = dict(self.roster, captured_at_utc="2026-12-02 08:16:59 UTC")
        with self.assertRaisesRegex(ValueError, "current Dubai-day action window"):
            self.verify(roster=old_roster)
        wrong_roster = deepcopy(self.roster)
        selected = next(row for row in wrong_roster["campaigns"] if row["campaign_id"] == self.parents["DE"])
        selected["campaign_state"] = "Removed"
        nonscope = next(row for row in wrong_roster["campaigns"] if row["campaign_state"] == "Removed" and row is not selected)
        nonscope["campaign_state"] = "Paused"
        with self.assertRaisesRegex(ValueError, "remain Paused"):
            self.verify(roster=wrong_roster)
        with self.assertRaisesRegex(ValueError, "begin after the complete original"):
            self.reconcile(after_start=self.before["completed_at_utc"])
        with self.assertRaisesRegex(ValueError, "outside its action window"):
            self.reconcile(after=dict(self.after, started_at_utc="2026-12-03 08:18:59 UTC"))
        with self.assertRaisesRegex(ValueError, "outside its action window"):
            self.reconcile(before=dict(self.before, started_at_utc="2026-12-03 08:16:55 UTC"))

    def test_cli_holds_a_wrong_original_baseline_hash_and_never_emits_projections(self):
        files = {"csv": self.raw, "scope": json.dumps(self.scope).encode(), "roster": json.dumps(self.roster).encode(),
                 "before": json.dumps(self.before).encode(), "after": json.dumps(self.after).encode()}
        with TemporaryDirectory() as directory, patch.object(bridge, "datetime") as clock:
            clock.now.return_value = NOW
            args = {}
            for name, data in files.items():
                path = Path(directory) / name
                path.write_bytes(data)
                args[name] = [str(path), sha256(data).hexdigest()]
            command = ["groups", "--csv", *args["csv"], "--scope", *args["scope"], "--campaign-roster", *args["roster"],
                       "--before", *args["before"], "--after", *args["after"],
                       "--not-before", START, "--after-not-before", AFTER_START]
            with patch("sys.argv", command), redirect_stdout(StringIO()) as output:
                self.assertEqual(bridge.main(), 0)
            self.assertIn("saved_scope", json.loads(output.getvalue()))
            command[command.index("--before") + 2] = "0" * 64
            with patch("sys.argv", command), redirect_stdout(StringIO()) as output:
                self.assertEqual(bridge.main(), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "HOLD")
            self.assertNotIn("saved_scope", result)
            self.assertFalse(result["apply_authorized"])
