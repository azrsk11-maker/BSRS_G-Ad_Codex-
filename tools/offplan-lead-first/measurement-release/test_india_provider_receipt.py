"""India English provider joins over synthetic, local-only evidence."""

from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
import sys
import unittest
from unittest.mock import patch

import check_provider_receipt as checker
import test_check_provider_receipt as provider_fixture


PHONE_SCOPE = ("bsre.offplan.current-release-review.v2", "phone-pattern")
WITHDRAWAL_SCOPE = ("bsre.offplan.current-release-review.v3", "german-withdrawal")
JOINED_SCOPE = ("bsre.offplan.current-release-review.v4", checker.JOINED_RETRY_PROFILE)


@contextmanager
def fixed_now(day=27):
    class FixtureClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, day, 19, 55, tzinfo=timezone.utc)

    with patch.object(checker, "datetime", FixtureClock):
        yield


class IndiaProviderTests(unittest.TestCase):
    def setUp(self):
        self.providers = provider_fixture.ProviderReceiptTests()
        self.addCleanup(self.providers.doCleanups)
        self.providers.setUp()
        self.folder = self.providers.config_path.parent
        self.manifest = self.folder / "india-ads-review.json"
        with patch.object(sys, "path", [str(checker.LAUNCH.parent), *sys.path]):
            from test_release_review_ads import evidence
        self.synthetic_ads_evidence = evidence
        self.documents = evidence("IN")

    def packet(self, documents=None, *, scope="business", profile=None):
        # A synthetic fixture emulates the layout of a separately approved packet.
        # The checker never treats a fixture-scope production input as approval.
        documents = self.documents if documents is None else documents
        pins = {}
        for name, doc in documents.items():
            raw = json.dumps(doc, sort_keys=True).encode("utf-8")
            (self.folder / (name + ".json")).write_bytes(raw)
            pins[name] = sha256(raw).hexdigest()
        manifest = {
            "schema": "bsre.offplan.current-release-review.v1", "scope": scope,
            "not_before_utc": "2026-11-27T19:00:00Z", "documents": pins,
        }
        if profile:
            manifest.update(schema=profile[0], profile=profile[1])
        manifest_pin = provider_fixture.put_json(self.manifest, manifest)
        binding = {}
        if all(key in pins for key in ("ads_scope", "ads_staged", "ads_destination_review", "ads_destinations")):
            binding = {
                "route_path": checker.INDIA_PATH, "scope_sha256": pins["ads_scope"],
                "ads_staged_sha256": pins["ads_staged"], "ads_destination_review_sha256": pins["ads_destination_review"],
                "ads_destinations_sha256": pins["ads_destinations"],
            }
        return manifest_pin, binding

    def configuration(self):
        config = deepcopy(self.providers.config)
        config["wordpress"].update(
            url=checker.reviewed_scope()["url"].removesuffix("/enquire/off-plan/") + checker.INDIA_PATH,
            page_id=checker.INDIA_PAGE_ID, archive_sha256=checker.LOCALIZED_FORWARD_SHA256,
            observed_at_utc="2026-11-27T19:05:00Z",
        )
        config["ads"]["observed_at_utc"] = "2026-11-27T19:05:01Z"
        config["gtm"]["observed_at_utc"] = "2026-11-27T19:05:02Z"
        return config

    def paid(self, binding, documents=None, *, day=27):
        documents = self.documents if documents is None else documents
        ad = next(row for row in documents["ads_destination_review"]["ads"] if row["locale"] == "en-IN")
        data = deepcopy(self.providers.paid)
        data.update(binding)
        timestamp = f"2026-11-{day:02d}T19:"
        data["paid_click"].update({key: ad[key] for key in ("campaign_id", "ad_group_id", "ad_id")})
        data["paid_click"].update(url=ad["final_url"], clicked_at_utc=timestamp + "06:00Z",
                                  observed_at_utc=timestamp + "06:00Z")
        data["receipt"].update(url=ad["final_url"], page_id=checker.INDIA_PAGE_ID,
                               archive_sha256=checker.LOCALIZED_FORWARD_SHA256, accepted_at_utc=timestamp + "07:00Z",
                               observed_at_utc=timestamp + "07:00Z")
        data["provider"].update(conversion_at_utc=timestamp + "07:01Z", observed_at_utc=timestamp + "08:00Z")
        return data

    def inputs(self, manifest_pin, *, config=None, paid=None):
        config = self.configuration() if config is None else deepcopy(config)
        provider = self.providers
        provider.observation.update(
            observed_at_utc=config["gtm"]["observed_at_utc"],
            live_export_sha256=provider_fixture.put_json(provider.export_path, provider.export),
        )
        config["gtm"]["source_evidence_sha256"] = provider_fixture.put_json(provider.observation_path, provider.observation)
        config_pin = provider_fixture.put_json(provider.config_path, config)
        args = {
            "configuration": provider.config_path, "configuration_sha256": config_pin, "gtm_export": provider.export_path,
            "gtm_observation": provider.observation_path, "gtm_capture": provider.original_path,
            "excluded_test_capture": provider.excluded_path, "forward_version": "0.2.29", "route": "india-en",
            "release_review": self.manifest, "release_review_sha256": manifest_pin,
        }
        if paid is not None:
            evidence = {"configuration_sha256": config_pin, **paid}
            args |= {"paid_receipt": provider.paid_path, "paid_sha256": provider_fixture.put_json(provider.paid_path, evidence)}
        return args

    def test_configuration_only_keeps_same_schema_and_reason_with_five_exact_bindings(self):
        manifest_pin, binding = self.packet()
        args = self.inputs(manifest_pin)
        with fixed_now():
            result = checker.review(**args)
        self.assertEqual(result, {
            "status": "HOLD", "configuration_evidence_matched": True, "paid_attribution_evidence_matched": False,
            "provider_independently_checked": False, "launch_ready": False, "activation_authorized": False,
            "configuration_sha256": args["configuration_sha256"], "reason": "Genuine paid receipt evidence is unavailable",
            **binding,
        })

    def test_india_phone_forward_binds_configuration_and_genuine_receipt(self):
        manifest_pin, binding = self.packet()
        config = self.configuration()
        config["wordpress"]["archive_sha256"] = provider_fixture.PHONE_FORWARD_ARCHIVE_SHA256
        args = self.inputs(manifest_pin, config=config) | {"forward_version": "0.2.31"}
        with fixed_now():
            result = checker.review(**args)
        self.providers.assert_held(result, configured=True)
        self.assertFalse(result["provider_independently_checked"])
        self.assertEqual(result["reason"], "Genuine paid receipt evidence is unavailable")
        self.assertEqual({key: result[key] for key in binding}, binding)

        paid = self.paid(binding)
        paid["receipt"]["archive_sha256"] = provider_fixture.PHONE_FORWARD_ARCHIVE_SHA256
        args = self.inputs(manifest_pin, config=config, paid=paid) | {"forward_version": "0.2.31"}
        with fixed_now():
            result = checker.review(**args)
        self.assertEqual(result["status"], "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE")
        self.assertTrue(result["configuration_evidence_matched"])
        self.assertTrue(result["paid_attribution_evidence_matched"])
        self.assertFalse(result["provider_independently_checked"])
        self.assertFalse(result["activation_authorized"])
        paid["receipt"]["archive_sha256"] = checker.LOCALIZED_FORWARD_SHA256
        with fixed_now():
            old = checker.review(**(self.inputs(manifest_pin, config=config, paid=paid) | {"forward_version": "0.2.31"}))
        self.providers.assert_held(old, configured=True)

    def test_india_phone_forward_rejects_localized_and_recovery_archives(self):
        manifest_pin, _ = self.packet()
        config = self.configuration()
        with fixed_now():
            for archive_sha256 in (checker.LOCALIZED_FORWARD_SHA256, provider_fixture.PHONE_RECOVERY_ARCHIVE_SHA256):
                with self.subTest(archive_sha256=archive_sha256):
                    config["wordpress"]["archive_sha256"] = archive_sha256
                    args = self.inputs(manifest_pin, config=config)
                    result = checker.review(**(args | {"forward_version": "0.2.31"}))
                    self.providers.assert_held(result)
                    self.assertEqual(result["reason"],
                                     "Exact deployed canonical page, forward package or advertising setting was not established")

            result = checker.review(**(self.inputs(manifest_pin) | {"forward_version": "0.2.32"}))
        self.providers.assert_held(result)
        self.assertEqual(result["reason"], "Select an exact reviewed forward package version")

    def test_india_withdrawal_forward_requires_approved_v3_and_pins_paid_receipt(self):
        release = checker.WITHDRAWAL_REVIEW_RELEASE
        config = self.configuration()
        config["wordpress"]["archive_sha256"] = release.forward_sha256
        with fixed_now():
            manifest_pin, binding = self.packet(profile=WITHDRAWAL_SCOPE)
            args = self.inputs(manifest_pin, config=config) | {"forward_version": release.forward_version}
            result = checker.review(**args)
            self.providers.assert_held(result, configured=True)
            self.assertEqual({key: result[key] for key in binding}, binding)
            self.providers.assert_held(checker.review(**(args | {"release_review_sha256": "0" * 64})))

            paid = self.paid(binding)
            paid["receipt"]["archive_sha256"] = release.forward_sha256
            paid_args = self.inputs(manifest_pin, config=config, paid=paid) | {"forward_version": release.forward_version}
            matched = checker.review(**paid_args)
            self.assertEqual(matched["status"], "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE")
            self.assertFalse(matched["activation_authorized"])
            paid["receipt"]["archive_sha256"] = release.recovery_sha256
            changed = self.inputs(manifest_pin, config=config, paid=paid) | {"forward_version": release.forward_version}
            self.providers.assert_held(checker.review(**changed), configured=True)

            for profile, scope in ((None, "business"), (PHONE_SCOPE, "business"), (WITHDRAWAL_SCOPE, "fixture")):
                with self.subTest(profile=profile, scope=scope):
                    manifest_pin, _ = self.packet(scope=scope, profile=profile)
                    args = self.inputs(manifest_pin, config=config) | {"forward_version": release.forward_version}
                    self.providers.assert_held(checker.review(**args))

    def test_regional_phone_configuration_uses_the_exact_reviewed_ads_and_hosted_route(self):
        with patch.object(sys, "path", [str(checker.LAUNCH.parent), *sys.path]):
            from test_release_review_hosted import PHONE_RELEASE, fixture

        for path, (country, policy_version) in checker.REGIONAL_ADVERTISING_POLICIES.items():
            with self.subTest(path=path), fixed_now():
                ads = self.synthetic_ads_evidence(country)
                site = checker.reviewed_scope()["url"].removesuffix("/enquire/off-plan/")
                paths = tuple(dict.fromkeys(row["final_url"].removeprefix(site)
                                            for row in ads["ads_destination_review"]["ads"]))
                hosted = fixture(*paths, release=PHONE_RELEASE)[0]["hosted_route_receipt"]
                hosted.update(native_capture_utc="2026-11-27 19:04:00 UTC",
                              web_capture_utc="2026-11-27 19:05:00 UTC")
                manifest_pin, binding = self.packet(ads | {"hosted_route_receipt": hosted}, profile=PHONE_SCOPE)

                config = self.configuration()
                config["wordpress"].update(url=site + path,
                                           page_id=hosted["public_routes"][path], archive_sha256=PHONE_RELEASE.forward_sha256,
                                           country_notice_version=policy_version)
                args = self.inputs(manifest_pin, config=config) | {"route": path, "forward_version": "0.2.31"}
                result = checker.review(**args)
                self.assertTrue(result["configuration_evidence_matched"], result)
                self.assertEqual(result["status"], "HOLD")
                self.assertFalse(result["activation_authorized"])
                self.assertFalse(result["launch_ready"])
                self.assertFalse(result["paid_attribution_evidence_matched"])
                self.assertEqual(result["route_path"], path)
                self.assertEqual(result["scope_sha256"], binding["scope_sha256"])
                self.assertEqual(result["hosted_route_receipt_sha256"],
                                 sha256((self.folder / "hosted_route_receipt.json").read_bytes()).hexdigest())

                for key, bad in (("country_notice_version", None),
                                 ("country_notice_version", "bsre-en-in-offplan-ads-review-v1"),
                                 ("page_id", checker.PAGE_ID), ("url", checker.reviewed_scope()["url"])):
                    bad_config = deepcopy(config)
                    if bad is None:
                        bad_config["wordpress"].pop(key)
                    else:
                        bad_config["wordpress"][key] = bad
                    changed = self.inputs(manifest_pin, config=bad_config) | {"route": path, "forward_version": "0.2.31"}
                    self.providers.assert_held(checker.review(**changed))

                args = self.inputs(manifest_pin, config=config) | {"route": path, "forward_version": "0.2.31"}
                self.providers.assert_held(checker.review(**(args | {"paid_receipt": self.providers.paid_path})))
                self.providers.assert_held(checker.review(**(args | {"forward_version": "0.2.29"})))
                self.providers.assert_held(checker.review(**(args | {"route": "/off-plan-dubai-fr-fr/"})))
                (self.folder / "hosted_route_receipt.json").write_bytes(b"{}")
                self.providers.assert_held(checker.review(**args))

    def test_regional_withdrawal_forward_requires_approved_v3_and_exact_hosted_route(self):
        with patch.object(sys, "path", [str(checker.LAUNCH.parent), *sys.path]):
            from test_release_review_hosted import PHONE_RELEASE, fixture

        release = checker.WITHDRAWAL_REVIEW_RELEASE
        site = checker.reviewed_scope()["url"].removesuffix("/enquire/off-plan/")
        policies = checker.REGIONAL_ADVERTISING_POLICIES | {
            checker.GERMAN_ADVERTISING_ROUTE: checker.regional_advertising_policy(
                checker.GERMAN_ADVERTISING_ROUTE, release),
        }
        for path, (country, policy_version) in policies.items():
            with self.subTest(path=path), fixed_now():
                ads = self.synthetic_ads_evidence(country)
                paths = tuple(dict.fromkeys(row["final_url"].removeprefix(site)
                                            for row in ads["ads_destination_review"]["ads"]))
                phone = fixture(*paths, release=PHONE_RELEASE)[0]["hosted_route_receipt"]
                phone.update(native_capture_utc="2026-11-27 19:04:00 UTC",
                             web_capture_utc="2026-11-27 19:05:00 UTC")
                hosted = phone | {"forward_archive_sha256": release.forward_sha256, "version": release.forward_version}
                config = self.configuration()
                config["wordpress"].update(url=site + path, page_id=hosted["public_routes"][path],
                                           archive_sha256=release.forward_sha256, country_notice_version=policy_version)
                manifest_pin, _ = self.packet(ads | {"hosted_route_receipt": hosted}, profile=WITHDRAWAL_SCOPE)
                args = self.inputs(manifest_pin, config=config) | {"route": path, "forward_version": release.forward_version}
                result = checker.review(**args)
                self.providers.assert_held(result, configured=True)
                self.assertEqual(result["route_path"], path)
                self.assertEqual(result["hosted_route_receipt_sha256"],
                                 sha256((self.folder / "hosted_route_receipt.json").read_bytes()).hexdigest())
                self.providers.assert_held(checker.review(**(args | {"paid_sha256": "1" * 64})))
                for local in ("/off-plan-dubai-de-de/", "/off-plan-dubai-fr-fr/", "/off-plan-dubai-zh-hant-tw/"):
                    if local != path:
                        self.providers.assert_held(checker.review(**(args | {"route": local})))
                if path == checker.GERMAN_ADVERTISING_ROUTE:
                    self.providers.assert_held(checker.review(**(args | {"forward_version": "0.2.31"})))
                    config["wordpress"]["country_notice_version"] = policies["/off-plan-dubai-en-de/"][1]
                    changed = self.inputs(manifest_pin, config=config) | {
                        "route": path, "forward_version": release.forward_version,
                    }
                    self.providers.assert_held(checker.review(**changed))
                for profile, receipt in ((PHONE_SCOPE, hosted), (WITHDRAWAL_SCOPE, phone)):
                    wrong_pin, _ = self.packet(ads | {"hosted_route_receipt": receipt}, profile=profile)
                    self.providers.assert_held(checker.review(**(args | {"release_review_sha256": wrong_pin})))

    def test_joined_india_uses_v4_and_matches_only_a_joined_paid_receipt(self):
        release = checker.JOINED_RETRY_RELEASE
        config = self.configuration()
        config["wordpress"]["archive_sha256"] = release.forward_sha256
        manifest_pin, binding = self.packet(profile=JOINED_SCOPE)
        paid = self.paid(binding)
        paid["receipt"]["archive_sha256"] = release.forward_sha256
        args = self.inputs(manifest_pin, config=config, paid=paid) | {
            "forward_version": release.forward_version, "release_profile": checker.JOINED_RETRY_PROFILE,
        }
        with fixed_now():
            matched = checker.review(**args)
            self.assertEqual(matched["status"], "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE")
            self.assertFalse(matched["provider_independently_checked"])
            self.assertFalse(matched["activation_authorized"])
            self.providers.assert_held(checker.review(**(args | {"release_profile": None})))

            paid["receipt"]["archive_sha256"] = checker.WITHDRAWAL_REVIEW_RELEASE.forward_sha256
            crossed = self.inputs(manifest_pin, config=config, paid=paid) | {
                "forward_version": release.forward_version, "release_profile": checker.JOINED_RETRY_PROFILE,
            }
            self.providers.assert_held(checker.review(**crossed), configured=True)
            old_pin, _ = self.packet(profile=WITHDRAWAL_SCOPE)
            self.providers.assert_held(checker.review(**(crossed | {"release_review_sha256": old_pin})))

    def test_joined_german_prelaunch_requires_v4_and_exact_joined_hosted_archive(self):
        with patch.object(sys, "path", [str(checker.LAUNCH.parent), *sys.path]):
            from test_release_review_hosted import PHONE_RELEASE, fixture

        release = checker.JOINED_RETRY_RELEASE
        path = checker.GERMAN_ADVERTISING_ROUTE
        site = checker.reviewed_scope()["url"].removesuffix("/enquire/off-plan/")
        ads = self.synthetic_ads_evidence("DE")
        paths = tuple(dict.fromkeys(row["final_url"].removeprefix(site) for row in ads["ads_destination_review"]["ads"]))
        hosted = fixture(*paths, release=PHONE_RELEASE)[0]["hosted_route_receipt"]
        hosted.update(native_capture_utc="2026-11-27 19:04:00 UTC", web_capture_utc="2026-11-27 19:05:00 UTC",
                      forward_archive_sha256=release.forward_sha256, version=release.forward_version)
        config = self.configuration()
        config["wordpress"].update(url=site + path, page_id=hosted["public_routes"][path],
                                   archive_sha256=release.forward_sha256,
                                   country_notice_version=checker.regional_advertising_policy(path, release)[1])
        manifest_pin, _ = self.packet(ads | {"hosted_route_receipt": hosted}, profile=JOINED_SCOPE)
        args = self.inputs(manifest_pin, config=config) | {
            "route": path, "forward_version": release.forward_version, "release_profile": checker.JOINED_RETRY_PROFILE,
        }
        with fixed_now():
            matched = checker.review(**args)
            self.providers.assert_held(matched, configured=True)
            self.assertEqual(matched["route_path"], path)
            self.providers.assert_held(checker.review(**(args | {"paid_sha256": "1" * 64})))
            hosted["forward_archive_sha256"] = checker.WITHDRAWAL_REVIEW_RELEASE.forward_sha256
            crossed_pin, _ = self.packet(ads | {"hosted_route_receipt": hosted}, profile=JOINED_SCOPE)
            self.providers.assert_held(checker.review(**(args | {"release_review_sha256": crossed_pin})))

    def test_mixed_stage_scope_and_later_day_paid_receipt_remain_bound_to_india_ad(self):
        documents = self.synthetic_ads_evidence("AE", "IN")
        manifest_pin, binding = self.packet(documents)
        paid = self.paid(binding, documents, day=28)
        args = self.inputs(manifest_pin, paid=paid)
        with fixed_now(28):
            result = checker.review(**args)
        self.assertEqual(result["status"], "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE", result)
        self.assertTrue(result["paid_attribution_evidence_matched"])
        self.assertEqual({key: result[key] for key in binding}, binding)
        self.assertFalse(result["activation_authorized"])
        self.assertFalse(result["launch_ready"])
        with fixed_now(28):
            stale = checker.review(**self.inputs(manifest_pin))
        self.assertFalse(stale["configuration_evidence_matched"])

    def test_manifest_must_be_business_scope_hash_pinned_and_include_all_ads_inputs(self):
        manifest_pin, _ = self.packet(scope="fixture")
        args = self.inputs(manifest_pin)
        with fixed_now():
            self.assertIn("business-scope Ads-only", checker.review(**args)["reason"])
        manifest_pin, _ = self.packet()
        args = self.inputs(manifest_pin)
        (self.folder / "ads_destinations.json").write_bytes(b"{}")
        with fixed_now():
            self.assertIn("missing or have changed", checker.review(**args)["reason"])
            self.assertFalse(checker.review(**(args | {"release_review_sha256": "0" * 64}))["configuration_evidence_matched"])
        manifest_pin, _ = self.packet({key: value for key, value in self.documents.items() if key != "ads_schedule"})
        with fixed_now():
            self.assertIn("business-scope Ads-only", checker.review(**self.inputs(manifest_pin))["reason"])

    def test_missing_india_and_wrong_forward_or_cms_identity_remain_held(self):
        manifest_pin, _ = self.packet(self.synthetic_ads_evidence("AE"))
        with fixed_now():
            result = checker.review(**self.inputs(manifest_pin))
        self.assertIn("must select India", result["reason"])
        manifest_pin, _ = self.packet()
        args = self.inputs(manifest_pin)
        with fixed_now():
            self.assertIn("exact forward version 0.2.29", checker.review(**(args | {"forward_version": "0.2.26"}))["reason"])
            self.assertFalse(checker.review(**(args | {"release_review": None}))["configuration_evidence_matched"])
        for changed in [
            {"page_id": checker.PAGE_ID}, {"page_id": float(checker.INDIA_PAGE_ID)},
            {"archive_sha256": checker.FORWARD_SHA256}, {"url": checker.reviewed_scope()["url"]},
            {"observed_at_utc": "2026-11-27T18:59:59Z"},
        ]:
            with self.subTest(changed=changed), fixed_now():
                config = self.configuration()
                config["wordpress"].update(changed)
                self.assertFalse(checker.review(**self.inputs(manifest_pin, config=config))["configuration_evidence_matched"])

    def test_paid_india_checks_exact_review_binding_and_reviewed_click_identity(self):
        documents = self.synthetic_ads_evidence("AE", "IN")
        manifest_pin, binding = self.packet(documents)
        for key in binding:
            with self.subTest(binding=key), fixed_now():
                paid = self.paid(binding, documents)
                paid[key] = "crossed-binding"
                result = checker.review(**self.inputs(manifest_pin, paid=paid))
                self.assertIn("differs from the reviewed Ads binding", result["reason"])
        uae_ad = next(row for row in documents["ads_destination_review"]["ads"] if row["country"] == "AE")
        paid = self.paid(binding, documents)
        paid["paid_click"].update({key: uae_ad[key] for key in ("campaign_id", "ad_group_id", "ad_id")})
        with fixed_now():
            result = checker.review(**self.inputs(manifest_pin, paid=paid))
        self.assertIn("outside the independently reviewed India English ad scope", result["reason"])
        manifest_pin, binding = self.packet()
        for identity in ("campaign_id", "ad_group_id", "ad_id", "url"):
            with self.subTest(identity=identity), fixed_now():
                paid = self.paid(binding)
                paid["paid_click"][identity] = "outside-reviewed-scope"
                result = checker.review(**self.inputs(manifest_pin, paid=paid))
                self.assertIn("outside the independently reviewed India English ad scope", result["reason"])
        with fixed_now():
            incomplete = self.inputs(manifest_pin, paid=self.paid(binding))
            incomplete["paid_sha256"] = None
            result = checker.review(**incomplete)
            self.assertIn("must be supplied together", result["reason"])
            self.assertFalse(result["configuration_evidence_matched"])

    def test_paid_india_matches_real_receipt_shape_native_action_and_exactly_one_conversion(self):
        manifest_pin, binding = self.packet()
        for part, field, value in [
            ("receipt", "page_id", checker.PAGE_ID), ("receipt", "record_kind", "TEST"),
            ("receipt", "replayed", True), ("receipt", "click_id_sha256", "0" * 64),
            ("provider", "action_id", "wrong-native-action"), ("provider", "duplicate_count", 1),
            ("provider", "attributed_count", 2), ("provider", "live_gtm_version", "wrong-version"),
        ]:
            with self.subTest(part=part, field=field), fixed_now():
                paid = self.paid(binding)
                paid[part][field] = value
                result = checker.review(**self.inputs(manifest_pin, paid=paid))
                self.assertTrue(result["configuration_evidence_matched"])
                self.assertFalse(result["paid_attribution_evidence_matched"])
        paid = self.paid(binding)
        excluded_hash = sha256(self.providers.test_event_id.encode("utf-8")).hexdigest()
        for part in ("receipt", "provider"):
            paid[part]["transaction_id_sha256"] = excluded_hash
        with fixed_now():
            result = checker.review(**self.inputs(manifest_pin, paid=paid))
        self.assertEqual(result["reason"], "The approved delivery TEST is excluded")

    def test_india_paid_click_must_follow_staged_evidence_and_aggregate_cannot_prove_payment(self):
        manifest_pin, binding = self.packet()
        config = self.configuration()
        for component in ("wordpress", "ads", "gtm"):
            config[component]["observed_at_utc"] = "2026-11-27T19:01:30Z"
        paid = self.paid(binding)
        paid["paid_click"].update(clicked_at_utc="2026-11-27T19:02:59Z", observed_at_utc="2026-11-27T19:02:59Z")
        with fixed_now():
            result = checker.review(**self.inputs(manifest_pin, config=config, paid=paid))
            self.assertIn("timestamps do not reconcile", result["reason"])
            aggregate = checker.review(**self.inputs(manifest_pin, paid={"schema": checker.AGGREGATE_SCHEMA}))
        self.assertTrue(aggregate["configuration_evidence_matched"])
        self.assertFalse(aggregate["paid_attribution_evidence_matched"])
        self.assertEqual(aggregate["reason"], checker.AGGREGATE_HOLD)

    def test_cli_accepts_explicit_india_manifest_flags_without_claiming_paid_acceptance(self):
        manifest_pin, _ = self.packet()
        args = self.inputs(manifest_pin)
        observations = ("gtm-export", "gtm-observation", "gtm-capture")
        argv = ["check_provider_receipt.py", str(args["configuration"]), args["configuration_sha256"],
                "--route", "india-en", "--forward-version", "0.2.29", "--release-review", str(self.manifest),
                "--release-review-sha256", manifest_pin]
        for flag in observations:
            argv.extend((f"--{flag}", str(args[flag.replace("-", "_")])))
        output = StringIO()
        with fixed_now(), patch.object(sys, "argv", argv), redirect_stdout(output):
            self.assertEqual(checker.main(), 3)
        self.assertTrue(json.loads(output.getvalue())["configuration_evidence_matched"])


if __name__ == "__main__":
    unittest.main()
