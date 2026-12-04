"""Verify the projected group packet with the existing offline Ads checks."""

from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

import build_paused_group_validation as validation
import check_paused_group_type_readback as bridge
import project_first_paid_group_scope as projection
from test_check_paused_group_type_readback import AFTER_START, NOW, START
import test_check_paused_group_type_readback as fixtures


class FirstPaidGroupScopeTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.PausedGroupTypeBridgeTest()
        self.fixture.setUp()
        self.original_csv = self.fixture.raw
        self.original_scope = json.dumps(self.fixture.scope).encode("utf-8")
        pins = {"ORIGINAL_CSV_SHA256": sha256(self.original_csv).hexdigest(),
                "ORIGINAL_SCOPE_SHA256": sha256(self.original_scope).hexdigest()}
        source_pins = patch.multiple(projection, **pins)
        source_pins.start()
        self.addCleanup(source_pins.stop)
        self.files = projection.project(self.original_csv, self.original_scope)
        self.raw = self.files[projection.GROUP_CSV]
        self.scope = json.loads(self.files[projection.GROUP_SCOPE])
        self.manifest = json.loads(self.files[projection.MANIFEST])
        self.arguments = {"csv_sha256": self.manifest["files"][projection.GROUP_CSV],
                          "scope_sha256": self.manifest["files"][projection.GROUP_SCOPE],
                          "roster_sha256": "a" * 64, "not_before": START, "now": NOW}

    def test_exact_projection_reuses_the_complete_four_parent_search(self):
        self.assertEqual(self.files, projection.project(self.original_csv, self.original_scope))
        names = {row["ad_group_name"] for row in self.scope["groups"]}
        self.assertEqual({row["locale"] for row in self.scope["groups"]}, projection.PAID_LOCALES)
        self.assertTrue(all(row["ad_group_id"] is None for row in self.scope["groups"]))
        self.assertEqual(len(names), 5)
        self.assertEqual(self.manifest["import_readiness"], "HOLD")
        self.assertTrue(self.manifest["original_all_status_group_baseline_required"])
        self.assertFalse(self.manifest["apply_authorized"])
        result = bridge.verify(self.raw, self.scope, self.fixture.roster, **self.arguments)
        self.assertEqual(result["request"], self.fixture.request)
        self.assertEqual(result["selected_groups"], 5)

    def test_exact_inputs_are_required(self):
        for changed_csv, changed_scope in ((self.original_csv + b"\n", self.original_scope),
                                           (self.original_csv, self.original_scope + b"\n")):
            with self.subTest(csv_changed=changed_csv != self.original_csv), self.assertRaises(ValueError):
                projection.project(changed_csv, changed_scope)

    def test_validation_keeps_operations_paused_and_rejects_other_scopes(self):
        with self.assertRaisesRegex(ValueError, "complete original before"):
            validation.build(self.raw, self.scope, self.fixture.roster, **self.arguments,
                             before=None, before_sha256=None)
        before = deepcopy(self.fixture.before)
        before["pages"][0]["response"].update(totalResultsCount="1", results=[self.fixture.row(self.fixture.expected[-1])])
        with self.assertRaisesRegex(ValueError, "already contain an ad group"):
            validation.build(self.raw, self.scope, self.fixture.roster, **self.arguments,
                             before=before, before_sha256="b" * 64)
        args = self.arguments | {"before": self.fixture.before, "before_sha256": "b" * 64}
        held = validation.build(self.raw, self.scope, self.fixture.roster, **args)
        body = held["request"]["body"]
        self.assertTrue(body["validateOnly"])
        self.assertFalse(body["partialFailure"])
        self.assertEqual(body["operations"], [{"create": {
            "campaign": f"customers/5730384686/campaigns/{row['campaign_id']}", "name": row["ad_group_name"],
            "status": "PAUSED", "type": "SEARCH_STANDARD"}} for row in self.scope["groups"]])
        receipt = {"schema": validation.SCHEMA, "source": validation.SOURCE, "account_id": self.fixture.account,
                   "changes_made": False, "started_at_utc": AFTER_START, "completed_at_utc": AFTER_START,
                   "request": deepcopy(held["request"]), "http_status": 200, "response": {"results": []}}
        matched = validation.build(self.raw, self.scope, self.fixture.roster, **args, validation=receipt,
                                   validation_sha256="c" * 64)
        self.assertTrue(matched["provider_validation_capture_matched"])
        self.assertFalse(matched["provider_provenance_verified_here"])
        self.assertFalse(matched["apply_authorized"])
        other = validation.build(self.original_csv, self.fixture.scope, self.fixture.roster,
                                 **(args | {"csv_sha256": sha256(self.original_csv).hexdigest(),
                                            "scope_sha256": sha256(self.original_scope).hexdigest()}))
        self.assertEqual(len(other["request"]["body"]["operations"]), 7)
        receipt["request"] = other["request"]
        with self.assertRaisesRegex(ValueError, "differs from validate-only request"):
            validation.build(self.raw, self.scope, self.fixture.roster, **args, validation=receipt,
                             validation_sha256="c" * 64)

    def test_after_readback_retains_only_the_five_observed_saved_ids(self):
        after = deepcopy(self.fixture.after)
        selected = [group for group in self.fixture.expected if group["locale"] in projection.PAID_LOCALES]
        after["pages"][0]["response"].update(totalResultsCount="5", results=[self.fixture.row(group) for group in selected])
        options = self.arguments | {"before": self.fixture.before, "before_sha256": "b" * 64,
                                    "after_sha256": "c" * 64, "after_not_before": AFTER_START}
        delta = bridge.verify(self.raw, self.scope, self.fixture.roster, after=after, **options)
        self.assertEqual(delta["status"], "MATCHED_PAUSED_SEARCH_STANDARD_GROUP_DELTA")
        saved = json.loads(delta["saved_scope"]["utf8_json"])
        self.assertEqual({row["ad_group_id"] for row in saved["groups"]}, {row["ad_group_id"] for row in selected})
        self.assertFalse(delta["apply_authorized"])
        with self.assertRaises(ValueError):
            bridge.verify(self.raw, self.scope, self.fixture.roster, after=self.fixture.after, **options)
