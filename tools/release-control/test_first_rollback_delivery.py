"""Exercise the first rollback delivery checks with fictional receipt identities."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from first_rollback_delivery import compare_sources


def fixture():
    request_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    receipt = {"lead_id": "BSRE-bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
               "event_id": "evt_cccccccc-cccc-4ccc-8ccc-cccccccccccc",
               "accepted_at_utc": "2026-12-04T06:00:00.812Z"}
    return {"schema": "bsre-first-rollback-delivery-v1", "observed_at_utc": "2026-12-04T06:10:00Z",
            "capture": {"request_id": request_id, "state": "STAGED", "delivery_pending": 1,
                        "lead_id": "", "event_id": ""},
            "lead_sheet": [{"request_id": request_id} | receipt],
            "marketing_inbox": [{"message_ref": "mock-message-1", "observed_at_utc": "2026-12-04T06:05:00Z"} | receipt]}


class FirstRollbackDeliveryTest(unittest.TestCase):
    def test_pending_capture_with_exact_delivery_does_not_print_ids_or_permit_reentry(self):
        snapshot = fixture()
        original = deepcopy(snapshot)
        actual = compare_sources(snapshot)
        self.assertEqual(actual["status"], "ONE_RECEIVER_AND_ONE_INBOX_RECEIPT_MATCH")
        self.assertEqual((actual["receiver_rows"], actual["inbox_observations"]), (1, 1))
        for key in ("wordpress_capture_linked", "source_custody_verified", "reentry_authorized", "release_authorized"):
            self.assertIs(actual[key], False)
        for identity in (snapshot["capture"]["request_id"], snapshot["lead_sheet"][0]["event_id"], "mock-message-1"):
            self.assertNotIn(identity, json.dumps(actual))
        self.assertEqual(snapshot, original)

    def test_missing_receiver_or_inbox_stays_held(self):
        for missing, status in (("lead_sheet", "RECEIVER_ROW_NOT_OBSERVED_HOLD"),
                                ("marketing_inbox", "RECEIVER_COMMITTED_INBOX_UNVERIFIED")):
            with self.subTest(missing=missing):
                snapshot = fixture()
                snapshot[missing] = []
                self.assertEqual(compare_sources(snapshot)["status"], status)

    def test_duplicate_projections_are_held_even_with_same_receipt(self):
        for source, status in (("lead_sheet", "MULTIPLE_RECEIVER_ROWS_HOLD"),
                               ("marketing_inbox", "MULTIPLE_INBOX_OBSERVATIONS_HOLD")):
            with self.subTest(source=source):
                snapshot = fixture()
                snapshot[source].append(deepcopy(snapshot[source][0]))
                self.assertEqual(compare_sources(snapshot)["status"], status)

    def test_message_must_match_all_three_literal_receipt_fields(self):
        for field, altered in (("lead_id", "BSRE-dddddddd-dddd-4ddd-8ddd-dddddddddddd"),
                               ("event_id", "evt_dddddddd-dddd-4ddd-8ddd-dddddddddddd"),
                               ("accepted_at_utc", "2026-12-04T06:00:00.813Z")):
            with self.subTest(field=field):
                snapshot = fixture()
                snapshot["marketing_inbox"][0][field] = altered
                self.assertEqual(compare_sources(snapshot)["status"], "INBOX_RECEIPT_MISMATCH_HOLD")

    def test_wrong_request_id_or_case_alias_is_rejected(self):
        for wrong in ("aaaaaaaa-aaaa-4aaa-8aaa-bbbbbbbbbbbb", "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA"):
            with self.subTest(wrong=wrong):
                snapshot = fixture()
                snapshot["lead_sheet"][0]["request_id"] = wrong
                with self.assertRaisesRegex(ValueError, "LEAD_SHEET_REQUEST_MISMATCH"):
                    compare_sources(snapshot)

    def test_unscoped_payload_and_wrong_capture_state_are_refused(self):
        snapshot = fixture()
        snapshot["lead_sheet"][0]["email"] = "synthetic@example.invalid"
        with self.assertRaisesRegex(ValueError, "INVALID_LEAD_SHEET_FIELDS"):
            compare_sources(snapshot)
        snapshot = fixture()
        snapshot["capture"]["delivery_pending"] = True
        with self.assertRaisesRegex(ValueError, "EXPECTED_UNLINKED_PENDING_CAPTURE"):
            compare_sources(snapshot)

    def test_bad_or_future_receipt_times_and_unbounded_input_are_refused(self):
        for value in ("2026-12-04T05:59:59.999Z", "2026-12-04T06:10:00.001Z", "2026-12-04T06:05:00+00:00"):
            with self.subTest(value=value):
                snapshot = fixture()
                snapshot["marketing_inbox"][0]["observed_at_utc"] = value
                with self.assertRaises(ValueError):
                    compare_sources(snapshot)
        snapshot = fixture()
        snapshot["marketing_inbox"] *= 33
        with self.assertRaisesRegex(ValueError, "INVALID_SOURCE_COUNT"):
            compare_sources(snapshot)

    def test_cli_pins_exact_bytes_and_reports_holds_without_exposing_ids(self):
        runner = Path(__file__).with_name("first_rollback_delivery.py")
        data = fixture()
        with TemporaryDirectory() as directory:
            snapshot = Path(directory) / "synthetic.json"
            snapshot.write_bytes(json.dumps(data).encode())
            pin = sha256(snapshot.read_bytes()).hexdigest()
            command = [sys.executable, "-B", str(runner), str(snapshot)]
            matched = subprocess.run(command + [pin], capture_output=True, check=False, text=True, timeout=10)
            self.assertEqual(matched.returncode, 0)
            self.assertNotIn(data["capture"]["request_id"], matched.stdout)
            data["marketing_inbox"].clear()
            snapshot.write_bytes(json.dumps(data).encode())
            held = subprocess.run(command + [sha256(snapshot.read_bytes()).hexdigest()], capture_output=True,
                                  check=False, text=True, timeout=10)
            self.assertEqual(held.returncode, 3)
            invalid = subprocess.run(command + [pin], capture_output=True, check=False, text=True, timeout=10)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, "")
            self.assertNotIn(data["capture"]["request_id"], invalid.stderr)


if __name__ == "__main__":
    unittest.main()
