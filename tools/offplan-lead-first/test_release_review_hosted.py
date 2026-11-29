"""Synthetic evidence tests. No WordPress, Ads, GTM or other provider calls."""

from datetime import datetime, timezone
import unittest

from check_ads_settings_readback import read_plan
import release_review_hosted as review


NOW = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
EARLIEST = datetime(2026, 11, 29, 19, 35, tzinfo=timezone.utc)
IN = review.INDIA
UAE = review.UAE


def observed(provenance, minute, digest):
    return {
        "provenance": provenance, "observed_at_utc": f"2026-11-29T19:{minute}:00Z",
        "source_evidence_sha256": digest * 64,
    }


def fixture(*selected):
    plan, _ = read_plan()
    policy = plan["accepted_conversion_policy"]
    pins = {name: format(index, "x") * 64
            for index, name in enumerate(review.HOSTED_DOCUMENTS + review.MEASUREMENT_DOCUMENTS, start=1)}
    routes = {path: {"country": "AE" if path == UAE else review.LOCALES[path].rsplit("-", 1)[-1],
                     "locale": "en-AE" if path == UAE else review.LOCALES[path]} for path in selected}
    ads = {"account_id": plan["account_id"], "scope_sha256": "f" * 64, "routes": routes,
           "selected_markets": sorted({route["country"] for route in routes.values()}),
           "selected_average_daily_budget_aed": 1000}
    public = {UAE: review.CANONICAL_PAGE_ID, **{path: review.INDIA_PAGE_ID for path in selected if path == IN}}
    shared = {"site_origin": review.SITE, "scope_sha256": ads["scope_sha256"],
              "hosted_route_receipt_sha256": pins["hosted_route_receipt"]}
    documents = {}
    documents["hosted_route_receipt"] = {
        "status": "HOSTED_ROUTE_IDENTITY_RECONCILED", "scope": "HOSTED_ROUTE_IDENTITY_ONLY",
        "forward_archive_sha256": review.FORWARD_SHA256, "version": review.FORWARD_VERSION,
        "native_capture_utc": "2026-11-29 19:40:00 UTC", "web_capture_utc": "2026-11-29 19:43:00 UTC",
        "public_routes": public, "held_routes": sorted(review.LOCALES.keys() - public.keys()),
        **review.OTHER_GATES,
    }
    documents["hosted_cutover"] = {
        **observed("AUTHENTICATED_HOST_AND_WORDPRESS_CUTOVER", 39, "a"),
        **shared, "schema": review.CUTOVER_SCHEMA, "installed_version": review.FORWARD_VERSION,
        "installed_archive_sha256": review.FORWARD_SHA256, "cache_opcache_verified": True,
        "receipt_lock_verified": True, "rollback": {
            "version": review.RECOVERY_VERSION, "archive_sha256": review.RECOVERY_SHA256, "public_routes": dict(public),
        },
        "delivery": {
            **observed("AUTHENTICATED_CANDIDATE_DELIVERY_READBACK", 42, "b"),
            "mode": "SAFE_CHALLENGE_DIAGNOSTICS", "archive_sha256": review.FORWARD_SHA256,
            "public_routes": dict(public), "destination_before_sha256": "c" * 64, "destination_after_sha256": "c" * 64,
            "private_sheet_verified": True, "marketing_inbox_verified": True, "reconciled": True,
            "additional_submissions": 0, "additional_conversions": 0, "existing_test_reused": False,
        },
    }
    disclosure = {
        "http_status": 200, "published_disclosure_sha256": "d" * 64, "approved_disclosure_sha256": "d" * 64,
        "google_data_use_url": review.GOOGLE_DATA_USE_URL, "first_layer_google_link_verified": True,
        "separate_optional_choices_disclosed": True, "personalization_denial_disclosed": True,
        "preference_validity_days": 180, "choice_retention_disclosed": True, "closed_enquiry_retention_disclosed": True,
    }
    documents["published_privacy"] = {
        **observed("AUTHENTICATED_WORDPRESS_AND_PUBLIC_DISCLOSURE_READBACK", 44, "e"),
        **shared, "schema": review.PRIVACY_SCHEMA, "forward_archive_sha256": review.FORWARD_SHA256,
        "routes": {path: {"page_id": page_id, "locale": review.LOCALES[path], "privacy_url": (
            review.CANONICAL_PRIVACY_URL if path == UAE else review.SITE + "/india-privacy/"), **disclosure}
            for path, page_id in public.items()},
    }
    documents["hosted_measurement_checks"] = {
        **observed("INDEPENDENT_HOSTED_BROWSER_MEASUREMENT_READBACK", 45, "f"),
        **shared, "schema": review.MEASUREMENT_SCHEMA, "account_id": ads["account_id"],
        "forward_archive_sha256": review.FORWARD_SHA256, "published_privacy_sha256": pins["published_privacy"],
        "provider_configuration_sha256": pins["provider_configuration"] if UAE in selected else None,
        "ads_paused": True, "routes": {path: {"page_id": public[path], **dict.fromkeys(review.NO_EVENT_COUNTERS, 0),
                                            **dict.fromkeys(review.BROWSER_CHECKS, True)} for path in selected},
    }
    if UAE in selected:
        documents["provider_configuration"] = {
            "schema": review.CONFIG_SCHEMA,
            "wordpress": {
                **observed("AUTHENTICATED_HOST_AND_WORDPRESS_READBACK", 42, "7"),
                "url": review.SITE + UAE, "page_id": 26751, "archive_sha256": review.FORWARD_SHA256,
                "advertising_enabled": True,
            },
            "ads": {
                **observed("AUTHENTICATED_GOOGLE_ADS_CONFIGURATION", 43, "8"),
                "account": ads["account_id"], "action_id": policy["action_id"], "optimization": policy["optimization"],
                "count": policy["count"], "fallback_aed": policy["fallback_value_aed"],
                "duplicate_ga4_import": False, "destination_sha256": review.DESTINATION_SHA256,
                "auto_tagging": True, "website_source": True, "account_level_goal": False,
            },
            "gtm": observed("AUTHENTICATED_GTM_VERSIONS_READBACK", 43, "9"),
        }
        documents["provider_configuration_receipt"] = {
            "status": "HOLD", "configuration_evidence_matched": True, "paid_attribution_evidence_matched": False,
            "provider_independently_checked": False, "launch_ready": False, "activation_authorized": False,
            "configuration_sha256": pins["provider_configuration"], "reason": "Genuine paid receipt evidence is unavailable",
        }
    return documents, pins, ads


