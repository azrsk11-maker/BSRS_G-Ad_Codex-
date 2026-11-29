"""Synthetic assembly cases for the current read-only review."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_current_offplan_release as checker
from release_review_ads import verify_ads_evidence
from test_release_review_ads import evidence as staged_evidence, utc
from test_release_review_authority import fixture as authority_fixture
from test_release_review_hosted import fixture as hosted_fixture


def technical_receipt():
    return {
        "schema": "bsre.private.offplan-current-release-preflight.v7", "status": "HOLD",
        "launch_ready": False, "production_change_authorized": False,
        "archives": {
            checker.FORWARD_VERSION: {"sha256": checker.FORWARD_SHA256, "members": 59},
            checker.RECOVERY_VERSION: {
                "sha256": checker.RECOVERY_SHA256, "members": 59, "base_archive_sha256": checker.FORWARD_SHA256,
            },
        },
        "delivery_test": {"conversion_sent": False, "eligible_for_measurement": False, "replayed_here": False,
                          "matched_inbox_messages": 1, "matched_sheet_rows": 1},
    }


class CurrentOffplanReleaseTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.now = checker.instant(utc("19:04:00"))
        self.review = self.root / "review.json"

    def write(self, name, data):
        raw = json.dumps(data, sort_keys=True).encode("utf-8")
        (self.root / (name + ".json")).write_bytes(raw)
        return sha256(raw).hexdigest()

    def make_review(self, documents, *, scope="fixture"):
        pins = {name: self.write(name, data) for name, data in documents.items()}
        return self.write("review", {"schema": checker.REVIEW_SCHEMA, "scope": scope,
                                     "not_before_utc": utc("19:00:00"), "documents": pins}), pins

    def report(self, pin):
        return checker.check_release(self.review, pin, now=self.now)

    def assert_no_authority(self, report):
        for key in ("publication_authorized", "tracking_publication_authorized", "ads_configuration_authorized",
                    "activation_authorized", "expenditure_authorized"):
            self.assertIs(report[key], False)
        self.assertEqual((report["network_calls"], report["production_writes"]), (0, 0))

    def test_verified_paused_ads_can_be_reported_with_technical_only_hosted_hold(self):
        inputs = {**staged_evidence("AE", "DE"), "technical_preflight": technical_receipt()}
        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertEqual(result["prelaunch"]["technical_archives"]["status"], "MATCHED")
        ads = result["prelaunch"]["paused_ads"]["evidence"]
        self.assertEqual(ads["selected_average_daily_budget_aed"], 1350)
        self.assertEqual(ads["configured_average_daily_budget_aed"], 2500)
        self.assertEqual(result["prelaunch"]["hosted_routes"]["status"], "HOLD")
        self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
        self.assertIs(result["prelaunch_evidence_matched"], False)
        self.assert_no_authority(result)

    def test_changed_document_cannot_be_substituted_for_approved_exact_bytes(self):
        pin, _ = self.make_review(staged_evidence("AE"))
        path = self.root / "ads_scope.json"
        path.write_bytes(path.read_bytes() + b" ")
        result = self.report(pin)
        self.assertEqual(result["input_failures"], {"ads_scope": "MISSING_CHANGED_OR_UNREADABLE"})
        self.assertEqual(result["prelaunch"]["paused_ads"]["missing"], ["ads_scope"])
        self.assert_no_authority(result)

    def test_unapproved_or_unknown_document_manifest_cannot_open_inputs(self):
        pin, _ = self.make_review({"unknown_file": technical_receipt()})
        for result in (self.report(pin), self.report("f" * 64)):
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["prelaunch"], {})
            self.assertEqual(result["reason"], "CURRENT_APPROVED_RELEASE_REVIEW_REQUIRED")
            self.assert_no_authority(result)

    def test_historical_or_test_conversion_technical_evidence_holds(self):
        for field, value in (("schema", "bsre.private.offplan-current-release-preflight.v6"),
                             ("delivery_test", {"conversion_sent": True})):
            receipt = technical_receipt()
            receipt[field] = value
            pin, _ = self.make_review({"technical_preflight": receipt})
            self.assertEqual(self.report(pin)["prelaunch"]["technical_archives"]["status"], "HOLD")

    def test_prelaunch_measurement_match_never_requires_postlaunch_paid_input(self):
        inputs = {**staged_evidence("AE"), "technical_preflight": technical_receipt()}
        for name in (*checker.HOSTED_DOCUMENTS, *checker.MEASUREMENT_DOCUMENTS, *checker.AUTHORITY_DOCUMENTS):
            inputs[name] = {}
        for scope in ("fixture", "business"):
            pin, pins = self.make_review(inputs, scope=scope)
            with (patch.object(checker, "R7_SHA256", pins["technical_preflight"]),
                  patch.object(checker, "verify_hosted_evidence", return_value={"public_routes": {checker.UAE: 26751}}),
                  patch.object(checker, "verify_measurement_evidence", return_value={"configured_routes": {checker.UAE: {}}}),
                  patch.object(checker, "verify_authority_evidence", return_value={"reviewed_markets": ["AE"]})):
                result = self.report(pin)
            self.assertTrue(all(gate["status"] == "MATCHED" for gate in result["prelaunch"].values()))
            self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
            self.assertIs(result["prelaunch_evidence_matched"], scope == "business")
            self.assert_no_authority(result)

    def test_all_real_sections_join_one_canonical_fixture_on_the_same_reviewed_bytes(self):
        self.now = checker.instant(utc("19:50:00"))
        inputs = staged_evidence("AE")
        _, pins = self.make_review(inputs)
        ads = verify_ads_evidence(inputs, pins, not_before=checker.instant(utc("19:00:00")), now=self.now)
        hosted, _, _ = hosted_fixture(checker.UAE)
        hosted = json.loads(json.dumps(hosted).replace("2026-11-29", "2026-11-27"))
        hosted_pin = self.write("hosted_route_receipt", hosted["hosted_route_receipt"])
        for name in ("hosted_cutover", "published_privacy", "hosted_measurement_checks"):
            hosted[name].update(scope_sha256=ads["scope_sha256"], hosted_route_receipt_sha256=hosted_pin)
        config_pin = self.write("provider_configuration", hosted["provider_configuration"])
        hosted["provider_configuration_receipt"]["configuration_sha256"] = config_pin
        hosted["hosted_measurement_checks"].update(
            published_privacy_sha256=self.write("published_privacy", hosted["published_privacy"]),
            provider_configuration_sha256=config_pin,
        )
        authority_documents, _, _ = authority_fixture()
        authority = authority_documents["authority"]
        for key in ("account_id", "scope_sha256", "selected_markets", "routes", "selected_average_daily_budget_aed"):
            authority[key] = ads[key]
        authority.update(observed_at_utc=utc("19:47:00"), valid_until_utc=utc("19:59:00"))
        coverage = authority["staffing"]["coverage_by_route"]
        authority["staffing"]["coverage_by_route"] = {checker.UAE: coverage[checker.UAE]}
        authority["market_reviews"] = {"AE": authority["market_reviews"]["AE"]}
        authority["ads_review"].update(staged_receipt_sha256=pins["ads_staged"],
                                       settings_capture_sha256=inputs["ads_staged"]["settings_capture_sha256"],
                                       destination_receipt_sha256=pins["ads_destinations"])
        inputs.update(hosted, authority=authority, technical_preflight=technical_receipt())

        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        self.assertEqual({key: gate["status"] for key, gate in result["prelaunch"].items()},
                         dict.fromkeys(result["prelaunch"], "MATCHED"))
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertFalse(result["prelaunch_evidence_matched"])
        self.assert_no_authority(result)

        inputs["hosted_cutover"]["scope_sha256"] = "f" * 64
        pin, _ = self.make_review(inputs)
        held = self.report(pin)
        self.assertEqual(held["prelaunch"]["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["prelaunch"]["hosted_routes"]["status"], "HOLD")
        self.assertEqual(held["prelaunch"]["measurement_configuration"]["reason"], "PREREQUISITE_EVIDENCE_HELD")

    def test_paid_receipt_and_serving_scope_are_joined_separately(self):
        docs = staged_evidence("AE")
        pins = {name: str(index) * 64 for index, name in enumerate(
            (*checker.ADS_DOCUMENTS, *checker.POSTLAUNCH_DOCUMENTS, "provider_configuration"), start=0)}
        pins["provider_configuration"] = "a" * 64
        account = docs["ads_staged"]["account_id"]
        ad = docs["ads_destination_review"]["ads"][0]
        ads = {"account_id": account, "scope_sha256": docs["ads_staged"]["scope_sha256"], "selected_markets": ["AE"],
               "routes": {checker.UAE: {"country": "AE"}}, "selected_average_daily_budget_aed": 1000}
        docs.update(
            ads_serving={**docs["ads_staged"], "stage": "serving", "latest_readback_utc": utc("19:03:00"),
                         "enabled_daily_budget_aed": 1000},
            ads_serving_destinations={
                "status": "MATCHED_OFFPLAN_AD_STAGE_TRANSITION", "stage": "serving", "ad_stage_transition_verified": True,
                "activation_sha256": pins["ads_serving"], "staged_sha256": pins["ads_staged"],
                "staged_ad_receipt_sha256": pins["ads_destinations"], "review_sha256": pins["ads_destination_review"],
                "staged_ad_capture_sha256": docs["ads_destinations"]["capture_sha256"],
                "scope_sha256": ads["scope_sha256"], "reference_sha256": docs["ads_staged"]["reference_sha256"],
                "account_id": account, "launch_authorized": False, "not_before_utc": utc("19:02:30"),
                "latest_ad_readback_utc": utc("19:03:20"),
            },
            provider_paid_receipt={
                "status": "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE", "configuration_evidence_matched": True,
                "paid_attribution_evidence_matched": True, "configuration_sha256": pins["provider_configuration"],
                "paid_sha256": pins["provider_paid_evidence"], "activation_authorized": False,
            },
            provider_paid_evidence={
                "schema": "bsre.offplan.genuine-paid-receipt.v1", "configuration_sha256": pins["provider_configuration"],
                "paid_click": {**{key: ad[key] for key in ("campaign_id", "ad_group_id", "ad_id")},
                               "url": ad["final_url"], "account": account, "clicked_at_utc": utc("19:03:05")},
                "receipt": {"url": ad["final_url"], "record_kind": "GENUINE_ENQUIRY", "measurement_eligible": True,
                            "archive_sha256": checker.FORWARD_SHA256, "replayed": False,
                            "accepted_at_utc": utc("19:03:15")},
                "provider": {"conversion_at_utc": utc("19:03:22")},
            },
        )
        self.assertEqual(checker.verify_postlaunch(docs, pins, ads, self.now),
                         {"supported_route": checker.UAE, "genuine_paid_receipt_matched": True})
        for name, key, value in (("ads_serving", "enabled_daily_budget_aed", 2500),
                                 ("ads_serving_destinations", "stage", "rollback"),
                                 ("provider_paid_receipt", "configuration_sha256", "f" * 64)):
            altered = deepcopy(docs)
            altered[name][key] = value
            with self.assertRaises(ValueError):
                checker.verify_postlaunch(altered, pins, ads, self.now)
        docs["provider_paid_evidence"]["paid_click"]["clicked_at_utc"] = utc("19:02:10")
        with self.assertRaises(ValueError):
            checker.verify_postlaunch(docs, pins, ads, self.now)
