"""The report composition and CLI tests use synthetic projections only."""

from hashlib import sha256
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import unittest

from daily_operations_report import REVIEW_SCHEMA, daily_operations_report


NOW = "2026-11-30T09:00:00Z"
AS_OF = "2026-11-30T07:00:00Z"
EXPIRES = "2026-11-30T12:00:00Z"


def case(key, at_utc, is_test=False):
    return {
        "case_key": key, "accepted_event_key": key + "-accepted",
        "accepted_at_utc": at_utc, "is_test": is_test,
    }


def contact(key, row, stage, channel, at_utc, source_kind="authorized_ledger"):
    return {
        "event_id": key, "case_key": row["case_key"], "stage": stage, "channel": channel,
        "source_kind": source_kind, "source_evidence_ref": key + "-evidence",
        "occurred_at_utc": at_utc, "recorded_at_utc": at_utc,
    }


def match(key, row, destination):
    return {
        "event_id": key, "case_key": row["case_key"], "accepted_event_key": row["accepted_event_key"],
        "destination": destination, "target_record_ref": key + "-record", "observed_at_utc": AS_OF,
        "source_kind": "authenticated_sheet_row" if destination == "private_lead_sheet" else "authenticated_mailbox_message",
    }


def issued_documents():
    a = case("synthetic-case-a", "2026-11-29T14:50:00Z")
    b = case("synthetic-case-b", "2026-11-29T12:00:00Z")
    test_case = case("synthetic-case-test", "2026-11-29T12:10:00Z", is_test=True)
    first_attempt = contact("attempt-a", a, "human_attempt", "phone", "2026-11-30T06:20:00Z")
    contacts = [
        first_attempt, dict(first_attempt),
        contact("phone-click-b", b, "phone_click", "phone", "2026-11-29T11:59:59Z", "browser_diagnostic"),
        contact("ack-b", b, "automated_ack", "email", "2026-11-29T12:00:01Z", "system_ack"),
        contact("inbound-b", b, "conversation_verified", "whatsapp", "2026-11-29T12:01:00Z"),
        contact("verified-test", test_case, "conversation_verified", "phone", "2026-11-29T12:11:00Z"),
    ]
    sheet = "private_lead_sheet"
    inbox = "marketing_inbox"
    delivery = [
        match("sheet-a", a, sheet), match("mail-a", a, inbox),
        match("sheet-b-one", b, sheet), match("sheet-b-two", b, sheet),
        match("sheet-test", test_case, sheet), match("mail-test", test_case, inbox),
    ]
    return {"intake": [a, dict(a), b, test_case], "contacts": contacts, "delivery": delivery}


class DailyOperationsReportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.paths = {section: self.root / (section + ".json") for section in ("intake", "contacts", "delivery")}
        self.documents = issued_documents()
        self.review_path = self.root / "review.json"

    def write_inputs(self, *, scope="business", incomplete=()):
        source_refs = {}
        for section, path in self.paths.items():
            raw = json.dumps(self.documents[section]).encode("utf-8")
            path.write_bytes(raw)
            source_refs[section] = {
                "complete": section not in incomplete,
                "sha256": sha256(raw).hexdigest() if section not in incomplete else None,
            }
        review = {
            "schema": REVIEW_SCHEMA, "scope": scope, "approval_ref": "synthetic-approval",
            "source_ref": "synthetic-daily-export", "dubai_date": "2026-11-29",
            "evidence_as_of_utc": AS_OF, "reviewed_at_utc": "2026-11-30T08:00:00Z",
            "valid_until_utc": EXPIRES, "sources": source_refs,
        }
        raw_review = json.dumps(review).encode("utf-8")
        self.review_path.write_bytes(raw_review)
        return sha256(raw_review).hexdigest()

    def report(self, pin, now=NOW):
        return daily_operations_report(self.review_path, pin, now_utc=now, **self.paths)

    def test_reports_shared_receipt_identity_and_distinct_human_contact_outcomes(self):
        result = self.report(self.write_inputs())
        self.assertEqual(result["status"], "CALCULATED_OFFLINE_REVIEWED_EXTRACT")
        self.assertEqual(result["window"]["from_utc"], "2026-11-28T20:00:00Z")
        self.assertEqual(result["window"]["to_utc"], "2026-11-29T20:00:00Z")
        self.assertEqual(result["counts"]["intake"], {"accepted_enquiries": 2})
        contacts = result["counts"]["contacts"]
        self.assertEqual(contacts["verified_contact_case_count"], 1)
        self.assertEqual(contacts["verified_contact_cases_by_channel"], {"phone": 0, "whatsapp": 1, "email": 0})
        self.assertEqual(contacts["first_attempt_timing"]["peak_first_contact_sample_count"], 1)
        self.assertEqual(contacts["first_attempt_timing"]["peak_first_contact_max_seconds"], 1800)
        self.assertEqual(contacts["first_attempt_timing"]["missing_first_attempt_count"], 1)
        self.assertEqual(contacts["first_attempt_timing"]["late_first_attempt_count"], 1)
        delivery = result["counts"]["delivery"]
        self.assertEqual(delivery["both_complete_cases"], 1)
        self.assertEqual(delivery["delivery_exception_cases"], 1)
        self.assertEqual(delivery["destinations"]["private_lead_sheet"]["duplicate_cases"], 1)
        self.assertEqual(delivery["destinations"]["marketing_inbox"]["missing_cases"], 1)
        self.assertNotIn("synthetic-case-", json.dumps(result))

    def test_tampered_or_incomplete_optional_stream_preserves_approved_independent_counts(self):
        pin = self.write_inputs(incomplete={"delivery"})
        self.paths["delivery"].write_bytes(b"not parsed")
        self.paths["contacts"].write_bytes(b"[]")
        result = self.report(pin)
        self.assertEqual(result["status"], "PARTIAL_REVIEWED_EXTRACT")
        self.assertEqual(result["counts"], {"intake": {"accepted_enquiries": 2}, "contacts": None, "delivery": None})
        self.assertEqual(result["holds"], {"contacts": "SOURCE_BYTES_OR_EVIDENCE_INVALID",
                                           "delivery": "COMPLETE_REVIEWED_SOURCE_REQUIRED"})

    def test_stale_or_unapproved_review_holds_every_section(self):
        pin = self.write_inputs()
        for result in (self.report(pin, EXPIRES), self.report("f" * 64)):
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["holds"], {"review": "CURRENT_APPROVED_DAILY_REVIEW_REQUIRED"})
            self.assertEqual(list(result["counts"].values()), [None, None, None])

    def test_duplicate_receipt_across_cases_and_off_day_receipt_hold_intake(self):
        original = self.documents["intake"][0]
        for inval in ({**original, "case_key": "synthetic-conflict"},
                      case("synthetic-next-day", "2026-11-29T20:00:00Z")):
            self.documents["intake"].append(inval)
            result = self.report(self.write_inputs())
            self.documents["intake"].pop()
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["holds"], {"intake": "SOURCE_BYTES_OR_EVIDENCE_INVALID"})

    def test_fixture_counts_are_never_business_counts(self):
        result = self.report(self.write_inputs(scope="fixture"))
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertEqual(list(result["counts"].values()), [None, None, None])
        self.assertEqual(result["fixture_counts"]["intake"], {"accepted_enquiries": 2})

    def test_approved_empty_complete_sources_establish_zero(self):
        self.documents = dict.fromkeys(self.documents, [])
        result = self.report(self.write_inputs())
        self.assertEqual(result["status"], "CALCULATED_OFFLINE_REVIEWED_EXTRACT")
        self.assertEqual(result["counts"]["intake"]["accepted_enquiries"], 0)
        self.assertEqual(result["counts"]["contacts"]["verified_contact_case_count"], 0)
        self.assertEqual(result["counts"]["delivery"]["both_complete_cases"], 0)
        self.assertIsNone(result["counts"]["contacts"]["first_attempt_timing"]["peak_first_contact_max_seconds"])

    def test_cli_uses_same_offline_contract_and_exit_status(self):
        pin = self.write_inputs(scope="fixture", incomplete={"delivery"})
        script = Path(__file__).with_name("daily_operations_report.py")
        process = run([sys.executable, "-B", str(script), str(self.review_path), pin, "--intake",
                       str(self.paths["intake"]), "--contacts", str(self.paths["contacts"]), "--now-utc", NOW],
                      capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 3)
        self.assertEqual(json.loads(process.stdout), self.report(pin))
        self.assertEqual(process.stderr, "")


if __name__ == "__main__":
    unittest.main()
