"""Check current readbacks of inherited negatives for selected off-plan groups."""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from unittest import TestCase
from unittest.mock import patch

from release_review_negatives import DOCUMENT, SCHEMA, SOURCE, review_negative_match, verify_effective_negatives


ACCOUNT = "573-038-4686"
CAMPAIGN_A, CAMPAIGN_B, OTHER_CAMPAIGN = "99000000001", "99000000002", "99000000003"
VILLAS, APARTMENTS, TOWNHOUSES, OTHER_GROUP = (
    "99000000010", "99000000011", "99000000012", "99000000013",
)
SHARED, OTHER_SHARED = "99000000020", "99000000021"
FIRST_NEGATIVE = "99000000030"
START = datetime(2026, 12, 2, 19, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 2, 19, 5, tzinfo=timezone.utc)


def pin(document):
    return hashlib.sha256(json.dumps(document, sort_keys=True).encode("utf-8")).hexdigest()


def view(rows=None):
    rows = {} if rows is None else rows
    return {"total": len(rows), "other_filters": [], "rows": rows}


def negative(text, match_type):
    return view({FIRST_NEGATIVE: {"text": text, "match_type": match_type}})


def positive(campaign, *texts):
    return {
        "campaign_id": campaign,
        "criteria": {
            str(99000000040 + index): {"text": text, "match_type": "EXACT", "status": "Paused"}
            for index, text in enumerate(texts)
        },
    }


