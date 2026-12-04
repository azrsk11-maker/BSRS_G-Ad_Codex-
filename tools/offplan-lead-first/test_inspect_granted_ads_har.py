"""Exercise the offline projection with synthetic Chrome DevTools records."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import inspect_granted_ads_har as check
from release_review_common import GERMAN_ADVERTISING_ROUTE, R7_RELEASE
from release_review_hosted import REGIONAL_MEASUREMENT_DOCUMENTS
from test_release_review_hosted import fixture as hosted_fixture


POLICY = "sandbox allow-scripts; default-src 'none'; frame-src 'none'"
SYNTHETIC_ADS_TAG_ID = "AW-9999999999"
DE = "/off-plan-dubai-en-de/"
FR = "/off-plan-dubai-en-fr/"
TW = "/off-plan-dubai-en-tw/"
GERMAN_NOTICE = "bsre-de-offplan-ads-local-notice-v2"


def request(url, time, *, resource="document", method="GET", headers=()):
    return {
        "request": {"method": method, "url": url},
        "response": {"status": 200, "redirectURL": "", "_transferSize": 400,
                     "headers": [{"name": name, "value": value} for name, value in headers]},
        "startedDateTime": f"2026-11-30T00:00:{time:02d}.501Z", "_resourceType": resource,
    }


def fixture(path=check.UAE, *, page_id=None, runtime_path=None):
    if path in check.ENDPOINTS:
        page_id, runtime_path = check.ENDPOINTS[path]
    created = {
        "schema": check.SCHEMA, "scope": "fixture", "landing_url": check.SITE + path,
        "page_id": page_id, "configuration_sha256": "a" * 64,
        "gtm_public_id": "GTM-PROBEONLY", "ads_tag_id": SYNTHETIC_ADS_TAG_ID,
        "grant_observed_at_utc": "2026-11-30T00:00:02Z", "observed_at_utc": "2026-11-30T00:00:09Z",
    }
    runtime = check.SITE + runtime_path + "?purpose=advertising&scope=off-plan"
    entries = [
        request(created["landing_url"], 0),
        request(runtime, 2, headers=(("Content-Security-Policy", POLICY),)),
        request(check.ADS_SCRIPT_ORIGIN + "/gtm.js?id=" + created["gtm_public_id"], 3, resource="script"),
        request(check.ADS_SCRIPT_ORIGIN + "/gtag/js?id=" + created["ads_tag_id"], 4, resource="script"),
        request(check.SITE + "/wp-json/bsre/v1/consent/update", 2, method="POST"),
    ]
    return {"log": {"creator": {"name": "WebInspector"}, "version": "1.2", "entries": entries}}, created, entries


def document_bytes(document):
    return json.dumps(document).encode("utf-8")


def regional_fixture(path=DE, *, profile=check.PHONE_PROFILE):
    documents, _, _ = hosted_fixture(DE, FR, TW, release=check.PHONE_RELEASE)
    template_path = DE if path == GERMAN_ADVERTISING_ROUTE else path
    configuration_name, receipt_name = REGIONAL_MEASUREMENT_DOCUMENTS[template_path]
    configuration, receipt = documents[configuration_name], documents[receipt_name]
    wordpress = configuration["wordpress"]
    if path == GERMAN_ADVERTISING_ROUTE:
        wordpress.update(url=check.SITE + path, page_id=30901, country_notice_version=GERMAN_NOTICE)
        receipt["route_path"] = path
    wordpress["archive_sha256"] = check.REGIONAL_PROFILES[profile].forward_sha256
    configuration_pin = sha256(document_bytes(configuration)).hexdigest()
    receipt["configuration_sha256"] = configuration_pin
    har, descriptor, entries = fixture(
        path, page_id=wordpress["page_id"],
        runtime_path="/wp-json/bsre/v1/offplan-country/" + path.strip("/") + "/ad-runtime",
    )
    descriptor.update(schema=check.REGIONAL_SCHEMA, profile=profile, gtm_public_id=check.GTM_PUBLIC_ID,
                      configuration_sha256=configuration_pin,
                      configuration_receipt_sha256=sha256(document_bytes(receipt)).hexdigest())
    entries[2]["request"]["url"] = check.ADS_SCRIPT_ORIGIN + "/gtm.js?id=" + descriptor["gtm_public_id"]
    return har, descriptor, entries, {"configuration": configuration, "configuration_receipt": receipt}


@patch.object(check, "ADS_TAG_ID_SHA256", sha256(SYNTHETIC_ADS_TAG_ID.encode("ascii")).hexdigest())
class GrantedAdsHarTests(unittest.TestCase):
    def project(self, har, descriptor, **provider):
        return check.inspect(har, descriptor, "c" * 64, "d" * 64, **provider)

    def test_canonical_and_india_project_only_redacted_network_fields(self):
        for path in (check.UAE, check.INDIA):
            with self.subTest(path=path):
                har, descriptor, entries = fixture(path)
                entries[4]["request"]["postData"] = {"text": "synthetic-private-consent"}
                result = self.project(har, descriptor)
                self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
                fields = result["network_fields"]
                self.assertEqual(fields["landing_url"], descriptor["landing_url"])
                self.assertEqual(fields["runtime_csp_sha256"], sha256(POLICY.encode()).hexdigest())
                self.assertEqual(fields["scripts"]["ads_tag"]["response_source"], "NETWORK")
                self.assertTrue(result["independent_browser_review_required"])
                self.assertFalse(result["conversion_absence_verified"])
                self.assertFalse(result["launch_authorized"])
                encoded = json.dumps(result)
                for raw in (descriptor["gtm_public_id"], descriptor["ads_tag_id"], POLICY, "synthetic-private-consent"):
                    self.assertNotIn(raw, encoded)

    def test_business_v1_requires_exact_tag_ids_even_when_har_and_descriptor_agree(self):
        for path in (check.UAE, check.INDIA):
            for gtm_id, ads_id, valid in (
                (check.GTM_PUBLIC_ID, SYNTHETIC_ADS_TAG_ID, True),
                ("GTM-WRONG", SYNTHETIC_ADS_TAG_ID, False),
                (check.GTM_PUBLIC_ID, "AW-8888888888", False),
            ):
                with self.subTest(path=path, gtm_id=gtm_id, ads_id=ads_id):
                    har, descriptor, entries = fixture(path)
                    descriptor.update(scope="business", gtm_public_id=gtm_id, ads_tag_id=ads_id)
                    entries[2]["request"]["url"] = check.ADS_SCRIPT_ORIGIN + "/gtm.js?id=" + gtm_id
                    entries[3]["request"]["url"] = check.ADS_SCRIPT_ORIGIN + "/gtag/js?id=" + ads_id
                    if valid:
                        self.assertEqual(self.project(har, descriptor)["status"], "ADS_HAR_NETWORK_FIELDS_EXTRACTED")
                    else:
                        with self.assertRaisesRegex(ValueError, "exact business GTM and Ads tag identities"):
                            self.project(har, descriptor)

    def test_regional_english_projects_each_exact_route_and_keeps_fixture_status(self):
        for path in (DE, FR, TW):
            with self.subTest(path=path):
                har, descriptor, entries, provider = regional_fixture(path)
                entries[4]["request"]["url"] = check.SITE + "/wp-json/bsre/v1/offplan-country/" + path.strip("/") + "/ad-choice"
                result = self.project(har, descriptor, **provider)
                self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
                fields = result["network_fields"]
                self.assertEqual(fields["landing_url"], check.SITE + path)
                self.assertEqual(fields["page_id"], descriptor["page_id"])
                self.assertEqual(fields["configuration_sha256"], descriptor["configuration_sha256"])
                self.assertEqual(fields["runtime_csp_sha256"], sha256(POLICY.encode()).hexdigest())
                self.assertTrue(result["independent_browser_review_required"])
                self.assertFalse(result["conversion_absence_verified"])
                self.assertFalse(result["provider_health_verified"])
                self.assertFalse(result["launch_authorized"])
                self.assertNotIn(descriptor["configuration_receipt_sha256"], json.dumps(result))

    def test_regional_requires_a_reviewed_profile_and_both_provider_documents(self):
        har, descriptor, _, provider = regional_fixture()
        for changes in ({"profile": "r7"}, {"configuration_receipt_sha256": ""},
                        {"landing_url": check.SITE + "/off-plan-dubai-de-de/"},
                        {"landing_url": check.SITE + "/off-plan-dubai-en-xx/"},
                        {"landing_url": check.SITE + check.INDIA},
                        {"page_id": check.INDIA_PAGE_ID}, {"page_id": 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.project(har, descriptor | changes, **provider)
        for missing in provider:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                self.project(har, descriptor, **{key: value for key, value in provider.items() if key != missing})
        legacy = {key: value for key, value in descriptor.items() if key in check.REVIEW_FIELDS}
        with self.assertRaises(ValueError):
            self.project(har, legacy | {"schema": check.SCHEMA})

    def test_withdrawal_profile_binds_exact_regional_english_archive_and_policy(self):
        for path in (DE, FR, TW):
            with self.subTest(path=path):
                har, descriptor, _, provider = regional_fixture(path, profile=check.WITHDRAWAL_PROFILE)
                result = self.project(har, descriptor, **provider)
                self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
                self.assertEqual(result["network_fields"]["landing_url"], check.SITE + path)
                self.assertFalse(result["launch_authorized"])

                with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                    self.project(har, descriptor | {"profile": check.PHONE_PROFILE}, **provider)
                wordpress = provider["configuration"]["wordpress"]
                wordpress["archive_sha256"] = check.WITHDRAWAL_REVIEW_RELEASE.recovery_sha256
                with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                    self.project(har, descriptor, **provider)
                wordpress["archive_sha256"] = check.WITHDRAWAL_REVIEW_RELEASE.forward_sha256
                wordpress["country_notice_version"] = GERMAN_NOTICE
                with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                    self.project(har, descriptor, **provider)

    def test_withdrawal_profile_projects_the_exact_german_route(self):
        path = GERMAN_ADVERTISING_ROUTE
        har, descriptor, entries, provider = regional_fixture(path, profile=check.WITHDRAWAL_PROFILE)
        entries[4]["request"]["url"] = f"{check.SITE}/wp-json/bsre/v1/offplan-country{path}ad-choice"

        result = self.project(har, descriptor, **provider)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertEqual(result["network_fields"]["landing_url"], check.SITE + path)
        self.assertEqual(result["network_fields"]["page_id"], descriptor["page_id"])
        self.assertEqual(result["network_fields"]["configuration_sha256"], descriptor["configuration_sha256"])
        self.assertTrue(result["independent_browser_review_required"])
        self.assertFalse(result["conversion_absence_verified"])
        self.assertFalse(result["provider_health_verified"])
        self.assertFalse(result["launch_authorized"])

    def test_joined_profile_accepts_its_forward_and_holds_the_inverse_and_intake_only_routes(self):
        release = check.JOINED_RETRY_RELEASE
        self.assertEqual(release.forward_version, release.recovery_version)
        for path in (DE, FR, TW, GERMAN_ADVERTISING_ROUTE):
            with self.subTest(path=path):
                har, descriptor, _, provider = regional_fixture(path, profile=check.JOINED_RETRY_PROFILE)
                result = self.project(har, descriptor, **provider)
                self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
                self.assertFalse(result["launch_authorized"])
                self.assertEqual(result["network_fields"]["landing_url"], check.SITE + path)
                with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                    self.project(har, descriptor | {"profile": check.WITHDRAWAL_PROFILE}, **provider)
                with patch.dict(provider["configuration"]["wordpress"], {"archive_sha256": release.recovery_sha256}):
                    with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                        self.project(har, descriptor, **provider)
        for path in ("/off-plan-dubai-fr-fr/", "/off-plan-dubai-zh-hant-tw/"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "reviewed regional route"):
                check.reviewed_route(descriptor | {"landing_url": check.SITE + path})

    def test_german_and_intake_only_routes_remain_profile_scoped(self):
        _, descriptor, _, _ = regional_fixture(GERMAN_ADVERTISING_ROUTE, profile=check.WITHDRAWAL_PROFILE)
        for changes in (
            {"profile": check.PHONE_PROFILE},
            {"landing_url": GERMAN_ADVERTISING_ROUTE},
            {"landing_url": descriptor["landing_url"] + "?bsre_locale=de-DE"},
            {"landing_url": check.SITE + "/off-plan-dubai-fr-fr/"},
            {"landing_url": check.SITE + "/off-plan-dubai-zh-hant-tw/"},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "reviewed regional route"):
                check.reviewed_route(descriptor | changes)

    def test_german_requires_its_own_provider_binding_and_clean_runtime(self):
        path = GERMAN_ADVERTISING_ROUTE
        har, descriptor, entries, provider = regional_fixture(path, profile=check.WITHDRAWAL_PROFILE)
        _, _, english_entries, english_provider = regional_fixture(DE, profile=check.WITHDRAWAL_PROFILE)
        for key in provider:
            with self.subTest(english_document=key), self.assertRaises(ValueError):
                self.project(har, descriptor, **(provider | {key: english_provider[key]}))

        wordpress = provider["configuration"]["wordpress"]
        for field, value in (
            ("country_notice_version", english_provider["configuration"]["wordpress"]["country_notice_version"]),
            ("archive_sha256", check.WITHDRAWAL_REVIEW_RELEASE.recovery_sha256),
        ):
            with self.subTest(field=field), patch.dict(wordpress, {field: value}):
                with self.assertRaisesRegex(ValueError, "reviewed page, archive or advertising policy"):
                    self.project(har, descriptor, **provider)

        runtime_url = entries[1]["request"]["url"]
        for url in (english_entries[1]["request"]["url"], runtime_url + "&gclid=synthetic"):
            with self.subTest(runtime=url), patch.dict(entries[1]["request"], {"url": url}):
                with self.assertRaises(ValueError):
                    self.project(har, descriptor, **provider)

    def test_regional_configuration_and_receipt_must_match_route_policy_and_hash(self):
        for document, field, value in (
            ("configuration_receipt", "route_path", FR),
            ("configuration_receipt", "configuration_sha256", "f" * 64),
            ("configuration_receipt", "hosted_route_receipt_sha256", None),
            ("configuration_receipt", "ads_destinations_sha256", None),
            ("configuration_receipt", "configuration_evidence_matched", False),
            ("configuration_receipt", "provider_independently_checked", True),
            ("ads", "destination_sha256", "f" * 64),
            ("wordpress", "url", check.SITE + FR),
            ("wordpress", "page_id", 30001),
            ("wordpress", "country_notice_version", "bsre-en-fr-offplan-ads-review-v1"),
            ("wordpress", "archive_sha256", check.PHONE_RELEASE.recovery_sha256),
            ("wordpress", "archive_sha256", R7_RELEASE.forward_sha256),
            ("wordpress", "advertising_enabled", False),
            ("wordpress", "provenance", "UNAUTHENTICATED"),
            ("wordpress", "observed_at_utc", "2026-11-30T00:00:03Z"),
        ):
            with self.subTest(document=document, field=field, value=value):
                har, descriptor, _, provider = regional_fixture()
                target = provider["configuration_receipt"] if document == "configuration_receipt" else provider["configuration"][document]
                if value is None:
                    del target[field]
                else:
                    target[field] = value
                with self.assertRaises(ValueError):
                    self.project(har, descriptor, **provider)

    def test_regional_requires_exact_tag_ids_even_when_the_har_and_descriptor_agree(self):
        for field, index, path, wrong_id in (
            ("gtm_public_id", 2, "/gtm.js", "GTM-WRONG"),
            ("ads_tag_id", 3, "/gtag/js", "AW-8888888888"),
        ):
            with self.subTest(field=field):
                har, descriptor, entries, provider = regional_fixture()
                descriptor[field] = wrong_id
                entries[index]["request"]["url"] = check.ADS_SCRIPT_ORIGIN + path + "?id=" + wrong_id
                with self.assertRaisesRegex(ValueError, "exact regional GTM and Ads tag identities"):
                    self.project(har, descriptor, **provider)

    def test_regional_capture_rejects_mixed_landings_and_runtime_requests(self):
        har, descriptor, entries, provider = regional_fixture()
        runtime_url = entries[1]["request"]["url"]
        for url in (
            check.SITE + FR,
            check.SITE + TW.removesuffix("/"),
            check.SITE + "/off-plan-dubai-zh-hant-tw/",
            check.SITE + "/off-plan-dubai-en-xx/",
            check.SITE + check.UAE,
            check.SITE + check.INDIA,
            check.SITE + check.ENDPOINTS[check.UAE][1] + "?purpose=advertising&scope=off-plan",
            runtime_url.replace(DE.strip("/"), FR.strip("/")),
            runtime_url.replace(DE.strip("/"), "off-plan-dubai-de-de"),
            runtime_url + "&gclid=",
            check.SITE + DE + "?gclid=",
            check.SITE + "/?rest_route=%2Fbsre%2Fv1%2Foffplan-country%2Foff-plan-dubai-en-tw%2Fad-runtime",
        ):
            with self.subTest(url=url):
                entries.append(request(url, 3))
                try:
                    with self.assertRaises(ValueError):
                        self.project(har, descriptor, **provider)
                finally:
                    entries.pop()

    def test_holds_missing_duplicate_wrong_tag_and_wrong_frame(self):
        for change in ("missing", "duplicate", "tag", "stage", "route", "csp"):
            with self.subTest(change=change):
                har, descriptor, entries = fixture()
                if change == "missing":
                    entries.pop(3)
                elif change == "duplicate":
                    entries.append(entries[3])
                elif change == "tag":
                    entries[3]["request"]["url"] += "000"
                elif change == "stage":
                    entries[2]["startedDateTime"] = "2026-11-30T00:00:01.991Z"
                elif change == "route":
                    descriptor["page_id"] = check.INDIA_PAGE_ID
                else:
                    entries[1]["response"]["headers"][0]["value"] = "sandbox allow-scripts allow-same-origin"
                with self.assertRaises(ValueError):
                    self.project(har, descriptor)

    def test_blocks_cookie_free_capture_with_a_lead_conversion_or_click_id(self):
        for value, method in (
            (check.SITE + "/wp-json/bsre/v1/lead", "POST"),
            (check.SITE + "/?rest_route=%2Fbsre%2Fv1%2Flead", "POST"),
            (check.SITE + "/wp-json/bsre/v1/offplan-country/off-plan-dubai-en-in/lead", "POST"),
            ("https://www.googleadservices.com/pagead/1p-conversion/999", "GET"),
            (check.SITE + check.UAE + "?gclid=synthetic", "GET"),
        ):
            with self.subTest(value=value):
                har, descriptor, entries = fixture()
                entries.append(request(value, 3, method=method))
                with self.assertRaises(ValueError):
                    self.project(har, descriptor)

    def test_holds_cached_worker_blocked_or_redirected_responses(self):
        for field, value in (
            ("_transferSize", 0), ("_transferSize", True), ("_fetchedViaServiceWorker", True),
            ("_error", "net::ERR_BLOCKED_BY_CSP"), ("redirectURL", "https://other.invalid"), ("status", 304),
            ("status", 0),
        ):
            with self.subTest(field=field):
                har, descriptor, entries = fixture()
                entries[3]["response"][field] = value
                with self.assertRaisesRegex(ValueError, "direct successful Chrome"):
                    self.project(har, descriptor)
        har, descriptor, entries = fixture()
        entries[3]["_fromCache"] = "memory"
        with self.assertRaisesRegex(ValueError, "direct successful Chrome"):
            self.project(har, descriptor)

    def test_holds_unsanitized_cookie_and_authorization_fields(self):
        for kind, field in (("request", "Cookie"), ("request", "Authorization"), ("response", "Set-Cookie")):
            with self.subTest(field=field):
                har, descriptor, entries = fixture()
                entries[0][kind]["headers"] = [{"name": field, "value": "synthetic-secret"}]
                with self.assertRaisesRegex(ValueError, "private cookie or authorization fields"):
                    self.project(har, descriptor)

    def test_cli_rejects_a_changed_pin_and_duplicate_json_without_echoing_raw(self):
        program = Path(check.__file__)
        har, descriptor, entries = fixture()
        entries[4]["request"]["postData"] = {"text": "synthetic-sensitive"}
        with TemporaryDirectory() as directory:
            input_file = Path(directory) / "local.har"
            review_file = Path(directory) / "review.json"
            body = json.dumps(har).encode()
            review = json.dumps(descriptor).encode()
            input_file.write_bytes(body)
            review_file.write_bytes(review)
            entrypoint = [sys.executable, "-B", str(program), str(input_file)]
            review_args = [str(review_file), sha256(review).hexdigest()]
            success = subprocess.run(entrypoint + [sha256(body).hexdigest()] + review_args, capture_output=True, check=True)
            self.assertNotIn(b"synthetic-sensitive", success.stdout)
            changed = subprocess.run(entrypoint + ["0" * 64] + review_args, capture_output=True, check=False)
            self.assertNotEqual(changed.returncode, 0)
            dupe = b'{"log": {}, ' + body[1:]
            input_file.write_bytes(dupe)
            invalid = subprocess.run(entrypoint + [sha256(dupe).hexdigest()] + review_args, capture_output=True, check=False)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertNotIn(b"synthetic-sensitive", invalid.stderr)

    def test_regional_cli_hashes_both_provider_files(self):
        har, descriptor, _, provider = regional_fixture(profile=check.WITHDRAWAL_PROFILE)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            har_path, review_path = folder / "local.har", folder / "review.json"
            har_body, review_body = document_bytes(har), document_bytes(descriptor)
            har_path.write_bytes(har_body)
            review_path.write_bytes(review_body)
            cmd = [str(Path(check.__file__)), str(har_path), sha256(har_body).hexdigest(),
                   str(review_path), sha256(review_body).hexdigest()]
            provider_files = []
            for name, document in provider.items():
                path = folder / f"{name}.json"
                body = document_bytes(document)
                path.write_bytes(body)
                provider_files.append((path, body))
                cmd.extend((f"--provider-{name.replace('_', '-')}", str(path)))
            with patch.object(sys, "argv", cmd):
                with redirect_stdout(StringIO()) as output:
                    check.main()
                self.assertEqual(json.loads(output.getvalue())["status"], "SYNTHETIC_FIXTURE_ONLY")
                for path, body in provider_files:
                    with self.subTest(path=path.name):
                        path.write_bytes(body + b" ")
                        with redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit) as failure:
                            check.main()
                        self.assertEqual(failure.exception.code, 1)
                        self.assertIn("HAR evidence held", error.getvalue())
                        path.write_bytes(body)


if __name__ == "__main__":
    unittest.main()
