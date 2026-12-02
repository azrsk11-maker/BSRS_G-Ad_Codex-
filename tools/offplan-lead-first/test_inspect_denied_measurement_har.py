"""Synthetic whole-tab network observations. No HTTP requests are made."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import inspect_denied_measurement_har as check
from test_inspect_granted_ads_har import request


def fixture():
    landing = check.SITE + "/enquire/off-plan/"
    review = {
        "schema": check.SCHEMA, "scope": "fixture", "landing_url": landing, "phase": "default",
        "capture_started_at_utc": "2026-11-30T00:00:00Z",
        "observed_at_utc": "2026-11-30T00:00:09Z", "whole_tab_unfiltered": True,
    }
    entries = [request(landing, 0), request(check.SITE + "/assets/sample.css", 1, resource="stylesheet")]
    return {"log": {"version": "1.2", "creator": {"name": "WebInspector"}, "entries": entries}}, review, entries


class DeniedHarTests(unittest.TestCase):
    def test_each_phase_keeps_clean_synthetic_output_non_authoritative(self):
        for phase in sorted(check.PHASES):
            with self.subTest(phase=phase):
                har, review, _ = fixture()
                review["phase"] = phase
                result = check.inspect(har, review, "a" * 64, "b" * 64)
                self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
                self.assertEqual(result["request_count"], 2)
                self.assertTrue(result["independent_browser_review_required"])
                self.assertFalse(result["launch_authorized"])

    def test_fresh_exact_landing_with_first_party_assets(self):
        har, review, entries = fixture()
        review.update(scope="business", landing_url=check.SITE + "/off-plan-dubai-de-de/")
        entries[0]["request"]["url"] = review["landing_url"]
        result = check.inspect(har, review, "a" * 64, "b" * 64)
        self.assertEqual(result["status"], "NO_KNOWN_OPTIONAL_REQUESTS_FOUND")
        self.assertEqual(set(result["signals"].values()), {0})
        self.assertTrue(result["independent_browser_review_required"])

    def test_full_tab_signals_are_detected_without_reporting_urls_or_ids(self):
        for url, method, signal in (
            ("https://www.googletagmanager.com/gtag/js?id=secret-fixture-canary", "GET", "known_provider"),
            ("https://ssl.google-analytics.com/collect", "GET", "known_provider"),
            ("https://cdn.example.invalid/theme.js?token=secret-fixture-canary", "GET", "unclassified_cross_origin"),
            (check.SITE + "/wp-json/bsre/v1/measurement/runtime", "GET", "own_optional_runtime"),
            (check.SITE + "/?rest_route=%2Fbsre%2Fv1%2Foffplan-country%2Foff-plan-dubai-de-de%2Fad-runtime",
             "GET", "own_optional_runtime"),
            (check.SITE + "/wp-json/bsre/v1/lead", "POST", "outside_get_head"),
            ("https://www.google.com/%70agead/conversion/12345/", "GET", "conversion_path"),
        ):
            with self.subTest(signal=signal):
                har, review, entries = fixture()
                entries.append(request(url, 3, resource="script", method=method))
                result = check.inspect(har, review, "a" * 64, "b" * 64)
                self.assertEqual(result["status"], "NETWORK_REVIEW_REQUIRED")
                self.assertEqual(result["signals"][signal], 1)
                self.assertNotIn("secret-fixture-canary", json.dumps(result))
                self.assertFalse(result["launch_authorized"])

    def test_incomplete_filtered_cached_unsafe_and_cross_window_inputs_hold(self):
        for case in ("no_landing", "filter", "phase", "duplicate", "cached", "private_header", "outside"):
            with self.subTest(case=case):
                har, review, entries = fixture()
                if case == "no_landing":
                    entries[0]["request"]["url"] = check.SITE + "/"
                elif case == "filter":
                    review["whole_tab_unfiltered"] = False
                elif case == "phase":
                    review["phase"] = "granted"
                elif case == "duplicate":
                    entries.append(request(review["landing_url"], 3))
                elif case == "cached":
                    entries[0]["_fromCache"] = True
                elif case == "private_header":
                    entries[0]["request"]["headers"] = [{"name": "Cookie", "value": "fixture"}]
                else:
                    entries.append(request(check.SITE + "/late.js", 10, resource="script"))
                with self.assertRaises(ValueError):
                    check.inspect(har, review, "a" * 64, "b" * 64)

    def test_cli_pins_both_inputs_and_keeps_holds_distinct(self):
        har, review, entries = fixture()
        entries.append(request("https://metrics.example.invalid/sample", 3, resource="script"))
        with TemporaryDirectory() as folder:
            parent = Path(folder)
            args = [sys.executable, "-B", str(Path(check.__file__).resolve())]
            for name, document in (("network", har), ("review", review)):
                path = parent / (name + ".json")
                data = json.dumps(document).encode()
                path.write_bytes(data)
                args.extend((str(path), sha256(data).hexdigest()))
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "NETWORK_REVIEW_REQUIRED")
            result = subprocess.run([*args[:-1], "0" * 64], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