def hosted(documents, pins, ads):
    return review.verify_hosted_evidence(documents, pins, ads, not_before=EARLIEST, now=NOW)


def measurement(documents, pins, ads):
    return review.verify_measurement_evidence(documents, pins, ads, hosted(documents, pins, ads),
                                              not_before=EARLIEST, now=NOW)


class HostedReviewTests(unittest.TestCase):
    def test_exact_canonical_prelaunch_configuration_does_not_need_genuine_paid_evidence(self):
        documents, pins, ads = fixture(UAE)
        public = hosted(documents, pins, ads)
        self.assertEqual(public["public_routes"], {UAE: 26751})
        self.assertEqual(public["forward_archive_sha256"], review.FORWARD_SHA256)
        self.assertEqual(public["recovery_archive_sha256"], review.RECOVERY_SHA256)
        self.assertEqual(public["delivery_mode"], "SAFE_CHALLENGE_DIAGNOSTICS")
        result = measurement(documents, pins, ads)
        self.assertEqual(result["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        self.assertEqual(result["configured_routes"][UAE]["configuration_sha256"], pins["provider_configuration"])
        self.assertEqual(result["provider_binding_holds"], [])
        self.assertEqual(result["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")

    def test_canonical_prelaunch_match_does_not_promote_other_public_routes(self):
        documents, pins, ads = fixture(UAE, IN)
        result = measurement(documents, pins, ads)
        self.assertEqual(result["status"], "HOSTED_MEASUREMENT_CONFIG_HOLD")
        self.assertEqual(set(result["configured_routes"]), {UAE})
        self.assertEqual(result["provider_binding_holds"], [IN])
        documents, pins, ads = fixture(IN)
        result = measurement(documents, pins, ads)
        self.assertEqual(result["configured_routes"], {})
        self.assertEqual(result["provider_binding_holds"], [IN])

    def test_pinned_receipt_is_route_identity_only_and_archives_and_route_sets_are_exact(self):
        for change in [{"scope": "READY_TO_INSTALL"}, {"provider_acceptance_verified": True},
                       {"forward_archive_sha256": review.RECOVERY_SHA256}, {"public_routes": {UAE: 26750}},
                       {"held_routes": []}]:
            with self.subTest(change=change):
                documents, pins, ads = fixture(UAE)
                documents["hosted_route_receipt"].update(change)
                with self.assertRaises(ValueError):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        del pins["hosted_route_receipt"]
        with self.assertRaisesRegex(ValueError, "Pinned hosted_route_receipt"):
            hosted(documents, pins, ads)

    def test_ads_canonical_locale_is_en_ae_and_native_privacy_locale_is_en(self):
        documents, pins, ads = fixture(UAE)
        self.assertEqual(hosted(documents, pins, ads)["status"], "HOSTED_EVIDENCE_MATCHED")
        ads["routes"][UAE]["locale"] = "en"
        with self.assertRaisesRegex(ValueError, "Ads route country or locale differs"):
            hosted(documents, pins, ads)
        ads["routes"][UAE]["locale"] = "en-AE"
        documents["published_privacy"]["routes"][UAE]["locale"] = "en-AE"
        with self.assertRaisesRegex(ValueError, "Actual published, approved privacy"):
            hosted(documents, pins, ads)

    def test_install_and_direct_recovery_must_match_exact_archives_and_scope(self):
        for field, value in [("installed_version", "0.2.12"), ("installed_archive_sha256", review.RECOVERY_SHA256),
                             ("cache_opcache_verified", False), ("receipt_lock_verified", False),
                             ("hosted_route_receipt_sha256", "0" * 64)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["hosted_cutover"][field] = value
                with self.assertRaisesRegex(ValueError, "Authenticated cutover"):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        documents["hosted_cutover"]["rollback"]["public_routes"] = {UAE: 26750}
        with self.assertRaisesRegex(ValueError, "recovery archive or native rollback scope"):
            hosted(documents, pins, ads)

    def test_candidate_delivery_requires_current_unchanged_destinations_and_excludes_original_test(self):
        for field, value in [("source_evidence_sha256", review.EXCLUDED_TEST_SHA256), ("existing_test_reused", True),
                             ("additional_submissions", 1), ("additional_conversions", False),
                             ("destination_after_sha256", "4" * 64), ("mode", "APPROVED_TEST_RECEIPT"),
                             ("archive_sha256", review.RECOVERY_SHA256), ("marketing_inbox_verified", False)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["hosted_cutover"]["delivery"][field] = value
                with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        documents["hosted_cutover"]["delivery"]["mode"] = "EXISTING_GENUINE_RECEIPT"
        self.assertEqual(hosted(documents, pins, ads)["delivery_mode"], "EXISTING_GENUINE_RECEIPT")

    def test_exact_published_notice_checks_real_link_wording_and_optional_choices(self):
        for field, value in [("published_disclosure_sha256", "0" * 64), ("http_status", 404),
                             ("choice_retention_disclosed", False), ("first_layer_google_link_verified", False),
                             ("privacy_url", review.CANONICAL_PRIVACY_URL + "?ignored=1"),
                             ("google_data_use_url", "https://example.test/"), ("preference_validity_days", 120)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["published_privacy"]["routes"][UAE][field] = value
                with self.assertRaisesRegex(ValueError, "Actual published, approved privacy"):
                    hosted(documents, pins, ads)

    def test_observation_time_links_native_cutover_privacy_delivery_and_provider(self):
        for name, inner, bad_time in [
            ("hosted_cutover", None, "2026-11-29T19:41:00Z"),
            ("published_privacy", None, "2026-11-29T19:42:00Z"),
            ("hosted_cutover", "delivery", "2026-11-29T19:38:00Z"),
            ("provider_configuration", "ads", "2026-11-29T19:38:00Z"),
            ("hosted_measurement_checks", None, "2026-11-29T20:01:00Z"),
        ]:
            with self.subTest(name=name, inner=inner):
                documents, pins, ads = fixture(UAE)
                target = documents[name] if inner is None else documents[name][inner]
                target["observed_at_utc"] = bad_time
                with self.assertRaisesRegex(ValueError, "outside the current review window"):
                    measurement(documents, pins, ads)

    def test_hosted_probe_rejects_conversion_submission_and_unverified_privacy(self):
        for field, value in [("forms_submitted", 1), ("default_optional_requests", 1),
                             ("withdrawn_conversion_commands", False), ("synthetic_conversions_sent", 1),
                             ("private_payload_excluded", False), ("withdrawal_retired_runtime", False),
                             ("checked_without_click_id", False)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["hosted_measurement_checks"]["routes"][UAE][field] = value
                with self.assertRaisesRegex(ValueError, "no-conversion evidence"):
                    measurement(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        documents["hosted_measurement_checks"]["ads_paused"] = False
        with self.assertRaisesRegex(ValueError, "selected paused scope"):
            measurement(documents, pins, ads)

    def test_provider_configuration_must_match_native_action_forward_and_existing_receipt(self):
        for part, field, value in [
            ("wordpress", "archive_sha256", review.RECOVERY_SHA256), ("wordpress", "advertising_enabled", False),
            ("ads", "account", "123-000-0000"), ("ads", "count", "MANY"), ("ads", "fallback_aed", False),
            ("ads", "destination_sha256", "0" * 64), ("ads", "duplicate_ga4_import", True),
        ]:
            with self.subTest(part=part, field=field):
                documents, pins, ads = fixture(UAE)
                documents["provider_configuration"][part][field] = value
                with self.assertRaisesRegex(ValueError, "Canonical"):
                    measurement(documents, pins, ads)
        for field, value in [("configuration_sha256", "0" * 64),
                             ("configuration_evidence_matched", False), ("paid_attribution_evidence_matched", True)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["provider_configuration_receipt"][field] = value
                with self.assertRaisesRegex(ValueError, "matched configuration receipt without postlaunch"):
                    measurement(documents, pins, ads)


if __name__ == "__main__":
    unittest.main()
