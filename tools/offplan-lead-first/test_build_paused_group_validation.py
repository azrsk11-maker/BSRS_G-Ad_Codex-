"""Exercise the held v26 AdGroup request and replay with synthetic captures only."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_paused_group_validation as preview
import test_check_paused_group_type_readback as group_fixtures
import test_native_paused_child_apply as csv_fixtures


OWNER = "customers/5730384686"
ENDPOINT = f"https://googleads.googleapis.com/v26/{OWNER}/adGroups:mutate"
START = group_fixtures.START
NOW = group_fixtures.NOW
BEFORE_PIN = "c" * 64
VALIDATION_PIN = "d" * 64


class PausedGroupValidationTests(TestCase):
    def setUp(self):
        native = group_fixtures.PausedGroupTypeBridgeTest()
        native.setUp()
        self.native = native
        self.raw, self.scope, self.roster, self.before = native.raw, native.scope, native.roster, native.before

    def build(self, *, raw=None, scope=None, roster=None, **overrides):
        selected_csv = self.raw if raw is None else raw
        options = {
            "csv_sha256": sha256(selected_csv).hexdigest(),
            "scope_sha256": "a" * 64,
            "roster_sha256": "b" * 64,
            "not_before": START,
            "before": self.before,
            "before_sha256": BEFORE_PIN,
            "now": NOW,
        }
        return preview.build(selected_csv, self.scope if scope is None else scope,
                             self.roster if roster is None else roster, **(options | overrides))

    def validation_capture(self, request, response):
        return {
            "schema": preview.SCHEMA,
            "source": preview.SOURCE,
            "account_id": self.native.account,
            "changes_made": False,
            "started_at_utc": "2026-12-03 08:20:00 UTC",
            "completed_at_utc": "2026-12-03 08:21:00 UTC",
            "request": deepcopy(request),
            "http_status": 200,
            "response": response,
        }

    def assert_held_flags(self, output):
        for flag in ("apply_authorized", "provider_preview_verified", "activation_authorized"):
            self.assertIs(output[flag], False)

    def test_emits_only_exact_paused_standard_search_creates_under_the_four_reviewed_parents(self):
        result = self.build()
        self.assertEqual(result["status"], "HELD_LOCAL_VALIDATE_ONLY")
        request = result["request"]
        self.assertEqual(set(request), {"method", "url", "body"})
        self.assertEqual((request["method"], request["url"]), ("POST", ENDPOINT))
        body = request["body"]
        self.assertEqual(set(body), {"validateOnly", "partialFailure", "operations"})
        self.assertIs(body["validateOnly"], True)
        self.assertIs(body["partialFailure"], False)
        self.assertEqual(len(body["operations"]), 7)
        self.assertCountEqual(body["operations"], [
            {"create": {"campaign": f"{OWNER}/campaigns/{row['campaign_id']}", "name": row["ad_group_name"],
                        "status": "PAUSED", "type": "SEARCH_STANDARD"}}
            for row in self.scope["groups"]
        ])
        parents = {operation["create"]["campaign"] for operation in body["operations"]}
        self.assertEqual(parents, {f"{OWNER}/campaigns/{self.native.parents[country]}"
                                   for country in ("DE", "FR", "IN", "TW")})
        self.assert_held_flags(result)

    def test_requires_the_original_complete_empty_all_status_baseline(self):
        explicit = deepcopy(self.before)
        explicit["pages"][0]["response"].update(totalResultsCount="0", results=[])
        self.assertEqual(self.build(before=explicit)["request"], self.build()["request"])
        for options in ({"before": None, "before_sha256": None}, {"before_sha256": "invalid"},
                        {"before": {"status": "MATCHED_EMPTY_PAUSED_GROUP_TYPE_BASELINE"}}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.build(**options)
        for case in ("missing mask", "nonterminal", "filtered status", "wrong total", "removed group"):
            candidate = deepcopy(self.before)
            page = candidate["pages"][0]
            with self.subTest(case=case), self.assertRaises(ValueError):
                if case == "missing mask":
                    del page["response"]["fieldMask"]
                elif case == "nonterminal":
                    page["response"]["nextPageToken"] = "unavailable"
                elif case == "filtered status":
                    page["request"]["body"]["query"] = page["request"]["body"]["query"].replace(
                        "'ENABLED', 'PAUSED', 'REMOVED'", "'PAUSED'")
                elif case == "wrong total":
                    page["response"].update(totalResultsCount="1", results=[])
                else:
                    row = self.native.row(self.native.expected[0])
                    row["adGroup"]["status"] = "REMOVED"
                    page["response"].update(totalResultsCount="1", results=[row])
                self.build(before=candidate)

    def test_refuses_csv_drift_saved_ids_and_protected_uae_scope(self):
        for old, new in (
            (b"Synthetic off-plan en-DE", b"Synthetic off-plan en-XX"),
            (b",Paused", b",Enabled"),
            (b"573-038-4686", b"111-222-3333"),
            (b"Add,", b"Edit,"),
        ):
            changed = self.raw.replace(old, new, 1)
            self.assertNotEqual(changed, self.raw)
            with self.subTest(field=old), self.assertRaises(ValueError):
                self.build(raw=changed)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.build(csv_sha256="0" * 64)

        fixture = csv_fixtures.PausedGroupCreationDeltaTest()
        fixture.setUp()
        for field, value in (
            ("ad_group_id", "990000002001"),
            ("campaign_id", self.native.parents["AE"]),
        ):
            with self.subTest(scope_field=field), self.assertRaises(ValueError):
                changed = deepcopy(self.scope)
                changed["groups"][0][field] = value
                self.build(raw=fixture.group_csv(changed), scope=changed)

    def test_refuses_nonpaused_parent_incomplete_roster_and_stale_or_inverted_window(self):
        invalid_rosters = [
            self.roster | {"captured_at_utc": "2026-12-02 08:16:59 UTC"},
            self.roster | {"campaigns": self.roster["campaigns"][:-1]},
        ]
        for country in ("DE", "AE"):
            wrong = deepcopy(self.roster)
            selected = next(row for row in wrong["campaigns"] if row["campaign_id"] == self.native.parents[country])
            removed = next(row for row in wrong["campaigns"] if row["campaign_state"] == "Removed")
            selected["campaign_state"], removed["campaign_state"] = "Removed", "Paused"
            invalid_rosters.append(wrong)
        for index, wrong in enumerate(invalid_rosters):
            with self.subTest(roster=index), self.assertRaises(ValueError):
                self.build(roster=wrong)

        for field, time in (
            ("started_at_utc", "2026-12-03 08:16:55 UTC"),
            ("completed_at_utc", "2026-12-03 08:16:59 UTC"),
            ("completed_at_utc", "2026-12-03 08:26:00 UTC"),
        ):
            with self.subTest(field=field, time=time), self.assertRaises(ValueError):
                self.build(before=self.before | {field: time})

    def test_validates_empty_responses_and_preserves_all_action_holds(self):
        request = self.build()["request"]
        for response in ({}, {"results": []}):
            with self.subTest(response=response):
                capture = self.validation_capture(request, response)
                output = self.build(validation=capture, validation_sha256=VALIDATION_PIN)
                self.assertEqual(output["status"], "MATCHED_VALIDATE_ONLY_RESPONSE")
                self.assertIs(output["provider_validation_capture_matched"], True)
                self.assert_held_flags(output)

    def test_validation_capture_requires_exact_typed_request(self):
        request = self.build()["request"]
        for case in ("numeric validateOnly", "false validateOnly", "numeric partialFailure", "true partialFailure",
                     "different operation order", "extra operation", "changed type", "different account", "additional key"):
            captured = self.validation_capture(request, {})
            body = captured["request"]["body"]
            with self.subTest(case=case), self.assertRaises(ValueError):
                if case == "numeric validateOnly":
                    body["validateOnly"] = 1
                elif case == "false validateOnly":
                    body["validateOnly"] = False
                elif case == "numeric partialFailure":
                    body["partialFailure"] = 0
                elif case == "true partialFailure":
                    body["partialFailure"] = True
                elif case == "different operation order":
                    body["operations"].reverse()
                elif case == "extra operation":
                    body["operations"].append(body["operations"][0])
                elif case == "changed type":
                    body["operations"][0]["create"]["type"] = "SEARCH_DYNAMIC_ADS"
                elif case == "different account":
                    captured["request"]["url"] = ENDPOINT.replace("5730384686", "1112223333")
                else:
                    body["responseContentType"] = "RESOURCE_NAME_ONLY"
                self.build(validation=captured, validation_sha256=VALIDATION_PIN)

    def test_validation_capture_rejects_provider_results_errors_and_bad_chronology(self):
        capture = self.validation_capture(self.build()["request"], {})
        for field, value in (
            ("response", {"results": [{"resourceName": f"{OWNER}/adGroups/990000002001"}]}),
            ("response", {"results": None}),
            ("response", {"partialFailureError": {}}),
            ("response", {"error": {"code": 400}}),
            ("response", []),
            ("account_id", "111-222-3333"),
            ("source", "UNBOUND_SOURCE"),
            ("changes_made", 0),
            ("changes_made", True),
            ("http_status", 400),
            ("http_status", 200.0),
            ("started_at_utc", self.before["completed_at_utc"]),
            ("started_at_utc", "2026-12-03 08:17:59 UTC"),
            ("completed_at_utc", "2026-12-03 08:19:59 UTC"),
            ("completed_at_utc", "2026-12-03 08:26:00 UTC"),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.build(validation=capture | {field: value}, validation_sha256=VALIDATION_PIN)
        for pin in (None, "not-a-hash"):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                self.build(validation=capture, validation_sha256=pin)

    def test_cli_checks_original_capture_bytes_and_holds_without_emitting_a_request(self):
        records = {"scope": self.scope, "roster": self.roster, "before": self.before,
                   "validation": self.validation_capture(self.build()["request"], {})}
        documents = {"csv": self.raw} | {key: json.dumps(value).encode("utf-8") for key, value in records.items()}
        with TemporaryDirectory() as directory, patch.object(preview, "datetime") as clock:
            clock.now.return_value = NOW
            pins = {}
            for name, data in documents.items():
                path = Path(directory) / name
                path.write_bytes(data)
                pins[name] = [str(path), sha256(data).hexdigest()]
            args = ["groups", "--csv", *pins["csv"], "--scope", *pins["scope"],
                    "--campaign-roster", *pins["roster"], "--before", *pins["before"], "--not-before", START]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "HELD_LOCAL_VALIDATE_ONLY")
            args += ["--validation", *pins["validation"]]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "MATCHED_VALIDATE_ONLY_RESPONSE")
            for document in ("before", "validation"):
                path = Path(pins[document][0])
                with self.subTest(document=document):
                    path.write_bytes(documents[document] + b"\n")
                    try:
                        with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                            self.assertEqual(preview.main(), 1)
                        result = json.loads(output.getvalue())
                        self.assertEqual(result["status"], "HOLD")
                        self.assertNotIn("request", result)
                    finally:
                        path.write_bytes(documents[document])