class EffectiveNegativesTests(TestCase):
    def setUp(self):
        keyword_review = {
            "account_id": ACCOUNT,
            "groups": {
                VILLAS: positive(CAMPAIGN_A, "buy dubai villa", "dubai villa payment plan"),
                APARTMENTS: positive(CAMPAIGN_A, "buy dubai apartment"),
                TOWNHOUSES: positive(CAMPAIGN_B, "buy dubai townhouse"),
            },
        }
        url_capture = {"completed_at_utc": "2026-12-02 19:02:00 UTC"}
        self.pins = {
            "ads_scope": "a" * 64,
            "ads_keyword_review": pin(keyword_review),
            "ads_url_options_capture": pin(url_capture),
        }
        self.evidence = {
            "schema": SCHEMA,
            "source": SOURCE,
            "account_id": ACCOUNT,
            "scope_sha256": self.pins["ads_scope"],
            "keyword_review_sha256": self.pins["ads_keyword_review"],
            "keyword_url_capture_sha256": self.pins["ads_url_options_capture"],
            "observed_at_utc": "2026-12-02 19:03:00 UTC",
            "changes_made": False,
            "account": negative("real estate jobs", "PHRASE"),
            "campaigns": {
                CAMPAIGN_A: negative("apartment rental", "BROAD"),
                CAMPAIGN_B: negative("buy dubai villa", "EXACT"),
            },
            "ad_groups": {
                VILLAS: negative("buy dubai apartment", "EXACT"),
                APARTMENTS: view(),
                TOWNHOUSES: view(),
            },
            "shared_lists": view({
                SHARED: {"attachment_total": 2, "campaign_ids": [CAMPAIGN_A, OTHER_CAMPAIGN],
                         "criteria": negative("buy dubai townhouse", "EXACT")},
                OTHER_SHARED: {"attachment_total": 1, "campaign_ids": [OTHER_CAMPAIGN], "criteria": None},
            }),
        }
        self.documents = {
            DOCUMENT: self.evidence,
            "ads_keyword_review": keyword_review,
            "ads_url_options_capture": url_capture,
        }

    def verify(self, documents=None, pins=None):
        documents = self.documents if documents is None else documents
        if pins is None:
            pins = {**self.pins, DOCUMENT: pin(documents[DOCUMENT])}
        return verify_effective_negatives(documents, pins, not_before=START, now=NOW)

    def test_counts_only_effective_negative_keyword_pairs(self):
        result = self.verify()
        self.assertEqual(result["comparisons"], 13)
        self.assertEqual(result["selected_groups"], 3)
        self.assertIs(result["launch_authorized"], False)

    def test_exact_duplicate_pair_reuses_only_within_one_verified_invocation(self):
        review = self.documents["ads_keyword_review"]
        rows = review["groups"][VILLAS]["criteria"]
        rows["99000000046"] = {**next(iter(rows.values())), "match_type": "PHRASE"}
        self.pins["ads_keyword_review"] = pin(review)
        self.evidence["keyword_review_sha256"] = self.pins["ads_keyword_review"]
        with patch("release_review_negatives.review_negative_match", wraps=review_negative_match) as matcher:
            self.assertEqual(self.verify()["comparisons"], 17)
            self.assertEqual(matcher.call_count, 13)
            self.assertEqual(self.verify()["comparisons"], 17)
            self.assertEqual(matcher.call_count, 26)

    def test_conflicts_hold_at_each_applicable_layer(self):
        cases = (
            (("account",), negative("dubai villa", "PHRASE")),
            (("campaigns", CAMPAIGN_A), negative("apartment dubai", "BROAD")),
            (("ad_groups", APARTMENTS), negative("buy dubai apartment", "EXACT")),
            (("shared_lists", "rows", SHARED, "criteria"), negative("buy dubai villa", "EXACT")),
            (("shared_lists", "rows", SHARED, "campaign_ids"), [CAMPAIGN_A, CAMPAIGN_B]),
        )
        for path, replacement in cases:
            with self.subTest(path=path):
                documents = deepcopy(self.documents)
                target = documents[DOCUMENT]
                for component in path[:-1]:
                    target = target[component]
                target[path[-1]] = replacement
                with self.assertRaises(ValueError):
                    self.verify(documents)

    def test_holds_unsegmented_han_that_the_lexical_matcher_cannot_assess(self):
        review = self.documents["ads_keyword_review"]
        review["groups"][TOWNHOUSES] = positive(CAMPAIGN_B, "杜拜公寓")
        self.pins["ads_keyword_review"] = pin(review)
        self.evidence["keyword_review_sha256"] = self.pins["ads_keyword_review"]
        self.evidence["ad_groups"][TOWNHOUSES] = negative("杜拜", "PHRASE")
        with self.assertRaises(ValueError):
            self.verify()

    def test_provider_syntax_holds_each_effective_scope_without_echoing_text(self):
        literal = "site:syntax-fixture.invalid villa"
        cases = (
            ("account",),
            ("campaigns", CAMPAIGN_A),
            ("ad_groups", APARTMENTS),
            ("shared_lists", "rows", SHARED, "criteria"),
        )
        for path in cases:
            with self.subTest(path=path):
                documents = deepcopy(self.documents)
                target = documents[DOCUMENT]
                for component in path[:-1]:
                    target = target[component]
                target[path[-1]] = negative(literal, "EXACT")
                with self.assertRaisesRegex(ValueError, "provider syntax") as error:
                    self.verify(documents)
                self.assertNotIn("syntax-fixture.invalid", str(error.exception))
                self.assertNotIn("buy dubai", str(error.exception))

    def test_provider_syntax_in_a_reviewed_positive_holds_without_echoing_text(self):
        query = "buy dubai townhouse OR syntax-fixture"
        review = self.documents["ads_keyword_review"]
        review["groups"][TOWNHOUSES] = positive(CAMPAIGN_B, query)
        self.pins["ads_keyword_review"] = pin(review)
        self.evidence["keyword_review_sha256"] = self.pins["ads_keyword_review"]
        with self.assertRaisesRegex(ValueError, "provider syntax") as error:
            self.verify()
        self.assertNotIn("syntax-fixture", str(error.exception))
        self.assertNotIn("real estate jobs", str(error.exception))

    def test_provider_syntax_shared_list_holds_only_after_a_selected_attachment(self):
        shared = self.evidence["shared_lists"]["rows"][OTHER_SHARED]
        self.assertEqual(shared["campaign_ids"], [OTHER_CAMPAIGN])
        self.assertIsNone(shared["criteria"])
        self.assertEqual(self.verify()["comparisons"], 13)

        shared["campaign_ids"].append(CAMPAIGN_B)
        shared["attachment_total"] += 1
        shared["criteria"] = negative("townhouse -rental", "PHRASE")
        with self.assertRaisesRegex(ValueError, "provider syntax"):
            self.verify()

    def test_rejects_invalid_view_totals_and_filters(self):
        for field, value in (("total", 2), ("total", True), ("other_filters", ["exact only"])):
            with self.subTest(field=field, value=value):
                documents = deepcopy(self.documents)
                documents[DOCUMENT]["account"][field] = value
                with self.assertRaises(ValueError):
                    self.verify(documents)

    def test_requires_exact_selected_campaign_and_group_coverage(self):
        for collection, key in (("campaigns", CAMPAIGN_B), ("ad_groups", APARTMENTS)):
            with self.subTest(missing=key):
                documents = deepcopy(self.documents)
                del documents[DOCUMENT][collection][key]
                with self.assertRaises(ValueError):
                    self.verify(documents)
        self.evidence["ad_groups"][OTHER_GROUP] = view()
        with self.assertRaises(ValueError):
            self.verify()

    def test_requires_complete_shared_list_and_attachment_views(self):
        self.evidence["shared_lists"]["total"] += 1
        with self.assertRaises(ValueError):
            self.verify()
        self.evidence["shared_lists"]["total"] -= 1
        for field, value in (("attachment_total", 3), ("campaign_ids", [CAMPAIGN_A, CAMPAIGN_A]),
                             ("criteria", None)):
            with self.subTest(field=field):
                documents = deepcopy(self.documents)
                documents[DOCUMENT]["shared_lists"]["rows"][SHARED][field] = value
                with self.assertRaises(ValueError):
                    self.verify(documents)

    def test_requires_current_observation_at_or_after_url_capture(self):
        for stamp in ("2026-12-02 18:59:59 UTC", "2026-12-02 19:01:59 UTC", "2026-12-02 19:05:01 UTC"):
            with self.subTest(stamp=stamp):
                self.evidence["observed_at_utc"] = stamp
                with self.assertRaises(ValueError):
                    self.verify()
        self.evidence["observed_at_utc"] = self.documents["ads_url_options_capture"]["completed_at_utc"]
        self.assertEqual(self.verify()["selected_groups"], 3)

    def test_requires_read_only_evidence_bound_to_the_exact_inputs(self):
        cases = (
            ("account_id", "111-111-1111"), ("changes_made", True), ("source", "UNTRUSTED"),
            ("scope_sha256", "b" * 64), ("keyword_review_sha256", "b" * 64),
            ("keyword_url_capture_sha256", "b" * 64),
        )
        for field, value in cases:
            with self.subTest(field=field):
                documents = deepcopy(self.documents)
                documents[DOCUMENT][field] = value
                with self.assertRaises(ValueError):
                    self.verify(documents)
