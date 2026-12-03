"""Exercise the candidate history profile using invented terms and provider responses."""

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
MARKETS = {
    "en-AE": ("United Arab Emirates", 2784),
    "en-DE": ("Germany", 2276),
    "en-FR": ("France", 2250),
    "en-IN": ("India", 2356),
}
AMBER = "synthetic amber buyers"
SECOND_AMBER = "synthetic amber buyer"
INFORMATION = "synthetic violet guide"
OMITTED = "synthetic copper buyers"
CANDIDATES = [
    {"seed": AMBER, "role": "purchase_candidate"},
    {"seed": SECOND_AMBER, "role": "purchase_candidate"},
    {"seed": INFORMATION, "role": "informational_candidate"},
    {"seed": OMITTED, "role": "purchase_candidate"},
]


def encode(value):
    return json.dumps(value, sort_keys=True).encode("utf-8")


def digest(value):
    return sha256(encode(value)).hexdigest()


def anchors(locale):
    return [f"synthetic reviewed anchor {locale}", f"synthetic second reviewed anchor {locale}",
            f"synthetic third reviewed anchor {locale}"]


def sync_body(market, locale):
    market["body"] = replay.historical_request_body(locale, [row["seed"] for row in market["terms"]])


class PlannerCandidateHistoryTests(TestCase):
    def setUp(self):
        self.plan = {
            "schema": replay.CANDIDATE_PLAN_SCHEMA,
            "account_id": replay.ACCOUNT,
            "operation": replay.OPERATION,
            "execution": "PREPARED_ONLY",
            "reference_sha256": {"synthetic-related-reference.json": "a" * 64},
            "candidate_terms": len(CANDIDATES),
            "provider_calls": 0,
            "keyword_admissions": 0,
            "ads_uploads": 0,
            "requests": {},
        }
        for locale, (country, _) in MARKETS.items():
            market = {
                "scope": replay.CANDIDATE_SCOPE,
                "country_or_region": country,
                "terms": deepcopy(CANDIDATES) + [
                    {"seed": seed, "role": "reviewed_anchor"} for seed in anchors(locale)
                ],
            }
            sync_body(market, locale)
            self.plan["requests"][locale] = market
        self.capture = self.captured(LOCALE)

    def captured(self, locale):
        first_anchor, second_anchor, third_anchor = anchors(locale)
        return {
            "schema": replay.CAPTURE_SCHEMA,
            "source": replay.SOURCE,
            "plan_sha256": digest(self.plan),
            "locale": locale,
            "observed_at_utc": "2026-12-03T18:00:00Z",
            "request": {"method": "POST", "url": replay.ENDPOINT, "body": deepcopy(self.plan["requests"][locale]["body"])},
            "http_status": 200,
            "response": {"results": [
                {"text": AMBER, "closeVariants": [first_anchor, SECOND_AMBER, second_anchor],
                 "keywordMetrics": {"avgMonthlySearches": "0"}},
                {"text": "synthetic violet guides", "closeVariants": [INFORMATION]},
                {"text": third_anchor, "keywordMetrics": {"avgMonthlySearches": "100"}},
            ]},
            "changes_made": False,
        }

    def verify(self, *, plan=None, capture=None, pin=None):
        if plan is None:
            plan = self.plan
        if capture is None:
            capture = self.capture | {"plan_sha256": digest(plan)}
        return replay.verify_readback(plan, digest(plan) if pin is None else pin, capture)

    def test_request_preserves_exact_four_english_market_scopes_and_order(self):
        self.assertEqual(set(replay.CANDIDATE_LOCALES), set(MARKETS))
        self.assertEqual(replay.CANDIDATE_SCOPE, "PURCHASE_VARIANT_RESEARCH")
        self.assertEqual(set(replay.CANDIDATE_ROLES), {"purchase_candidate", "informational_candidate", "reviewed_anchor"})
        for locale, (_, country_id) in MARKETS.items():
            with self.subTest(locale=locale):
                market = self.plan["requests"][locale]
                self.assertEqual(market["body"], {
                    "geoTargetConstants": [f"geoTargetConstants/{country_id}"],
                    "language": "languageConstants/1000",
                    "includeAdultKeywords": False,
                    "keywordPlanNetwork": "GOOGLE_SEARCH",
                    "historicalMetricsOptions": {
                        "includeAverageCpc": False,
                        "yearMonthRange": {"start": {"year": "2025", "month": "NOVEMBER"},
                                           "end": {"year": "2026", "month": "OCTOBER"}},
                    },
                    "keywords": [row["seed"] for row in CANDIDATES] + anchors(locale),
                })
                result = self.verify(capture=self.captured(locale))
                self.assertEqual(result["locale"], locale)
                self.assertEqual(result["scope"], replay.CANDIDATE_SCOPE)

    def test_groups_hold_metrics_once_and_count_terms_that_share_reviewed_anchors(self):
        result = self.verify()
        groups = result["historical_groups"]
        self.assertEqual(len(groups), 3)
        coalesced, information, anchor_only = groups
        first_anchor, second_anchor, third_anchor = anchors(LOCALE)
        self.assertEqual(coalesced["close_variants"], [first_anchor, SECOND_AMBER, second_anchor])
        self.assertEqual(coalesced["metrics"]["avg_monthly_searches"], 0)
        self.assertIsNone(information["metrics"]["avg_monthly_searches"])
        self.assertEqual(anchor_only["metrics"]["avg_monthly_searches"], 100)
        self.assertEqual(result["candidate_membership_counts"], {
            "joined_to_reviewed_anchor": 2, "without_reviewed_anchor": 1, "omitted_by_provider": 1,
        })
        requested = {row["seed"]: row for row in result["requested"]}
        for seed in (AMBER, SECOND_AMBER, first_anchor, second_anchor):
            self.assertEqual(requested[seed]["group_id"], coalesced["group_id"])
        self.assertEqual(requested[INFORMATION]["role"], "informational_candidate")
        self.assertEqual(requested[INFORMATION]["state"], "RETURNED_IN_VARIANT_GROUP")
        self.assertEqual(requested[INFORMATION]["group_id"], information["group_id"])
        self.assertEqual(requested[third_anchor]["group_id"], anchor_only["group_id"])
        self.assertEqual(requested[OMITTED]["state"], "OMITTED_BY_PROVIDER")
        self.assertIsNone(requested[OMITTED]["group_id"])
        self.assertTrue(all("metrics" not in row and "source_lines" not in row for row in requested.values()))
        self.assertIs(result["volume_aggregation_authorized"], False)
        self.assertIs(result["launch_authorized"], False)
        self.assertIs(result["provider_verified_here"], False)
        for field in ("provider_calls", "keyword_admissions", "ads_uploads"):
            self.assertEqual(result[field], 0)

    def test_empty_result_counts_candidate_omissions_without_counting_anchors(self):
        result = self.verify(capture=self.capture | {"response": {}})
        self.assertEqual(result["historical_groups"], [])
        self.assertEqual(result["candidate_membership_counts"], {
            "joined_to_reviewed_anchor": 0, "without_reviewed_anchor": 0, "omitted_by_provider": len(CANDIDATES),
        })
        self.assertEqual(len(result["requested"]), len(CANDIDATES) + len(anchors(LOCALE)))
        self.assertTrue(all(row["state"] == "OMITTED_BY_PROVIDER" for row in result["requested"]))

    def test_rejects_crossed_request_locale_body_and_capture_pin(self):
        other_market_body = self.plan["requests"]["en-FR"]["body"]
        request = self.capture["request"]
        for capture in (
            self.capture | {"locale": "en-FR"},
            self.capture | {"locale": "en-TW"},
            self.capture | {"plan_sha256": "f" * 64},
            self.capture | {"request": request | {"body": other_market_body}},
            self.capture | {"request": request | {"body": request["body"] | {"keywords": request["body"]["keywords"][:-1]}}},
            self.capture | {"request": request | {"method": "GET"}},
            self.capture | {"changes_made": True},
        ):
            with self.subTest(variant=capture), self.assertRaises(ValueError):
                self.verify(capture=capture)
        with self.assertRaises(ValueError):
            self.verify(pin="not-a-digest")

    def test_rejects_seed_role_drift_missing_anchors_and_duplicate_terms(self):
        for case in ("changed role", "changed text", "nonliteral role", "duplicate normalized seed", "no country anchors"):
            with self.subTest(case=case), self.assertRaises(ValueError):
                plan = deepcopy(self.plan)
                local = plan["requests"]["en-FR"]
                rows = local["terms"]
                if case == "changed role":
                    rows[0]["role"] = "informational_candidate"
                elif case == "changed text":
                    rows[0]["seed"] += " altered"
                elif case == "nonliteral role":
                    rows[0]["role"] = "budget_authorized"
                elif case == "duplicate normalized seed":
                    rows[-1]["seed"] = rows[0]["seed"].upper()
                else:
                    local["terms"] = [row for row in rows if row["role"] != "reviewed_anchor"]
                sync_body(local, "en-FR")
                self.verify(plan=plan)

    def test_rejects_wrong_country_roster_count_and_crossed_targeting(self):
        for case in ("absent country", "excluded Taiwan", "duplicate locale label", "crossed country name",
                     "crossed target", "incorrect candidate count", "nonzero upload tally"):
            with self.subTest(case=case), self.assertRaises(ValueError):
                plan = deepcopy(self.plan)
                requests = plan["requests"]
                if case == "absent country":
                    requests.pop("en-AE")
                elif case == "excluded Taiwan":
                    requests["en-TW"] = requests.pop("en-AE")
                elif case == "duplicate locale label":
                    requests["EN-DE"] = requests["en-DE"]
                elif case == "crossed country name":
                    requests["en-FR"]["country_or_region"] = "Germany"
                elif case == "crossed target":
                    requests["en-FR"]["body"]["geoTargetConstants"] = ["geoTargetConstants/2276"]
                elif case == "incorrect candidate count":
                    plan["candidate_terms"] += 1
                else:
                    plan["ads_uploads"] = 1
                self.verify(plan=plan)

    def test_rejects_the_same_anchor_or_candidate_in_multiple_provider_groups(self):
        for seed in (AMBER, anchors(LOCALE)[0]):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                capture = deepcopy(self.capture)
                capture["response"]["results"][1]["closeVariants"].append(seed)
                self.verify(capture=capture)

    def test_cli_rejects_changed_original_bytes_under_the_pinned_digest(self):
        with TemporaryDirectory() as directory:
            plan_path = Path(directory) / "synthetic-plan.json"
            capture_path = Path(directory) / "synthetic-capture.json"
            plan_path.write_bytes(encode(self.plan))
            capture_path.write_bytes(encode(self.capture))
            arguments = ["planner_historical_readback", str(plan_path), digest(self.plan),
                         str(capture_path), digest(self.capture)]
            with patch("sys.argv", arguments), redirect_stdout(StringIO()) as output:
                replay.main()
            self.assertEqual(json.loads(output.getvalue())["candidate_membership_counts"]["joined_to_reviewed_anchor"], 2)
            capture_path.write_bytes(encode(self.capture) + b"\n")
            with patch("sys.argv", arguments), redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as error:
                with self.assertRaises(SystemExit) as failure:
                    replay.main()
            self.assertEqual(failure.exception.code, 2)
            self.assertIn("SHA-256", error.getvalue())
            self.assertEqual(output.getvalue(), "")
