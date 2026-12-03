"""Check exact paused purchase placements with synthetic terms and evidence."""

import csv
from copy import deepcopy
from io import StringIO
from unittest import TestCase, main
import unicodedata

from check_native_paused_children import HEADERS
from purchase_keyword_review import ACCOUNT, SCHEMA, verify_reviewed_keywords


REVIEW_PIN = "a" * 64
MARKETS = {"DE": "planner_europe", "FR": "planner_europe", "IN": "planner_india"}
MATCH_TYPES = {"EXACT": "Exact match", "PHRASE": "Phrase match"}
HOLD_FLAGS = ("apply_authorized", "launch_authorized", "preview_verified", "provider_upload_artifact",
              "publication_authorized_by_artifact")


def fixture():
    groups, slots, records = {}, {}, []
    for market_number, (country, planner) in enumerate(MARKETS.items(), 1):
        locale = f"en-{country}"
        group_id = str(990000000100 + market_number)
        group = {"country": country, "locale": locale, "campaign_id": str(990000000200 + market_number),
                 "ad_group_name": f"Dubai Off-Plan Buyers | {locale}", "ad_group_id": group_id}
        groups[group_id] = group
        terms = []
        slots[locale] = group | {"ad_group_id": None, "path": f"/off-plan-dubai-{locale.lower()}/", "status": "HOLD",
                                 "observed_draft_page_id": None, "public_http_at_saved_observation": 404,
                                 "wordpress_status": "SYNTHETIC", "purchase_intent_terms": terms}
        for term_number in range(1, 4):
            literal = f"synthetic caf\u00e9 keyword {country} {term_number}"
            placements = []
            for match_number, (match, provider_match) in enumerate(MATCH_TYPES.items(), 1):
                placements.append({"match": match, "line": market_number * 100 + term_number * 10 + match_number})
                records.append({"Action": "Add", "Keyword status": "Paused", "Customer ID": ACCOUNT,
                                "Ad group ID": group_id, "Keyword": literal, "Match Type": provider_match})
            terms.append({"keyword": literal, "planner_source": planner, "status": "HOLD",
                          "average_monthly_estimate": 0, "placements": placements})
    slots["de-DE"] = {"purchase_intent_terms": []}
    review = {"schema": SCHEMA, "account_id": ACCOUNT, "status": "HOLD", **dict.fromkeys(HOLD_FLAGS, False),
              "group_slots": slots,
              "counts": {"groups_with_purchase_terms": 3, "market_locale_terms": 9, "held_placements": 18,
                         "keyword_admissions": 0, "accepted_destinations": 0, "proposed_groups": 4},
              "sources": {name: {"path": "synthetic/" + name + ".csv", "sha256": "b" * 64}
                          for name in set(MARKETS.values())}}
    csv_text = StringIO(newline="")
    writer = csv.DictWriter(csv_text, HEADERS["keywords"])
    writer.writeheader()
    writer.writerows(records)
    csv_text.seek(0)
    return list(csv.DictReader(csv_text)), groups, review


