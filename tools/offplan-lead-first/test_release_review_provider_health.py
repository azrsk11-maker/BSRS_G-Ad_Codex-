"""Synthetic action-health review tests with no provider calls."""

import unittest

from release_review_provider_health import (
    DESTINATION_SHA256,
    PROVIDER_HEALTH_DOCUMENT,
    PROVIDER_HEALTH_PROVENANCE,
    PROVIDER_HEALTH_SCHEMA,
    PROVIDER_HEALTH_SOURCES,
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


if __name__ == "__main__":
    unittest.main()
