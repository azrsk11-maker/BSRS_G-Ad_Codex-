"""Exercise the offline projection with synthetic Chrome DevTools records."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import inspect_granted_ads_har as check


POLICY = "sandbox allow-scripts; default-src 'none'; frame-src 'none'"


def request(url, time, *, resource="document", method="GET", headers=()):
    return {
        "request": {"method": method, "url": url},
        "response": {"status": 200, "redirectURL": "", "_transferSize": 400,
                     "headers": [{"name": name, "value": value} for name, value in headers]},
        "startedDateTime": f"2026-11-30T00:00:{time:02d}.501Z", "_resourceType": resource,
    }


def fixture(path=check.UAE):
    created = {
        "schema": check.SCHEMA, "scope": "fixture", "landing_url": check.SITE + path,
        "page_id": check.ENDPOINTS[path][0], "configuration_sha256": "a" * 64,
        "gtm_public_id": "GTM-PROBEONLY", "ads_tag_id": "AW-9999999999",
        "grant_observed_at_utc": "2026-11-30T00:00:02Z", "observed_at_utc": "2026-11-30T00:00:09Z",
    }
    runtime = check.SITE + check.ENDPOINTS[path][1] + "?purpose=advertising&scope=off-plan"
    entries = [
        request(created["landing_url"], 0),
        request(runtime, 2, headers=(("Content-Security-Policy", POLICY),)),
        request(check.ADS_SCRIPT_ORIGIN + "/gtm.js?id=" + created["gtm_public_id"], 3, resource="script"),
        request(check.ADS_SCRIPT_ORIGIN + "/gtag/js?id=" + created["ads_tag_id"], 4, resource="script"),
        request(check.SITE + "/wp-json/bsre/v1/consent/update", 2, method="POST"),
    ]
    return {"log": {"creator": {"name": "WebInspector"}, "version": "1.2", "entries": entries}}, created, entries


class GrantedAdsHarTests(unittest.TestCase):
    def project(self, har, descriptor):
        return check.inspect(har, descriptor, "c" * 64, "d" * 64)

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


if __name__ == "__main__":
    unittest.main()
