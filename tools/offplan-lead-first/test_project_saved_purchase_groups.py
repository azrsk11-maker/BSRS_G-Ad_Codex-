"""Verify the saved group handoff with synthetic original Search captures."""

from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

import build_paused_group_validation as validation
import check_paused_group_type_readback as bridge
import project_saved_purchase_groups as handoff
import test_check_paused_group_type_readback as fixtures


class SavedPurchaseGroupHandoffTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.PausedGroupTypeBridgeTest()
        self.fixture.setUp()
        self.scope = self.fixture.scope | {"groups": [row for row in self.fixture.scope["groups"]
                                                     if row["locale"] in handoff.FIRST_PAID_LOCALES]}
        csv_fixture = fixtures.group_fixtures.PausedGroupCreationDeltaTest()
        csv_fixture.setUp()
        self.raw = csv_fixture.group_csv(self.scope)
        self.scope_raw = bridge.artifact(self.scope)["utf8_json"].encode("utf-8")
        pins = patch.multiple(handoff, FIRST_PAID_CSV_SHA256=sha256(self.raw).hexdigest(),
                              FIRST_PAID_SCOPE_SHA256=sha256(self.scope_raw).hexdigest())
        pins.start()
        self.addCleanup(pins.stop)
        self.kept = [row for row in self.fixture.expected if row["locale"] in handoff.FIRST_PAID_LOCALES]
        self.after = deepcopy(self.fixture.after)
        self.after["pages"][0]["response"].update(totalResultsCount="5", results=[self.fixture.row(row) for row in self.kept])
        self.baseline = {"roster_sha256": "a" * 64, "not_before": fixtures.START, "now": fixtures.NOW,
                         "before": self.fixture.before, "before_sha256": "b" * 64}
        self.capture_pins = self.baseline | {"csv_sha256": handoff.FIRST_PAID_CSV_SHA256,
                                            "scope_sha256": handoff.FIRST_PAID_SCOPE_SHA256}
        request = validation.build(self.raw, self.scope, self.fixture.roster, **self.capture_pins)["request"]
        self.validation = {"schema": validation.SCHEMA, "source": validation.SOURCE, "account_id": self.fixture.account,
                           "changes_made": False, "started_at_utc": "2026-12-03 08:18:01 UTC",
                           "completed_at_utc": "2026-12-03 08:18:02 UTC", "request": request,
                           "http_status": 200, "response": {}}
        self.delta = {"after": self.after, "after_sha256": "d" * 64, "after_not_before": fixtures.AFTER_START}

    def project(self, **overrides):
        inputs = self.baseline | self.delta | {"group_validation": self.validation, "group_validation_sha256": "c" * 64}
        return handoff.project(self.raw, self.scope_raw, self.fixture.roster, **(inputs | overrides))

    def test_only_projects_purchase_rows_and_preserves_native_snapshot_bytes(self):
        outputs = self.project()
        manifest = json.loads(outputs[handoff.MANIFEST])
        scope = json.loads(outputs[handoff.SCOPE_FILE])
        reference = bridge.verify(self.raw, self.scope, self.fixture.roster, **self.capture_pins, **self.delta)
        self.assertEqual(scope["groups"], [row for row in self.kept if row["locale"] in handoff.REVIEW_GROUPS])
        self.assertEqual(manifest["five_saved_scope_sha256"], reference["saved_scope"]["sha256"])
        self.assertEqual(manifest["validation_sha256"], "c" * 64)
        self.assertEqual(manifest["after_sha256"], "d" * 64)
        self.assertTrue(manifest["keyword_baseline_required"])
        self.assertFalse(manifest["provider_provenance_verified_here"])
        self.assertFalse(manifest["apply_authorized"])
        for market in ("DE", "FR", "IN"):
            name = f"NATIVE_GROUPS_{market}.private.json"
            self.assertEqual(outputs[name], reference["native_group_readbacks"][market]["utf8_json"].encode("utf-8"))
            self.assertEqual(manifest["files"][name], sha256(outputs[name]).hexdigest())
        self.assertEqual(json.loads(outputs["NATIVE_GROUPS_DE.private.json"])["view_total"], 2)
        self.assertNotIn("NATIVE_GROUPS_TW.private.json", outputs)
        self.assertEqual(self.project(), outputs)

    def test_missing_or_unordered_provider_evidence_holds(self):
        for options in ({"before": None}, {"after": None}, {"group_validation": None},
                        {"after_not_before": "2026-12-03 08:18:02 UTC"}):
            with self.subTest(key=tuple(options)), self.assertRaises(ValueError):
                self.project(**options)

    def test_uses_exact_validate_only_request_and_exact_after_delta(self):
        wrong = deepcopy(self.validation)
        wrong["request"]["body"]["validateOnly"] = False
        with self.assertRaisesRegex(ValueError, "Captured request differs"):
            self.project(group_validation=wrong)
        with self.assertRaises(ValueError):
            self.project(after=self.fixture.after)
        wrong_after = deepcopy(self.after)
        wrong_after["pages"][0]["response"]["results"][0]["adGroup"]["status"] = "ENABLED"
        with self.assertRaisesRegex(ValueError, "remain expressly Paused"):
            self.project(after=wrong_after)

    def test_unreviewed_original_packet_bytes_hold(self):
        with self.assertRaisesRegex(ValueError, "exact first-paid group scope"):
            handoff.project(self.raw, self.scope_raw + b"\n", self.fixture.roster, **self.baseline, **self.delta,
                            group_validation=self.validation, group_validation_sha256="c" * 64)
