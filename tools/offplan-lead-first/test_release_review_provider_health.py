"""Synthetic action-health review tests with no provider calls."""

from hashlib import sha256
import json
import unittest

from release_review_provider_health import (
    DESTINATION_SHA256,
    DETAIL_DOCUMENT,
    NATIVE_HEALTH_DOCUMENTS,
    PROVIDER_HEALTH_DOCUMENT,
    PROVIDER_HEALTH_PROVENANCE,
    PROVIDER_HEALTH_SCHEMA,
    PROVIDER_HEALTH_SOURCES,
    SUMMARY_DOCUMENT,
    native_pair_digest,
    verify_provider_health,
)
from test_release_review_hosted import EARLIEST, IN, NOW, UAE, fixture, measurement


def inputs(*routes):
    documents, pins, ads = fixture(*routes)
    if IN in routes:
        documents["india_provider_configuration"]["gtm"]["observed_at_utc"] = "2026-11-29T19:55:00Z"
        browser_checks = documents["hosted_measurement_checks"]
        browser_checks["observed_at_utc"] = "2026-11-29T19:56:00Z"
        browser_checks["routes"][IN]["granted_ads_transport"]["observed_at_utc"] = browser_checks["observed_at_utc"]
    configured = measurement(documents, pins, ads)
    config_name = "provider_configuration" if UAE in routes else "india_provider_configuration"
    documents[PROVIDER_HEALTH_DOCUMENT] = {
        "schema": PROVIDER_HEALTH_SCHEMA,
        "provenance": PROVIDER_HEALTH_PROVENANCE,
        "observed_at_utc": "2026-11-29T19:56:00Z",
        "source_evidence_sha256": "d" * 64,
        "account_id": ads["account_id"],
        "scope_sha256": ads["scope_sha256"],
        "action_id": documents[config_name]["ads"]["action_id"],
        "destination_sha256": DESTINATION_SHA256,
        "configuration_sha256_by_route": {
            route: config["configuration_sha256"] for route, config in configured["configured_routes"].items()
        },
        "summary_tracking_status": "Awaiting conversions",
        "blocking_setup_issues": [],
        "readback_sources": dict(PROVIDER_HEALTH_SOURCES),
    }
    pins.update({"ads_scope": ads["scope_sha256"], PROVIDER_HEALTH_DOCUMENT: "e" * 64})
    return documents, pins, ads, configured


def native_health_captures(health):
    action = {
        "account_id": health["account_id"],
        "action_name": "BSRE Accepted Enquiry (Secondary)",
        "tracking_status": health["summary_tracking_status"],
        "observed_at_utc": health["observed_at_utc"],
    }
    return {
        SUMMARY_DOCUMENT: {
            **action,
            "schema": "bsre.private.ads-action-summary.v1",
            "source": "AUTHENTICATED_GOOGLE_ADS_CONVERSIONS_SUMMARY",
            "range_shown": "Nov 23 – Nov 29, 2026",
            "source_label": "Website",
            "optimization_label": "Secondary",
            "all_conversions": 0,
            "all_conversion_value": 0,
            "exact_action_id_verified_in_this_view": False,
            "action_detail_verified_in_this_view": False,
            "configuration_changes": 0,
            "test_conversion_requests": 0,
        },
        DETAIL_DOCUMENT: {
            **action,
            "schema": "bsre.private.ads-action-detail-diagnostic.v1",
            "source": "AUTHENTICATED_GOOGLE_ADS_EXACT_ACTION_DETAILS",
            "conversion_action_id": health["action_id"],
            "blocking_issue": None,
            "provider_details": None,
            "settings_saved": False,
            "form_submissions": 0,
            "conversion_requests": 0,
        },
    }


