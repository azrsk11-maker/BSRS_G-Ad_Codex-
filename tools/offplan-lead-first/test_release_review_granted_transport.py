"""Exercise the release binding with synthetic Chrome HARs and review descriptors."""

from datetime import timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

import inspect_granted_ads_har as inspector
from check_current_offplan_release import instant
from release_review_common import GERMAN_ADVERTISING_ROUTE, R7_RELEASE
from release_review_granted_transport import grant_documents, verify_original_grant
from release_review_hosted import regional_measurement_documents
from test_inspect_granted_ads_har import DE, POLICY, SYNTHETIC_ADS_TAG_ID, document_bytes, fixture, regional_fixture
from test_release_review_hosted import EARLIEST, granted_ads_transport


SYNTHETIC_ADS_TAG_SHA256 = sha256(SYNTHETIC_ADS_TAG_ID.encode("ascii")).hexdigest()


def make_grant_fixture(path, projection, *, profile=None, configuration_receipt_sha256=None):
    """Provide synthetic evidence and set the projection's matching CSP digest."""
    runtime_path = f"/wp-json/bsre/v1/offplan-country/{path.strip('/')}/ad-runtime"
    har, review, entries = fixture(path, page_id=projection["page_id"], runtime_path=runtime_path)
    observed = instant(projection["observed_at_utc"])
    grant = (observed - timedelta(seconds=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for entry, offset in zip(entries, (4, 3, 2, 1, 3), strict=True):
        entry["startedDateTime"] = (observed - timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")
    review.update(
        scope="business", gtm_public_id=inspector.GTM_PUBLIC_ID, grant_observed_at_utc=grant,
        observed_at_utc=projection["observed_at_utc"], configuration_sha256=projection["configuration_sha256"],
    )
    if path not in inspector.ENDPOINTS:
        review.update(schema=inspector.REGIONAL_SCHEMA, profile=profile,
                      configuration_receipt_sha256=configuration_receipt_sha256)
    entries[2]["request"]["url"] = f"{inspector.ADS_SCRIPT_ORIGIN}/gtm.js?id={inspector.GTM_PUBLIC_ID}"
    projection["runtime_csp_sha256"] = sha256(POLICY.encode("utf-8")).hexdigest()
    return har, review


@patch.object(inspector, "ADS_TAG_ID_SHA256", SYNTHETIC_ADS_TAG_SHA256)
class ReleaseGrantedTransportTests(TestCase):
    def evidence(self, path, *, profile=None):
        provider_names = None
        documents = {}
        if profile is not None:
            _, descriptor, _, provider = regional_fixture(path, profile=profile)
            configuration_pin = descriptor["configuration_sha256"]
            receipt_pin = descriptor["configuration_receipt_sha256"]
            page_id = descriptor["page_id"]
            provider_names = regional_measurement_documents(inspector.REGIONAL_PROFILES[profile])[path]
            configuration_name, receipt_name = provider_names
            documents[configuration_name] = provider["configuration"]
            documents[receipt_name] = provider["configuration_receipt"]
        else:
            page_id = inspector.ENDPOINTS[path][0]
            configuration_pin = "a" * 64
            receipt_pin = None
        projection = granted_ads_transport(path, page_id, configuration_pin)
        har_name, review_name = grant_documents(path)
        documents[har_name], documents[review_name] = make_grant_fixture(
            path, projection, profile=profile, configuration_receipt_sha256=receipt_pin,
        )
        pins = {name: sha256(document_bytes(document)).hexdigest() for name, document in documents.items()}
        projection["source_evidence_sha256"] = pins[har_name]
        return documents, pins, projection, provider_names

    def test_route_document_names_are_distinct(self):
        for path, prefix in ((inspector.UAE, "uae"), (inspector.INDIA, "en_in"),
                             (DE, "en_de"), (GERMAN_ADVERTISING_ROUTE, "de_de")):
            with self.subTest(path=path):
                self.assertEqual(grant_documents(path),
                                 (f"{prefix}_granted_ads_har", f"{prefix}_granted_ads_har_review"))

    def test_verified_canonical_and_india_grant_returns_original_har_pin(self):
        for path in (inspector.UAE, inspector.INDIA):
            with self.subTest(path=path):
                documents, pins, projection, _ = self.evidence(path)
                actual = verify_original_grant(documents, pins, path, projection, earliest=EARLIEST, release=R7_RELEASE)
                self.assertEqual(actual, pins[grant_documents(path)[0]])

    def test_regional_grant_uses_the_exact_profile_and_provider_receipt(self):
        for profile in inspector.REGIONAL_PROFILES:
            with self.subTest(profile=profile):
                documents, pins, projection, provider_names = self.evidence(DE, profile=profile)
                release = inspector.REGIONAL_PROFILES[profile]
                actual = verify_original_grant(documents, pins, DE, projection, earliest=EARLIEST,
                                               release=release, regional_documents=provider_names)
                self.assertEqual(actual, pins[grant_documents(DE)[0]])
                with self.assertRaises(ValueError):
                    verify_original_grant(documents, pins, DE, projection, earliest=EARLIEST, release=R7_RELEASE,
                                          regional_documents=provider_names)
                mismatched_pins = pins | {provider_names[1]: "0" * 64}
                with self.assertRaises(ValueError):
                    verify_original_grant(documents, mismatched_pins, DE, projection, earliest=EARLIEST,
                                          release=release, regional_documents=provider_names)

    def test_joined_german_grant_requires_original_business_capture_and_exact_profile(self):
        profile = inspector.JOINED_RETRY_PROFILE
        path = GERMAN_ADVERTISING_ROUTE
        release = inspector.REGIONAL_PROFILES[profile]
        documents, pins, projection, provider_names = self.evidence(path, profile=profile)
        har, review = grant_documents(path)

        def verify(updated_pins=pins):
            return verify_original_grant(documents, updated_pins, path, projection, earliest=EARLIEST,
                                         release=release, regional_documents=provider_names)

        self.assertEqual(verify(), pins[har])
        for changes, message in (({"scope": "fixture"}, "original pinned business HAR"),
                                 ({"profile": inspector.WITHDRAWAL_PROFILE}, "exact release profile")):
            with self.subTest(changes=changes), patch.dict(documents[review], changes):
                updated_pins = pins | {review: sha256(document_bytes(documents[review])).hexdigest()}
                with self.assertRaisesRegex(ValueError, message):
                    verify(updated_pins)

    def test_projection_must_match_original_har_pin_and_network_fields(self):
        path = inspector.UAE
        documents, pins, projection, _ = self.evidence(path)
        for field, other in (("source_evidence_sha256", "0" * 64), ("runtime_csp_sha256", "0" * 64),
                             ("observed_at_utc", "2026-11-29T19:45:01Z")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_original_grant(documents, pins, path, projection | {field: other},
                                      earliest=EARLIEST, release=R7_RELEASE)

    def test_a_fixture_descriptor_or_grant_before_the_required_window_is_held(self):
        path = inspector.UAE
        documents, pins, projection, _ = self.evidence(path)
        with self.assertRaises(ValueError):
            verify_original_grant(documents, pins, path, projection,
                                  earliest=instant(projection["observed_at_utc"]) - timedelta(seconds=2),
                                  release=R7_RELEASE)
        review_name = grant_documents(path)[1]
        documents[review_name]["scope"] = "fixture"
        pins[review_name] = sha256(document_bytes(documents[review_name])).hexdigest()
        with self.assertRaises(ValueError):
            verify_original_grant(documents, pins, path, projection, earliest=EARLIEST, release=R7_RELEASE)

    def test_an_unsanitized_repinned_capture_is_held_without_the_cookie_value(self):
        path = inspector.UAE
        documents, pins, projection, _ = self.evidence(path)
        har_name = grant_documents(path)[0]
        har = documents[har_name]
        har["log"]["entries"][0]["request"]["headers"] = [{"name": "Cookie", "value": "synthetic-private-value"}]
        pins[har_name] = sha256(document_bytes(har)).hexdigest()
        projection["source_evidence_sha256"] = pins[har_name]
        with self.assertRaises(ValueError) as failure:
            verify_original_grant(documents, pins, path, projection, earliest=EARLIEST, release=R7_RELEASE)
        self.assertNotIn("synthetic-private-value", str(failure.exception))
