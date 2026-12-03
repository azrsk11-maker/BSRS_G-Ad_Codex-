"""Synthetic-only checks for the offline Ads validation request builder."""

from unittest import TestCase, main

from online_ads_source_review import build_validation_fixture


ROUTES = ("/off-plan-dubai-en-de/", "/off-plan-dubai-de-de/", "/off-plan-dubai-en-fr/")
INPUT = {
    "route": ROUTES[0],
    "transaction_id": "fixture-txn-MixEd_01-A",
    "gclid": "fixture-gclid-MixEd_02-B",
    "accepted_at_utc": "2026-12-03T12:04:05Z",
    "backend_ads_consent_at_acceptance": True,
    "backend_ads_consent_current": True,
    "personalization_allowed": False,
    "browser_conversion_status": "ABSENT",
}
OPERATING_ACCOUNT = {"accountType": "GOOGLE_ADS", "accountId": "5730384686"}


class OnlineAdsSourceReviewTests(TestCase):
    def test_exact_validation_only_payload_for_each_supported_route(self):
        expected = {
            "destinations": [{"operatingAccount": OPERATING_ACCOUNT, "loginAccount": OPERATING_ACCOUNT,
                              "productDestinationId": "7873290954"}],
            "events": [{"eventTimestamp": INPUT["accepted_at_utc"], "transactionId": INPUT["transaction_id"],
                        "eventSource": "WEB", "adIdentifiers": {"gclid": INPUT["gclid"]},
                        "consent": {"adUserData": "CONSENT_GRANTED", "adPersonalization": "CONSENT_DENIED"}}],
            "validateOnly": True,
        }
        for route in ROUTES:
            row = INPUT | {"route": route}
            with self.subTest(route=route):
                result = build_validation_fixture(row)
                self.assertEqual(result, expected)
                self.assertIs(result["validateOnly"], True)
                self.assertEqual(row, INPUT | {"route": route})

    def test_only_exact_supported_paths_are_admitted(self):
        original = ROUTES[0]
        for value in ("/enquire/off-plan/", "/off-plan-dubai-en-in/", "/off-plan-dubai-fr-fr/", original.upper(),
                      original.rstrip("/"), original + "/", original + "?synthetic=1", original + "#synthetic",
                      "https://example.invalid" + original, " " + original, original + "\n", None):
            with self.subTest(path=value), self.assertRaises(ValueError):
                build_validation_fixture(INPUT | {"route": value})

    def test_consent_requires_boolean_grants_and_boolean_personalization_denial(self):
        for field in ("backend_ads_consent_at_acceptance", "backend_ads_consent_current"):
            for value in (False, 1, "true", None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    build_validation_fixture(INPUT | {field: value})
        for value in (True, 0, "false", None):
            with self.subTest(personalization=value), self.assertRaises(ValueError):
                build_validation_fixture(INPUT | {"personalization_allowed": value})

    def test_unresolved_or_confirmed_browser_conversion_refuses_validation(self):
        for value in ("ACKED", "PENDING", "UNKNOWN", "absent", "ABSENT ", "ABSENT\n", "", False, None):
            with self.subTest(browser_status=value), self.assertRaises(ValueError):
                build_validation_fixture(INPUT | {"browser_conversion_status": value})

    def test_only_fixture_namespace_and_ascii_identifier_suffixes_are_accepted(self):
        for field, prefix in (("transaction_id", "fixture-txn-"), ("gclid", "fixture-gclid-")):
            for suffix in ("A", "Aa_1-" + "X" * 59):
                row = INPUT | {field: prefix + suffix}
                with self.subTest(field=field, suffix_length=len(suffix)):
                    event = build_validation_fixture(row)["events"][0]
                    exact = event["transactionId"] if field == "transaction_id" else event["adIdentifiers"]["gclid"]
                    self.assertEqual(exact, row[field])
            for value in ("ordinary-id", prefix.upper() + "A", prefix, prefix + "X" * 65, prefix + "é",
                          prefix + "a.b", prefix + "a b", prefix + "a\n", prefix + "a\x00", prefix + "a/A",
                          " " + prefix + "a", 123, None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    build_validation_fixture(INPUT | {field: value})

    def test_timestamp_is_a_valid_utc_instant_in_the_exact_wire_format(self):
        for value in ("2026-12-03T12:04:05+00:00", "2026-12-03T12:04:05.000Z", "2026-12-03 12:04:05Z",
                      "2026-12-03T12:04:05z", "2026-12-3T12:04:05Z", "2026-12-03T12:04:05Z\n",
                      "2026-02-29T12:04:05Z", "2026-02-30T00:00:00Z", "2026-12-03T24:00:00Z",
                      "2026-12-03T12:04:60Z", "0000-01-01T00:00:00Z", 1796299445, None):
            with self.subTest(timestamp=value), self.assertRaises(ValueError):
                build_validation_fixture(INPUT | {"accepted_at_utc": value})

    def test_exact_input_roster_rejects_extra_pii_and_missing_fields(self):
        for field, value in (("email", "synthetic@example.invalid"), ("phone", "+10000000000"),
                             ("name", "Synthetic Fixture"), ("address", "Synthetic address"),
                             ("userIdentifiers", [{"hashedEmail": "a" * 64}]), ("validateOnly", True),
                             ("purchaseAmount", 0)):
            with self.subTest(extra_field=field), self.assertRaises(ValueError):
                build_validation_fixture(INPUT | {field: value})
        for field in INPUT:
            missing = INPUT.copy()
            del missing[field]
            with self.subTest(missing_field=field), self.assertRaises(ValueError):
                build_validation_fixture(missing)
        for value in (None, list(INPUT.items()), "synthetic fixture"):
            with self.subTest(container=type(value).__name__), self.assertRaises(ValueError):
                build_validation_fixture(value)


if __name__ == "__main__":
    main()