def pin_native_health(documents, pins):
    for name in NATIVE_HEALTH_DOCUMENTS:
        pins[name] = sha256(json.dumps(documents[name], sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    health = documents[PROVIDER_HEALTH_DOCUMENT]
    health["source_evidence_sha256"] = native_pair_digest(pins)


class ProviderHealthTests(unittest.TestCase):
    def setUp(self):
        self.documents, self.pins, self.ads, self.configured = inputs(UAE)
        self.health = self.documents[PROVIDER_HEALTH_DOCUMENT]

    def verify(self):
        return verify_provider_health(self.documents, self.pins, self.ads, self.configured,
                                      not_before=EARLIEST, now=NOW)

    def test_active_and_awaiting_match_without_conversion_history(self):
        for status in ("Active", "Awaiting conversions"):
            with self.subTest(status=status):
                self.health["summary_tracking_status"] = status
                self.assertEqual(self.verify(), {
                    "status": "PROVIDER_ACTION_HEALTH_MATCHED",
                    "observed_at_utc": self.health["observed_at_utc"],
                    "summary_tracking_status": status,
                })

    def test_match_requires_an_explicit_healthy_summary_status(self):
        for status in ("Needs attention", "Misconfigured", "Unverified", "Unknown", "active", None, []):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "action health must"):
                self.health["summary_tracking_status"] = status
                self.verify()

    def test_match_requires_strictly_empty_blocking_issues(self):
        for issues in (["Google tag needs attention"], {}, "", None, False):
            with self.subTest(issues=issues), self.assertRaisesRegex(ValueError, "no blocking setup issues"):
                self.health["blocking_setup_issues"] = issues
                self.verify()

    def test_match_requires_pinned_authentic_summary_and_detail_sources(self):
        for field, value, message in (
            ("readback_sources", {"summary": PROVIDER_HEALTH_SOURCES["summary"]}, "Summary and exact action detail"),
            ("provenance", "UNAUTHENTICATED", "Expected authenticated"),
            ("source_evidence_sha256", "not-a-digest", "Expected authenticated"),
        ):
            with self.subTest(field=field):
                expected = self.health[field]
                self.health[field] = value
                with self.assertRaisesRegex(ValueError, message):
                    self.verify()
                self.health[field] = expected
        del self.pins[PROVIDER_HEALTH_DOCUMENT]
        with self.assertRaisesRegex(ValueError, "Pinned provider_action_health evidence is required"):
            self.verify()

    def test_rejects_crossed_ads_and_configuration_identities(self):
        for field, value in (
            ("account_id", "100-000-0000"),
            ("scope_sha256", "a" * 64),
            ("action_id", "1000000000"),
            ("destination_sha256", "b" * 64),
            ("configuration_sha256_by_route", {UAE: "c" * 64}),
        ):
            with self.subTest(field=field):
                expected = self.health[field]
                self.health[field] = value
                with self.assertRaisesRegex(ValueError, "Action health does not match"):
                    self.verify()
                self.health[field] = expected
        self.pins["ads_scope"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "Action health does not match"):
            self.verify()

    def test_mixed_scope_requires_both_configurations_and_the_later_observation(self):
        self.documents, self.pins, self.ads, self.configured = inputs(UAE, IN)
        health = self.documents[PROVIDER_HEALTH_DOCUMENT]
        health["observed_at_utc"] = self.configured["hosted_checks_observed_at_utc"]
        self.assertEqual(self.verify()["observed_at_utc"], "2026-11-29T19:56:00Z")
        health["observed_at_utc"] = "2026-11-29T19:55:59Z"
        with self.assertRaisesRegex(ValueError, "outside the current review window"):
            self.verify()
        health["observed_at_utc"] = "2026-11-29T19:56:00Z"
        del health["configuration_sha256_by_route"][IN]
        with self.assertRaisesRegex(ValueError, "Action health does not match"):
            self.verify()

    def test_action_observation_at_window_end_matches_and_later_holds(self):
        self.health["observed_at_utc"] = "2026-11-29T20:00:00Z"
        self.assertEqual(self.verify()["observed_at_utc"], "2026-11-29T20:00:00Z")
        self.health["observed_at_utc"] = "2026-11-29T20:00:01Z"
        with self.assertRaisesRegex(ValueError, "outside the current review window"):
            self.verify()

    def test_action_observation_must_follow_the_hosted_measurement_readback(self):
        self.health["observed_at_utc"] = "2026-11-29T19:44:59Z"
        with self.assertRaisesRegex(ValueError, "outside the current review window"):
            self.verify()
        current = self.configured["hosted_checks_observed_at_utc"]
        self.health["observed_at_utc"] = current
        self.assertEqual(self.verify()["observed_at_utc"], current)

    def test_holds_without_matched_configuration_for_the_exact_selected_routes(self):
        self.configured["configured_routes"].clear()
        with self.assertRaisesRegex(ValueError, "Unexpected configured action routes"):
            self.verify()
        self.configured["status"] = "HOSTED_MEASUREMENT_CONFIG_HOLD"
        with self.assertRaisesRegex(ValueError, "Matched provider configuration is required"):
            self.verify()


class NativeProviderHealthTests(unittest.TestCase):
    def setUp(self):
        self.documents, self.pins, self.ads, self.configured = inputs(UAE)
        self.health = self.documents[PROVIDER_HEALTH_DOCUMENT]
        self.documents.update(native_health_captures(self.health))
        self.summary = self.documents[SUMMARY_DOCUMENT]
        self.detail = self.documents[DETAIL_DOCUMENT]
        pin_native_health(self.documents, self.pins)

    def verify(self):
        return verify_provider_health(self.documents, self.pins, self.ads, self.configured,
                                      not_before=EARLIEST, now=NOW, require_native=True)

    def test_native_pair_is_bound_to_both_document_pins(self):
        pins = {SUMMARY_DOCUMENT: "a" * 64, DETAIL_DOCUMENT: "b" * 64, PROVIDER_HEALTH_DOCUMENT: "c" * 64}
        expected = sha256((
            f'{{"provider_action_detail":"{pins[DETAIL_DOCUMENT]}",'
            f'"provider_action_summary":"{pins[SUMMARY_DOCUMENT]}"}}'
        ).encode("utf-8")).hexdigest()
        self.assertEqual(native_pair_digest(pins), expected)
        self.health["source_evidence_sha256"] = self.pins[SUMMARY_DOCUMENT]
        with self.assertRaises(ValueError):
            self.verify()

    def test_native_healthy_pair_allows_zero_conversion_history(self):
        for status in ("Active", "Awaiting conversions"):
            with self.subTest(status=status):
                self.health["summary_tracking_status"] = self.summary["tracking_status"] = status
                self.detail["tracking_status"] = status
                self.summary["observed_at_utc"] = "2026-11-29T19:56:00Z"
                self.detail["observed_at_utc"] = "2026-11-29T19:56:00.799Z"
                pin_native_health(self.documents, self.pins)
                result = self.verify()
                self.assertEqual(result["status"], "PROVIDER_ACTION_HEALTH_MATCHED")
                self.assertEqual(result["observed_at_utc"], self.health["observed_at_utc"])
                self.assertEqual(result["summary_tracking_status"], status)

    def test_rejects_missing_capture_or_pin(self):
        for evidence in (self.documents, self.pins):
            for name in NATIVE_HEALTH_DOCUMENTS:
                with self.subTest(name=name, missing_document=evidence is self.documents):
                    value = evidence.pop(name)
                    try:
                        with self.assertRaises(ValueError):
                            self.verify()
                    finally:
                        evidence[name] = value

    def test_rejects_repinned_native_identity_changes(self):
        for capture, field, value in (
            (self.summary, "account_id", "100-000-0000"),
            (self.summary, "action_name", "Other Website Action"),
            (self.detail, "account_id", "100-000-0000"),
            (self.detail, "action_name", "Other Website Action"),
            (self.detail, "conversion_action_id", "1000000000"),
        ):
            with self.subTest(schema=capture["schema"], field=field):
                self.check_repinned_change(capture, field, value)

    def test_rejects_repinned_native_status_conflicts_and_blocking_issue(self):
        for capture, field, value in (
            (self.summary, "tracking_status", "Active"),
            (self.detail, "tracking_status", "Active"),
            (self.detail, "tracking_status", "Misconfigured"),
            (self.detail, "blocking_issue", "Conversion has never received data"),
        ):
            with self.subTest(schema=capture["schema"], field=field, value=value):
                self.check_repinned_change(capture, field, value)

    def test_rejects_repinned_blocking_diagnostic_in_provider_details(self):
        for diagnostic in (
            "Your conversion has never received a tag ping or attribution data.",
            "Error: Conversion has never received data",
        ):
            with self.subTest(diagnostic=diagnostic):
                self.check_repinned_change(self.detail, "provider_details", diagnostic)

    def test_accepts_informational_provider_details_with_zero_history(self):
        self.detail["provider_details"] = "No conversions in the selected date range."
        pin_native_health(self.documents, self.pins)
        self.assertEqual(self.verify()["status"], "PROVIDER_ACTION_HEALTH_MATCHED")

    def test_rejects_repinned_captures_with_actions_taken(self):
        for capture, field, value in (
            (self.summary, "configuration_changes", 1),
            (self.summary, "test_conversion_requests", 1),
            (self.detail, "settings_saved", True),
            (self.detail, "form_submissions", 1),
            (self.detail, "conversion_requests", 1),
        ):
            with self.subTest(field=field):
                self.check_repinned_change(capture, field, value)

    def test_native_times_match_review_window_capture_order_and_wrapper(self):
        self.configured["hosted_checks_observed_at_utc"] = self.health["observed_at_utc"]
        for summary_at, detail_at, wrapper_at in (
            ("19:55:59.999Z", "19:56:00Z", "19:56:00Z"),
            ("19:56:00.800Z", "19:56:00.799Z", "19:56:00Z"),
            ("19:56:00Z", "19:56:01Z", "19:56:00Z"),
            ("20:00:00Z", "20:00:00.001Z", "20:00:00Z"),
        ):
            with self.subTest(summary_at=summary_at, detail_at=detail_at, wrapper_at=wrapper_at):
                self.summary["observed_at_utc"] = f"2026-11-29T{summary_at}"
                self.detail["observed_at_utc"] = f"2026-11-29T{detail_at}"
                self.health["observed_at_utc"] = f"2026-11-29T{wrapper_at}"
                pin_native_health(self.documents, self.pins)
                with self.assertRaises(ValueError):
                    self.verify()

    def check_repinned_change(self, capture, field, value):
        expected = capture[field]
        capture[field] = value
        pin_native_health(self.documents, self.pins)
        try:
            with self.assertRaises(ValueError):
                self.verify()
        finally:
            capture[field] = expected
            pin_native_health(self.documents, self.pins)


if __name__ == "__main__":
    unittest.main()