class PurchaseKeywordReviewTests(TestCase):
    def setUp(self):
        self.rows, self.groups, self.review = fixture()

    def test_all_eighteen_exact_placements_match_the_nine_reviewed_terms(self):
        result = verify_reviewed_keywords(self.rows[::-1], self.groups, self.review, REVIEW_PIN.upper())
        self.assertEqual(result, {"keyword_review_verified": True, "keyword_review_sha256": REVIEW_PIN,
                                  "reviewed_keyword_placements": 18})

    def test_rejects_wrong_review_pins_and_missing_held_authority(self):
        with self.assertRaises(ValueError):
            verify_reviewed_keywords(self.rows, self.groups, self.review, "not-a-digest")
        changes = [("schema", "synthetic.wrong-schema"), ("account_id", "000-000-0000"), ("status", "APPROVED")]
        changes += [(flag, value) for flag in HOLD_FLAGS for value in (True, 0)]
        for field, value in changes:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, self.groups, self.review | {field: value}, REVIEW_PIN)

    def test_rejects_admissions_or_other_wrong_review_counts(self):
        for field, value in (("groups_with_purchase_terms", 4), ("market_locale_terms", 8), ("held_placements", 17),
                             ("keyword_admissions", 1), ("accepted_destinations", 1),
                             ("groups_with_purchase_terms", 3.0), ("held_placements", 18.0),
                             ("keyword_admissions", False), ("accepted_destinations", False)):
            counts = self.review["counts"] | {field: value}
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, self.groups, self.review | {"counts": counts}, REVIEW_PIN)

    def test_review_must_match_the_saved_group_and_exact_locale_route(self):
        first_id = next(iter(self.groups))
        group_changes = {"ad_group_id": "990000000099", "ad_group_name": "synthetic different group", "campaign_id": "990000000298",
                         "country": "FR", "locale": "de-DE"}
        for field, value in group_changes.items():
            groups = self.groups | {first_id: self.groups[first_id] | {field: value}}
            with self.subTest(group_field=field), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, groups, self.review, REVIEW_PIN)
        for field, value in (("path", "/off-plan-dubai-de-de/"), ("status", "APPROVED"), ("ad_group_id", first_id)):
            slots = self.review["group_slots"]
            altered = slots | {"en-DE": slots["en-DE"] | {field: value}}
            with self.subTest(review_field=field), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, self.groups, self.review | {"group_slots": altered}, REVIEW_PIN)
        with self.assertRaises(ValueError):
            verify_reviewed_keywords(self.rows, {k: v for k, v in self.groups.items() if k != first_id}, self.review, REVIEW_PIN)

    def test_planner_labels_and_both_reviewed_match_types_are_market_specific(self):
        for locale, wrong in (("en-DE", "planner_india"), ("en-FR", "planner_india"), ("en-IN", "planner_europe")):
            review = deepcopy(self.review)
            review["group_slots"][locale]["purchase_intent_terms"][0]["planner_source"] = wrong
            with self.subTest(locale=locale), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, self.groups, review, REVIEW_PIN)
        for mutation in ("missing-match", "duplicated-match", "unheld-term", "unreviewed-locale"):
            review = deepcopy(self.review)
            term = review["group_slots"]["en-DE"]["purchase_intent_terms"][0]
            if mutation == "missing-match":
                term["placements"].pop()
            elif mutation == "duplicated-match":
                term["placements"][1]["match"] = "EXACT"
            elif mutation == "unheld-term":
                term["status"] = "APPROVED"
            else:
                review["group_slots"]["de-DE"]["purchase_intent_terms"].append(term)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                verify_reviewed_keywords(self.rows, self.groups, review, REVIEW_PIN)

    def test_rows_cannot_change_group_market_literal_or_match_semantics(self):
        first = self.rows[0]
        second_group = self.rows[6]["Ad group ID"]
        literal = first["Keyword"]
        changes = [("Action", "Edit"), ("Keyword status", "Enabled"), ("Customer ID", "000-000-0000"),
                   ("Ad group ID", second_group), ("Ad group ID", "990000000098"), ("Match Type", "Broad match"),
                   ("Match Type", "Phrase match"), ("Keyword", literal.lower()), ("Keyword", literal.replace(" ", "  ", 1)),
                   ("Keyword", unicodedata.normalize("NFD", literal)), ("Keyword", literal + " ")]
        for field, value in changes:
            changed = [first | {field: value}, *self.rows[1:]]
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                verify_reviewed_keywords(changed, self.groups, self.review, REVIEW_PIN)

    def test_missing_duplicate_and_extra_rows_hold_the_batch(self):
        for rows in (self.rows[:-1], [self.rows[0], *self.rows[:-1]], [*self.rows, self.rows[0]],
                     [*self.rows, self.rows[0] | {"Keyword": "synthetic extra keyword"}]):
            with self.subTest(row_count=len(rows)), self.assertRaises(ValueError):
                verify_reviewed_keywords(rows, self.groups, self.review, REVIEW_PIN)


if __name__ == "__main__":
    main()
