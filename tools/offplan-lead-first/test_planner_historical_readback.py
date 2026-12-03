"""Offline tests using invented keywords, metrics, and source lines."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import planner_historical_readback as replay


LOCALE = "en-DE"
ENDPOINT = "https://googleads.googleapis.com/v26/customers/5730384686:generateKeywordHistoricalMetrics"
SEEDS = [
    "synthetic amber unit",
    "synthetic amber units",
    "synthetic amber-unit",
    "synthetic violet unit",
    "synthetic copper unit",
]


class PlannerHistoricalReadbackTests(TestCase):
    def setUp(self):
        body = {
            "geoTargetConstants": ["geoTargetConstants/2276"],
            "language": "languageConstants/1000",
            "includeAdultKeywords": False,
            "keywordPlanNetwork": "GOOGLE_SEARCH",
            "historicalMetricsOptions": {
                "includeAverageCpc": False,
                "yearMonthRange": {
                    "start": {"month": "NOVEMBER", "year": "2025"},
                    "end": {"month": "OCTOBER", "year": "2026"},
                },
            },
            "keywords": list(SEEDS),
        }
        placements = [{"seed": seed, "source_lines": [10 + index, 40 + index]}
                      for index, seed in enumerate(SEEDS)]
        self.plan = {
            "schema": "bsre.private.offplan-missing-historical-requests.v1",
            "account_id": "573-038-4686",
            "operation": "KeywordPlanIdeaService.GenerateKeywordHistoricalMetrics",
            "execution": "PREPARED_ONLY",
            "reference_sha256": {"synthetic-reference.json": "e" * 64},
            "unobserved_placements": 10,
            "requests": {
                LOCALE: {
                    "scope": "HELD_FIRST_RELEASE_RESEARCH",
                    "country_or_region": "Germany",
                    "body": body,
                    "placements": placements,
                },
            },
            "provider_calls": 0,
            "keyword_admissions": 0,
            "ads_uploads": 0,
        }
        self.plan_sha256 = sha256(json.dumps(self.plan, sort_keys=True).encode("utf-8")).hexdigest()
        self.capture = {
            "schema": "bsre.private.offplan-historical-metrics-capture.v1",
            "source": "AUTHENTICATED_GOOGLE_ADS_V26_HISTORICAL_METRICS",
            "plan_sha256": self.plan_sha256,
            "locale": LOCALE,
            "observed_at_utc": "2026-12-02T18:00:00Z",
            "request": {"method": "POST", "url": ENDPOINT, "body": deepcopy(body)},
            "http_status": 200,
            "response": {
                "results": [
                    {
                        "text": SEEDS[0],
                        "closeVariants": [SEEDS[1]],
                        "keywordMetrics": {
                            "avgMonthlySearches": "0",
                            "monthlySearchVolumes": [
                                {"year": "2026", "month": "OCTOBER", "monthlySearches": "0"},
                                {"year": "2025", "month": "NOVEMBER", "monthlySearches": "37"},
                                {"year": "2026", "month": "JANUARY"},
                                {"year": "2026", "month": "MARCH", "monthlySearches": None},
                            ],
                        },
                    },
                    {
                        "text": "synthetic violet units",
                        "closeVariants": [SEEDS[3]],
                        "keywordMetrics": {},
                    },
                    {"text": SEEDS[4]},
                ],
            },
            "changes_made": False,
        }

    def verify(self, capture=None):
        return replay.verify_readback(self.plan, self.plan_sha256, self.capture if capture is None else capture)

    def test_explicit_group_membership_preserves_placements_and_sparse_metrics(self):
        result = self.verify()
        groups = result["historical_groups"]
        self.assertEqual(len(groups), 3)
        amber, violet, copper = groups
        group_ids = {group["group_id"] for group in groups}
        self.assertEqual(len(group_ids), 3)
        self.assertGreater(min(group_ids), 0)
        self.assertEqual((amber["text"], amber["close_variants"]), (SEEDS[0], [SEEDS[1]]))
        self.assertEqual((violet["text"], violet["close_variants"]), ("synthetic violet units", [SEEDS[3]]))
        self.assertEqual((copper["text"], copper["close_variants"]), (SEEDS[4], []))
        self.assertEqual(amber["metrics"]["avg_monthly_searches"], 0)
        self.assertEqual(amber["metrics"]["monthly_search_volumes"], [
            {"year": 2025, "month": "NOVEMBER", "monthly_searches": 37},
            {"year": 2026, "month": "JANUARY", "monthly_searches": None},
            {"year": 2026, "month": "MARCH", "monthly_searches": None},
            {"year": 2026, "month": "OCTOBER", "monthly_searches": 0},
        ])
        self.assertIsNone(violet["metrics"]["avg_monthly_searches"])
        self.assertEqual(violet["metrics"]["monthly_search_volumes"], [])
        self.assertEqual(result["requested"], [
            {"seed": SEEDS[0], "source_lines": [10, 40], "state": "RETURNED_IN_VARIANT_GROUP", "group_id": amber["group_id"]},
            {"seed": SEEDS[1], "source_lines": [11, 41], "state": "RETURNED_IN_VARIANT_GROUP", "group_id": amber["group_id"]},
            {"seed": SEEDS[2], "source_lines": [12, 42], "state": "OMITTED_BY_PROVIDER", "group_id": None},
            {"seed": SEEDS[3], "source_lines": [13, 43], "state": "RETURNED_IN_VARIANT_GROUP", "group_id": violet["group_id"]},
            {"seed": SEEDS[4], "source_lines": [14, 44], "state": "RETURNED_DIRECT", "group_id": copper["group_id"]},
        ])
        self.assertEqual(result["requested_counts"], {
            "RETURNED_DIRECT": 1,
            "RETURNED_IN_VARIANT_GROUP": 3,
            "OMITTED_BY_PROVIDER": 1,
        })
        self.assertIs(result["provider_verified_here"], False)
        self.assertIs(result["launch_authorized"], False)
        for field in ("provider_calls", "keyword_admissions", "ads_uploads"):
            self.assertEqual(result[field], 0)

    def test_empty_results_leave_all_terms_unreported(self):
        for response in ({}, {"results": []}):
            with self.subTest(response=response):
                self.capture["response"] = response
                result = self.verify()
                self.assertEqual(result["historical_groups"], [])
                self.assertEqual(len(result["requested"]), len(SEEDS))
                for entry in result["requested"]:
                    self.assertEqual(entry["state"], "OMITTED_BY_PROVIDER")
                    self.assertIsNone(entry["group_id"])

    def test_multiple_groups_cannot_claim_the_same_seed(self):
        self.capture["response"]["results"][1]["closeVariants"].append(SEEDS[1])
        with self.assertRaises(ValueError):
            self.verify()

    def test_capture_requires_pinned_scope_and_read_only_provenance(self):
        for field, replacement in (
            ("schema", "unrecognized-capture"),
            ("source", "MANUAL_ESTIMATE"),
            ("plan_sha256", "a" * 64),
            ("locale", "en-FR"),
            ("observed_at_utc", "not a date"),
            ("observed_at_utc", "2026-10-31T23:59:59Z"),
            ("http_status", 429),
            ("http_status", 200.0),
            ("changes_made", True),
            ("changes_made", 0),
        ):
            with self.subTest(field=field, replacement=replacement), self.assertRaises(ValueError):
                self.verify(self.capture | {field: replacement})

    def test_request_must_match_exact_operation_body_and_locale_filters(self):
        for field, replacement in (
            ("method", "GET"),
            ("url", ENDPOINT.replace("5730384686", "0000000000")),
            ("url", ENDPOINT.replace("v26", "v25")),
            ("body", self.capture["request"]["body"] | {"keywords": list(reversed(SEEDS))}),
            ("body", self.capture["request"]["body"] | {"includeAdultKeywords": 0}),
        ):
            with self.subTest(field=field, replacement=replacement), self.assertRaises(ValueError):
                self.verify(self.capture | {"request": self.capture["request"] | {field: replacement}})

        self.plan["requests"][LOCALE]["body"]["geoTargetConstants"] = ["geoTargetConstants/2250"]
        self.capture["request"]["body"]["geoTargetConstants"] = ["geoTargetConstants/2250"]
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_response_shape_and_unbound_groups_fail_closed(self):
        for response in (
            [],
            {"error": {"code": 429}},
            {"results": {}},
            {"results": [{"text": "synthetic unrelated", "keywordMetrics": {}}]},
            {"results": [{"text": SEEDS[0], "keywordMetrics": {"avgMonthlySearches": True}}]},
        ):
            with self.subTest(response=response), self.assertRaises(ValueError):
                self.verify(self.capture | {"response": response})

    def test_duplicate_or_out_of_window_months_fail_closed(self):
        volumes = self.capture["response"]["results"][0]["keywordMetrics"]["monthlySearchVolumes"]
        for candidate in (
            {"year": "2025", "month": "OCTOBER", "monthlySearches": "10"},
            {"year": "2026", "month": "NOVEMBER", "monthlySearches": "10"},
            {"year": "2026", "month": "OCTOBER", "monthlySearches": "4"},
            {"year": "2026", "month": "UNSPECIFIED", "monthlySearches": "4"},
            {"year": "2026", "month": "FEBRUARY", "monthlySearches": "-1"},
            {"year": "2026", "month": "FEBRUARY", "monthlySearches": "9223372036854775808"},
        ):
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                volumes.append(candidate)
                try:
                    self.verify()
                finally:
                    volumes.pop()

    def test_cli_rejects_duplicate_json_fields_after_matching_file_pins(self):
        plan_bytes = json.dumps(self.plan, sort_keys=True).encode("utf-8")
        capture_bytes = json.dumps(self.capture).replace('"http_status": 200', '"http_status": 200, "http_status": 200')
        capture_bytes = capture_bytes.encode("utf-8")
        with TemporaryDirectory() as directory:
            plan = Path(directory) / "synthetic-plan.json"
            capture = Path(directory) / "synthetic-capture.json"
            plan.write_bytes(plan_bytes)
            capture.write_bytes(capture_bytes)
            argv = ["planner_historical_readback", str(plan), sha256(plan_bytes).hexdigest(),
                    str(capture), sha256(capture_bytes).hexdigest()]
            with patch("sys.argv", argv), redirect_stderr(StringIO()) as error, redirect_stdout(StringIO()) as output:
                with self.assertRaises(SystemExit) as failure:
                    replay.main()
            self.assertEqual(failure.exception.code, 2)
            self.assertIn("Duplicate capture field", error.getvalue())
            self.assertEqual(output.getvalue(), "")
