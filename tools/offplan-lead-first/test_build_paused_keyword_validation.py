"""Check the held keyword validate-only request and replay using synthetic captures."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_paused_keyword_validation as preview
import test_check_paused_keyword_inventory as fixtures


OWNER = "customers/5730384686"
ENDPOINT = f"https://googleads.googleapis.com/v26/{OWNER}/adGroupCriteria:mutate"
VALIDATION_PIN = "f" * 64


class PausedKeywordValidationTests(TestCase):
    def setUp(self):
        self.inventory = fixtures.PausedKeywordInventoryTests()
        self.inventory.setUp()

    def build(self, *, scope=None, review=None, **overrides):
        inventory = self.inventory
        inputs = inventory.arguments | {"before": inventory.before, "before_sha256": fixtures.BEFORE_PIN}
        return preview.build(inventory.scope if scope is None else scope,
                             inventory.review if review is None else review, inventory.children,
                             **(inputs | overrides))

    def captured_validation(self, request, response):
        return {"schema": preview.SCHEMA, "source": preview.SOURCE, "account_id": self.inventory.scope["account_id"],
                "changes_made": False, "started_at_utc": "2026-11-30 07:09:00 UTC",
                "completed_at_utc": "2026-11-30 07:10:00 UTC", "request": deepcopy(request),
                "http_status": 200, "response": response}

    def assert_held_flags(self, output):
        for flag in ("apply_authorized", "provider_preview_verified", "activation_authorized"):
            self.assertIs(output[flag], False)
        self.assertEqual(output["provider_requests_executed"], 0)

    def test_emits_only_eighteen_reviewed_positive_paused_keywords_against_saved_groups(self):
        result = self.build()
        self.assertEqual(result["status"], "HELD_LOCAL_VALIDATE_ONLY")
        self.assertIs(result["provider_validation_capture_matched"], False)
        request = result["request"]
        self.assertEqual(set(request), {"method", "url", "body"})
        self.assertEqual((request["method"], request["url"]), ("POST", ENDPOINT))
        body = request["body"]
        self.assertEqual(set(body), {"validateOnly", "partialFailure", "operations"})
        self.assertIs(body["validateOnly"], True)
        self.assertIs(body["partialFailure"], False)
        self.assertEqual(len(body["operations"]), 18)
        self.assertCountEqual(body["operations"], [
            {"create": {"adGroup": f"{OWNER}/adGroups/{row['ad_group_id']}", "status": "PAUSED", "negative": False,
                        "keyword": {"text": row["keyword"], "matchType": row["match_type"]}}}
            for row in self.inventory.expected
        ])
        for operation in body["operations"]:
            self.assertIs(operation["create"]["negative"], False)
        self.assert_held_flags(result)

    def test_holds_null_ids_and_duplicated_or_crossed_pinned_review(self):
        original = self.inventory
        scope = deepcopy(original.scope)
        for group in scope["groups"]:
            group["ad_group_id"] = None
        with self.assertRaises(ValueError):
            self.build(scope=scope)
        for case in ("duplicate term", "different match type", "crossed country slot", "admitted review"):
            review = deepcopy(original.review)
            slot = review["group_slots"]["en-DE"]
            terms = slot["purchase_intent_terms"]
            with self.subTest(case=case), self.assertRaises(ValueError):
                if case == "duplicate term":
                    terms[1]["keyword"] = terms[0]["keyword"]
                elif case == "different match type":
                    terms[0]["placements"][0]["match"] = "BROAD"
                elif case == "crossed country slot":
                    slot["path"] = review["group_slots"]["en-FR"]["path"]
                else:
                    review["counts"]["keyword_admissions"] = 1
                self.build(review=review)
        literal = original.review["group_slots"]["en-DE"]["purchase_intent_terms"][0]["keyword"]
        for label, invalid_text in (
            ("Editor Exact syntax", f"[{literal}]"),
            ("Editor Phrase syntax", f'"{literal}"'),
            ("over 80 characters", "x" * 81),
            ("over 10 words", " ".join(["term"] * 11)),
        ):
            with self.subTest(case=label), self.assertRaises(ValueError):
                review = deepcopy(original.review)
                review["group_slots"]["en-DE"]["purchase_intent_terms"][0]["keyword"] = invalid_text
                self.build(review=review)

    def test_mutate_descriptor_requires_original_complete_empty_snapshot(self):
        original = self.inventory
        incomplete = deepcopy(original.before)
        incomplete["pages"][0]["response"]["nextPageToken"] = "missing-page"
        wrong_scope = deepcopy(original.before)
        wrong_scope["pages"][0]["request"]["body"]["query"] += " AND ad_group_criterion.status = 'PAUSED'"
        nonempty = deepcopy(original.before)
        removed = deepcopy(original.rows[0])
        removed["adGroupCriterion"]["status"] = "REMOVED"
        nonempty["pages"][0]["response"].update(totalResultsCount="1", results=[removed])
        old = original.before | {"started_at_utc": "2026-11-30 07:02:59 UTC"}
        for request in ({"before": None, "before_sha256": None}, {"before_sha256": "not-a-digest"},
                        {"before": incomplete}, {"before": wrong_scope}, {"before": nonempty}, {"before": old}):
            with self.subTest(request=request), self.assertRaises(ValueError):
                self.build(**request)

    def test_matches_both_native_empty_response_shapes_without_changing_release_authority(self):
        request = self.build()["request"]
        for response in ({}, {"results": []}):
            with self.subTest(response=response):
                result = self.build(validation=self.captured_validation(request, response), validation_sha256=VALIDATION_PIN)
                self.assertEqual(result["status"], "MATCHED_VALIDATE_ONLY_RESPONSE")
                self.assertIs(result["provider_validation_capture_matched"], True)
                self.assertEqual(result["request"], request)
                self.assert_held_flags(result)

    def test_validation_rejects_mismatched_typed_request_scope_and_literal(self):
        request = self.build()["request"]
        for case in ("validateOnly integer", "partialFailure integer", "negative integer", "excluded negatives",
                     "different text", "different match", "different group", "different order"):
            capture = self.captured_validation(request, {})
            body = capture["request"]["body"]
            keyword = body["operations"][0]["create"]
            with self.subTest(case=case), self.assertRaises(ValueError):
                if case == "validateOnly integer":
                    body["validateOnly"] = 1
                elif case == "partialFailure integer":
                    body["partialFailure"] = 0
                elif case == "negative integer":
                    keyword["negative"] = 0
                elif case == "excluded negatives":
                    keyword["negative"] = True
                elif case == "different text":
                    keyword["keyword"]["text"] = keyword["keyword"]["text"][:-1] + "9"
                elif case == "different match":
                    keyword["keyword"]["matchType"] = "BROAD"
                elif case == "different group":
                    keyword["adGroup"] = f"{OWNER}/adGroups/204397706314"
                else:
                    body["operations"].reverse()
                self.build(validation=capture, validation_sha256=VALIDATION_PIN)

    def test_validation_refuses_wrong_capture_envelope_provider_errors_and_prebaseline_response(self):
        capture = self.captured_validation(self.build()["request"], {})
        for field, value in (
            ("source", "AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_VALIDATE_ONLY"),
            ("started_at_utc", self.inventory.before["completed_at_utc"]),
            ("completed_at_utc", "2026-11-30 07:16:00 UTC"),
            ("http_status", 200.0), ("http_status", 400),
            ("response", {"results": [{"resourceName": f"{OWNER}/adGroupCriteria/1~2"}]}),
            ("response", {"partialFailureError": {}}), ("response", {"results": None}),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.build(validation=capture | {field: value}, validation_sha256=VALIDATION_PIN)

    def test_cli_matches_validation_and_rejects_altered_bytes_under_original_keyword_review_pin(self):
        inventory = self.inventory
        records = {"scope": inventory.scope, "review": inventory.review, "before": inventory.before,
                   "validation": self.captured_validation(self.build()["request"], {}), **inventory.children}
        with TemporaryDirectory() as directory, patch.object(preview, "datetime") as clock:
            clock.now.return_value = fixtures.NOW
            pins = {}
            for name, record in records.items():
                path = Path(directory) / (name + ".json")
                raw = json.dumps(record, ensure_ascii=False).encode("utf-8")
                path.write_bytes(raw)
                pins[name] = [str(path), sha256(raw).hexdigest()]
            args = ["keywords", "--scope", *pins["scope"], "--purchase-review", *pins["review"],
                    "--before", *pins["before"], "--validation", *pins["validation"], "--not-before", fixtures.WINDOW_START]
            for market in inventory.children:
                args += ["--children", market, *pins[market]]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "MATCHED_VALIDATE_ONLY_RESPONSE")

            review = deepcopy(inventory.review)
            review["group_slots"]["en-DE"]["purchase_intent_terms"][0]["keyword"] = "synthetic altered purchase literal"
            Path(pins["review"][0]).write_bytes(json.dumps(review, ensure_ascii=False).encode("utf-8"))
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "HOLD")
            self.assertIn("SHA-256 mismatch", result["reason"])
            self.assertNotIn("request", result)
