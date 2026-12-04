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

    def apply_evidence(self):
        request = deepcopy(self.validation["request"])
        request["body"]["validateOnly"] = False
        resource_names = [result["adGroup"]["resourceName"] for result in self.after["pages"][0]["response"]["results"]]
        approval = {
            "schema": handoff.APPROVAL_SCHEMA, "source": handoff.APPROVAL_SOURCE, "account_id": self.fixture.account,
            "first_paid_scope_sha256": handoff.FIRST_PAID_SCOPE_SHA256, "before_sha256": self.baseline["before_sha256"],
            "validation_sha256": "c" * 64, "apply_request_sha256": bridge.artifact(request)["sha256"],
            "decision_evidence_sha256": "e" * 64, "approved_at_utc": "2026-12-03 08:18:10 UTC",
            "valid_until_utc": "2026-12-03 08:23:00 UTC",
        }
        capture = {
            "schema": handoff.APPLY_SCHEMA, "source": handoff.APPLY_SOURCE, "account_id": self.fixture.account,
            "validation_sha256": "c" * 64, "approval_sha256": bridge.artifact(approval)["sha256"],
            "started_at_utc": "2026-12-03 08:18:20 UTC", "completed_at_utc": "2026-12-03 08:18:30 UTC",
            "request": request, "http_status": 200,
            "response": {"results": [{"resourceName": name} for name in reversed(resource_names)]},
        }
        return capture, approval

    def pinned_apply(self, capture, approval):
        return {"group_apply": capture, "group_apply_sha256": bridge.artifact(capture)["sha256"],
                "apply_approval": approval, "apply_approval_sha256": bridge.artifact(approval)["sha256"]}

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

    def test_legacy_handoff_preserves_all_output_bytes(self):
        outputs = self.project()
        self.assertEqual({name: sha256(raw).hexdigest() for name, raw in outputs.items()}, {
            handoff.SCOPE_FILE: "6d5640ad04b0d220f4ebbffc9bbe2d4492cb3209d939b90cc1f27357272fe496",
            "NATIVE_GROUPS_DE.private.json": "027e3f65739b8081a027870bac08d23b5d741c5da90085fc410032f397abbf67",
            "NATIVE_GROUPS_FR.private.json": "99d940a6c149f2b30780027c35e0233cc1b087d763ef485aed51d8258510194a",
            "NATIVE_GROUPS_IN.private.json": "6b44b53128e1e97313bcd0e62d44f16026f4597db02583da14798bbb2734bea7",
            handoff.MANIFEST: "c16879989676752dbd1880b502983f496c4947e1e9a2d95501695b784ab048dd",
        })

    def test_original_apply_is_bound_to_approval_and_all_saved_ids_in_any_response_order(self):
        capture, approval = self.apply_evidence()
        inputs = self.pinned_apply(capture, approval)
        legacy = self.project()
        outputs = self.project(**inputs)
        self.assertEqual(outputs.keys(), legacy.keys())
        self.assertEqual({k: v for k, v in outputs.items() if k != handoff.MANIFEST},
                         {k: v for k, v in legacy.items() if k != handoff.MANIFEST})
        manifest = json.loads(outputs[handoff.MANIFEST])
        self.assertEqual(manifest, json.loads(legacy[handoff.MANIFEST]) | {
            "schema": "bsre.offplan.saved-purchase-group-handoff.v2",
            "provider_apply_capture_matched": True,
            "group_apply_sha256": inputs["group_apply_sha256"],
            "apply_approval_sha256": inputs["apply_approval_sha256"],
            "apply_completed_utc": capture["completed_at_utc"],
        })
        self.assertIs(manifest["apply_authorized"], False)
        self.assertIs(manifest["provider_provenance_verified_here"], False)

    def test_apply_capture_approval_and_their_pins_are_all_required(self):
        inputs = self.pinned_apply(*self.apply_evidence())
        for field in inputs:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.project(**(inputs | {field: None}))

    def test_repinned_crossed_apply_or_approval_is_held(self):
        for field, value in (
            ("account_id", "000-000-0000"), ("source", "UNREVIEWED_OWNER_DECISION"),
            ("first_paid_scope_sha256", "f" * 64), ("before_sha256", "f" * 64),
            ("validation_sha256", "f" * 64), ("apply_request_sha256", "f" * 64),
            ("decision_evidence_sha256", "unverified"),
        ):
            with self.subTest(approval_field=field), self.assertRaises(ValueError):
                capture, approval = self.apply_evidence()
                approval[field] = value
                capture["approval_sha256"] = bridge.artifact(approval)["sha256"]
                self.project(**self.pinned_apply(capture, approval))
        for field, value in (
            ("account_id", "000-000-0000"), ("source", validation.SOURCE),
            ("approval_sha256", "f" * 64), ("validation_sha256", "f" * 64), ("http_status", 403),
        ):
            with self.subTest(capture_field=field), self.assertRaises(ValueError):
                capture, approval = self.apply_evidence()
                capture[field] = value
                self.project(**self.pinned_apply(capture, approval))

    def test_repinned_apply_times_must_bind_exact_review_window(self):
        for which, field, value in (
            ("approval", "approved_at_utc", "2026-12-03 08:18:01 UTC"),
            ("capture", "started_at_utc", "2026-12-03 08:18:09 UTC"),
            ("capture", "completed_at_utc", "2026-12-03 08:18:19 UTC"),
            ("approval", "valid_until_utc", "2026-12-03 08:18:29 UTC"),
            ("capture", "completed_at_utc", "2026-12-03 08:19:01 UTC"),
        ):
            with self.subTest(which=which, field=field, value=value), self.assertRaises(ValueError):
                capture, approval = self.apply_evidence()
                evidence = approval if which == "approval" else capture
                evidence[field] = value
                capture["approval_sha256"] = bridge.artifact(approval)["sha256"]
                self.project(**self.pinned_apply(capture, approval))

    def test_apply_timestamps_can_share_permitted_boundary_seconds(self):
        for when in (self.validation["completed_at_utc"], self.delta["after_not_before"]):
            with self.subTest(when=when):
                capture, approval = self.apply_evidence()
                approval.update(approved_at_utc=when, valid_until_utc=when)
                capture.update(started_at_utc=when, completed_at_utc=when,
                               approval_sha256=bridge.artifact(approval)["sha256"])
                manifest = json.loads(self.project(**self.pinned_apply(capture, approval))[handoff.MANIFEST])
                self.assertEqual(manifest["apply_completed_utc"], when)

    def test_repinned_apply_request_allows_only_the_validate_only_switch(self):
        for mutation in ("validate-only", "partial-failure", "enabled-group", "operation-order"):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                capture, approval = self.apply_evidence()
                body = capture["request"]["body"]
                if mutation == "validate-only":
                    body["validateOnly"] = True
                elif mutation == "partial-failure":
                    body["partialFailure"] = True
                elif mutation == "enabled-group":
                    body["operations"][0]["create"]["status"] = "ENABLED"
                else:
                    body["operations"].reverse()
                approval["apply_request_sha256"] = bridge.artifact(capture["request"])["sha256"]
                capture["approval_sha256"] = bridge.artifact(approval)["sha256"]
                self.project(**self.pinned_apply(capture, approval))

    def test_repinned_apply_response_requires_every_exact_saved_group_and_no_error(self):
        for mutation in ("partial-error", "top-level-error", "missing-result", "duplicate-id", "cross-account", "wrong-id",
                         "unexpected-result-fields"):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                capture, approval = self.apply_evidence()
                response = capture["response"]
                results = response["results"]
                if mutation == "partial-error":
                    response["partialFailureError"] = {"code": 3}
                elif mutation == "top-level-error":
                    response["error"] = {"code": 403}
                elif mutation == "missing-result":
                    results.pop()
                elif mutation == "duplicate-id":
                    results[0] = results[1].copy()
                elif mutation == "cross-account":
                    group_id = results[0]["resourceName"].split("/")[-1]
                    results[0]["resourceName"] = f"customers/0000000000/adGroups/{group_id}"
                elif mutation == "wrong-id":
                    owner = self.fixture.account.replace("-", "")
                    results[0]["resourceName"] = f"customers/{owner}/adGroups/999999999999"
                else:
                    results[0]["adGroup"] = {"status": "PAUSED"}
                self.project(**self.pinned_apply(capture, approval))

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
