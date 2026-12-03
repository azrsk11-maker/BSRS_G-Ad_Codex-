"""The report composition and CLI tests use synthetic projections only."""

from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import daily_operations_report as operations
from daily_operations_report import BACKLOG_REPORT_SCHEMA, BACKLOG_REVIEW_SCHEMA, REVIEW_SCHEMA, daily_operations_report
from test_reviewed_delivery_captures import delivery_source, inbox_capture, sheet_capture
from test_reviewed_receiver_intake import classify_receipt, receipt_values, receiver_source
from test_reviewed_staff_contacts import decision, fixture_lead, journal_row, reviewed_source


NOW = "2026-11-30T09:00:00Z"
AS_OF = "2026-11-30T07:00:00Z"
EXPIRES = "2026-11-30T12:00:00Z"
DAY_START = "2026-11-28T20:00:00Z"
DAY_END = "2026-11-29T20:00:00Z"
HANDOVER_SECTION = "private_first_attempt_handover"
OPENING_COUNTS = {
    "opening_cases_awaiting_first_attempt": 2,
    "opening_cases_first_attempted_in_day": 1,
    "opening_cases_still_awaiting_first_attempt_at_close": 1,
}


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
            "schema": BACKLOG_REVIEW_SCHEMA if "opening_backlog" in self.paths else REVIEW_SCHEMA,
            "scope": scope, "approval_ref": "synthetic-approval",
            "source_ref": "synthetic-daily-export", "dubai_date": "2026-11-29",
            "evidence_as_of_utc": AS_OF, "reviewed_at_utc": "2026-11-30T08:00:00Z",
            "valid_until_utc": EXPIRES, "sources": source_refs,
        }
        raw_review = json.dumps(review).encode("utf-8")
        self.review_path.write_bytes(raw_review)
        return sha256(raw_review).hexdigest()

    def report(self, pin, now=NOW, **options):
        return daily_operations_report(self.review_path, pin, now_utc=now, **self.paths, **options)

    def add_opening_backlog(self):
        prior_a = case("synthetic-prior-a", "2026-11-28T19:59:59Z")
        prior_b = case("synthetic-prior-b", "2026-11-27T20:00:00Z")
        prior_test = case("synthetic-prior-test", "2026-11-28T19:58:00Z", is_test=True)
        attempt = contact("prior-attempt-a", prior_a, "human_attempt", "phone", DAY_START)
        attempt["recorded_at_utc"] = AS_OF
        self.paths["opening_backlog"] = self.root / "opening-backlog.json"
        self.documents["opening_backlog"] = {
            "cases": [prior_a, dict(prior_a), prior_b, prior_test],
            "contacts": [
                attempt, dict(attempt),
                contact("prior-inbound-b", prior_b, "conversation_verified", "whatsapp", DAY_START),
                contact("prior-click-b", prior_b, "phone_click", "phone", DAY_START, "browser_diagnostic"),
                contact("prior-attempt-test", prior_test, "human_attempt", "phone", DAY_START),
            ],
        }

    def test_reports_shared_receipt_identity_and_distinct_human_contact_outcomes(self):
        result = self.report(self.write_inputs())
        self.assertEqual(result["status"], "CALCULATED_OFFLINE_REVIEWED_EXTRACT")
        self.assertNotIn("opening_backlog", result["counts"])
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
        stale, unapproved = self.report(pin, EXPIRES), self.report("f" * 64)
        review = json.loads(self.review_path.read_bytes())
        review["reviewed_at_utc"] = "2026-11-30T08:00:00.000Z"
        body = json.dumps(review).encode("utf-8")
        self.review_path.write_bytes(body)
        for result in (stale, unapproved, self.report(sha256(body).hexdigest())):
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["holds"], {"review": "CURRENT_APPROVED_DAILY_REVIEW_REQUIRED"})
            self.assertEqual(list(result["counts"].values()), [None, None, None])

    def test_duplicate_receipt_across_cases_and_off_day_receipt_hold_intake(self):
        original = self.documents["intake"][0]
        for inval in ({**original, "case_key": "synthetic-conflict"},
                      case("synthetic-next-day", "2026-11-29T20:00:00Z"),
                      case("synthetic-next-day-millis", "2026-11-29T20:00:00.000Z")):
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

    def test_opening_backlog_closes_only_for_a_human_attempt_in_the_day(self):
        baseline = self.report(self.write_inputs())
        self.add_opening_backlog()
        result = self.report(self.write_inputs())
        self.assertEqual(result["schema"], BACKLOG_REPORT_SCHEMA)
        self.assertEqual(result["status"], "CALCULATED_OFFLINE_REVIEWED_EXTRACT")
        self.assertEqual(result["counts"], {**baseline["counts"], "opening_backlog": OPENING_COUNTS})
        self.assertNotIn("synthetic-prior-", json.dumps(result))

    def test_opening_backlog_window_and_identity_conflicts_hold_only_that_stream(self):
        self.add_opening_backlog()
        backlog = self.documents["opening_backlog"]
        opening_case = backlog["cases"][0]
        day_case = self.documents["intake"][0]
        attempt = backlog["contacts"][0]
        for section, bad_row in (
            ("cases", case("not-before-boundary", DAY_START)),
            ("cases", {**opening_case, "case_key": day_case["case_key"]}),
            ("cases", {**opening_case, "case_key": "other-prior", "accepted_event_key": day_case["accepted_event_key"]}),
            ("contacts", contact("attempt-at-close", opening_case, "human_attempt", "phone", DAY_END)),
            ("contacts", {**attempt, "channel": "email"}),
            ("contacts", {**attempt, "event_id": "duplicate-evidence"}),
        ):
            with self.subTest(section=section, bad_row=bad_row):
                backlog[section].append(bad_row)
                result = self.report(self.write_inputs())
                backlog[section].pop()
                self.assertEqual(result["status"], "PARTIAL_REVIEWED_EXTRACT")
                self.assertEqual(result["holds"], {"opening_backlog": "SOURCE_BYTES_OR_EVIDENCE_INVALID"})
                self.assertIsNone(result["counts"]["opening_backlog"])
                self.assertEqual(result["counts"]["intake"], {"accepted_enquiries": 2})

    def test_complete_empty_opening_backlog_is_zero_but_missing_or_unapproved_is_unknown(self):
        v1_pin = self.write_inputs()
        self.add_opening_backlog()
        self.documents["opening_backlog"] = {"cases": [], "contacts": []}
        v1_review = self.report(v1_pin)
        self.assertEqual(v1_review["holds"], {"review": "CURRENT_APPROVED_DAILY_BACKLOG_REVIEW_REQUIRED"})
        pin = self.write_inputs()
        result = self.report(pin)
        self.assertEqual(result["counts"]["opening_backlog"], dict.fromkeys(OPENING_COUNTS, 0))
        missing = daily_operations_report(self.review_path, pin, intake=self.paths["intake"], now_utc=NOW)
        incomplete = self.report(self.write_inputs(incomplete={"opening_backlog"}))
        for result in (missing, incomplete):
            self.assertIsNone(result["counts"]["opening_backlog"])
            self.assertEqual(result["holds"]["opening_backlog"], "COMPLETE_REVIEWED_SOURCE_REQUIRED")
        pin = self.write_inputs()
        self.paths["opening_backlog"].write_bytes(b"{}")
        self.assertIsNone(self.report(pin)["counts"]["opening_backlog"])

    def test_opening_backlog_rejects_reused_contact_identity_from_reviewed_day_contacts(self):
        self.add_opening_backlog()
        current = self.documents["contacts"][0]
        backlog = self.documents["opening_backlog"]["contacts"]
        first = backlog[0]
        for field in ("event_id", "source_evidence_ref"):
            with self.subTest(field=field):
                backlog[:2] = [{**first, field: current[field]}]
                result = self.report(self.write_inputs())
                self.assertIsNone(result["counts"]["contacts"])
                self.assertIsNone(result["counts"]["opening_backlog"])
                self.assertEqual(result["holds"], dict.fromkeys(("contacts", "opening_backlog"),
                                                               "CROSS_SOURCE_CONTACT_IDENTITY_CONFLICT"))
                self.assertEqual(result["counts"]["intake"]["accepted_enquiries"], 2)
                self.assertEqual(result["counts"]["delivery"]["both_complete_cases"], 1)
                incomplete = self.report(self.write_inputs(incomplete={"contacts"}))
                self.assertIsNone(incomplete["counts"]["contacts"])
                self.assertEqual(incomplete["counts"]["opening_backlog"], OPENING_COUNTS)
                self.assertEqual(incomplete["holds"], {"contacts": "COMPLETE_REVIEWED_SOURCE_REQUIRED"})
                pin = self.write_inputs()
                self.paths["contacts"].write_bytes(b"{}")
                invalid = self.report(pin)
                self.assertIsNone(invalid["counts"]["contacts"])
                self.assertEqual(invalid["counts"]["opening_backlog"], OPENING_COUNTS)
                self.assertEqual(invalid["holds"], {"contacts": "SOURCE_BYTES_OR_EVIDENCE_INVALID"})
                backlog[:1] = [first, dict(first)]

    def test_opening_backlog_fixture_and_cli_keep_business_counts_unknown(self):
        self.add_opening_backlog()
        pin = self.write_inputs(scope="fixture")
        script = Path(__file__).with_name("daily_operations_report.py")
        args = [sys.executable, "-B", str(script), str(self.review_path), pin, "--now-utc", NOW]
        for section, path in self.paths.items():
            args.extend(["--" + section.replace("_", "-"), str(path)])
        process = run(args, capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(process.stderr, "")
        result = json.loads(process.stdout)
        self.assertEqual(result, self.report(pin))
        self.assertIsNone(result["counts"]["opening_backlog"])
        self.assertEqual(result["fixture_counts"]["opening_backlog"], OPENING_COUNTS)

    def test_private_handover_at_close_uses_staffed_time_and_only_earlier_human_attempts(self):
        self.add_opening_backlog()
        just_overdue = case("synthetic-just-overdue", "2026-11-29T14:29:59Z")
        at_target_z = case("synthetic-at-target-z", "2026-11-29T14:30:00Z")
        at_target_a = case("synthetic-at-target-a", "2026-11-29T14:30:00Z")
        cleared = case("synthetic-cleared", "2026-11-29T14:00:00Z")
        self.documents["intake"].extend((at_target_z, at_target_a, just_overdue, cleared))
        self.documents["contacts"].extend((
            contact("at-close-attempt", at_target_z, "human_attempt", "phone", DAY_END),
            contact("before-close-attempt", cleared, "human_attempt", "phone", "2026-11-29T19:59:59Z"),
        ))
        pin = self.write_inputs(incomplete={"delivery"})
        public = self.report(pin)
        result = self.report(pin, include_handover=True)
        self.assertNotIn(HANDOVER_SECTION, public)
        self.assertEqual(result.pop(HANDOVER_SECTION), {
            "schema": "bsre-private-first-attempt-handover-v1",
            "status": "REVIEWED_OFFLINE",
            "review_sha256": pin,
            "at_utc": DAY_END,
            "cases": [
                {"case_key": "synthetic-prior-b", "staffed_seconds_elapsed": 64800, "overdue": True},
                {"case_key": "synthetic-case-b", "staffed_seconds_elapsed": 10800, "overdue": True},
                {"case_key": "synthetic-just-overdue", "staffed_seconds_elapsed": 1801, "overdue": True},
                {"case_key": "synthetic-at-target-a", "staffed_seconds_elapsed": 1800, "overdue": False},
                {"case_key": "synthetic-at-target-z", "staffed_seconds_elapsed": 1800, "overdue": False},
                {"case_key": "synthetic-case-a", "staffed_seconds_elapsed": 600, "overdue": False},
            ],
        })
        self.assertEqual(result, public)
        self.assertEqual(public["counts"]["contacts"]["first_attempt_timing"]["peak_first_contact_sample_count"], 3)
        self.assertIsNone(public["counts"]["delivery"])
        self.assertNotIn("synthetic-case-", json.dumps(public))

    def test_private_handover_preserves_millisecond_day_close_and_staffed_target(self):
        overdue = case("synthetic-overdue", "2026-11-29T14:29:59.999Z")
        at_target = case("synthetic-at-target", "2026-11-29T14:30:00.000Z")
        before_close = case("synthetic-before-close", "2026-11-29T19:59:59.998Z")
        test_case = case("synthetic-test-only", "2026-11-29T14:00:00.100Z", is_test=True)
        self.paths["opening_backlog"] = self.root / "opening-backlog.json"
        self.documents = {
            "intake": [overdue, at_target, before_close, test_case],
            "contacts": [
                contact("at-close-attempt", at_target, "human_attempt", "phone", DAY_END),
                contact("before-close-attempt", before_close, "human_attempt", "phone", "2026-11-29T19:59:59.999Z"),
                contact("test-conversation", test_case, "conversation_verified", "email", "2026-11-29T14:00:00.101Z"),
            ],
            "delivery": [
                dict(match(f"{row['case_key']}-{destination}", row, destination), observed_at_utc="2026-11-29T14:30:00.001Z")
                for row in (at_target, test_case) for destination in ("private_lead_sheet", "marketing_inbox")
            ],
            "opening_backlog": {"cases": [], "contacts": []},
        }
        result = self.report(self.write_inputs(), include_handover=True)
        self.assertEqual(result["holds"], {})
        self.assertEqual(result["counts"]["intake"], {"accepted_enquiries": 3})
        self.assertEqual(result["counts"]["contacts"]["verified_contact_case_count"], 0)
        self.assertEqual(result["counts"]["delivery"]["both_complete_cases"], 1)
        handover = result[HANDOVER_SECTION]
        self.assertEqual(handover["status"], "REVIEWED_OFFLINE")
        self.assertEqual(handover["at_utc"], DAY_END)
        self.assertEqual(handover["cases"], [
            {"case_key": "synthetic-overdue", "staffed_seconds_elapsed": 1801, "overdue": True},
            {"case_key": "synthetic-at-target", "staffed_seconds_elapsed": 1800, "overdue": False},
        ])
        for row in handover["cases"]:
            self.assertIs(type(row["staffed_seconds_elapsed"]), int)

    def test_reviewed_staff_journal_feeds_day_and_opening_contacts_without_test_counts(self):
        today = case(fixture_lead(1), "2026-11-29T06:05:00Z")
        today_test = case(fixture_lead(2), "2026-11-29T06:05:00Z", is_test=True)
        opening = case(fixture_lead(3), "2026-11-28T19:59:59Z")
        opening_test = case(fixture_lead(4), "2026-11-28T19:59:59Z", is_test=True)
        completed = {"entry_type": "CONTACT_COMPLETED", "contact_result": "REACHED", "contact_confirmed": True}
        day_rows = [journal_row(1, today["case_key"]), journal_row(2, today_test["case_key"], **completed)]
        opening_rows = [journal_row(3, opening["case_key"]), journal_row(4, opening_test["case_key"], **completed)]
        day_contacts = reviewed_source(day_rows, [decision(row) for row in day_rows])
        opening_contacts = reviewed_source(opening_rows, [decision(row) for row in opening_rows])
        self.paths["opening_backlog"] = self.root / "opening-backlog.json"
        self.documents = {
            "intake": [today, today_test], "contacts": day_contacts, "delivery": [],
            "opening_backlog": {"cases": [opening, opening_test], "contacts": opening_contacts},
        }

        result = self.report(self.write_inputs(), include_handover=True)
        self.assertEqual(result["holds"], {})
        self.assertEqual(result["counts"]["intake"], {"accepted_enquiries": 1})
        contacts = result["counts"]["contacts"]
        self.assertEqual(contacts["eligible_case_count"], 1)
        self.assertEqual(contacts["verified_contact_case_count"], 0)
        self.assertEqual(contacts["first_attempt_timing"]["peak_first_contact_sample_count"], 1)
        self.assertEqual(contacts["first_attempt_timing"]["peak_first_contact_max_seconds"], 601)
        self.assertEqual(result["counts"]["opening_backlog"], {
            "opening_cases_awaiting_first_attempt": 1,
            "opening_cases_first_attempted_in_day": 1,
            "opening_cases_still_awaiting_first_attempt_at_close": 0,
        })
        self.assertEqual(result[HANDOVER_SECTION]["status"], "REVIEWED_OFFLINE")
        self.assertEqual(result[HANDOVER_SECTION]["cases"], [])
        serialized = json.dumps(result)
        for row in day_rows + opening_rows:
            for field in ("lead_id", "journal_id", "request_id", "source_evidence_reference"):
                self.assertNotIn(row[field], serialized)

        for section, reviewed in (("contacts", day_contacts), ("opening_backlog", opening_contacts)):
            with self.subTest(section=section):
                reviewed["decisions"].pop()
                held = self.report(self.write_inputs(), include_handover=True)
                reviewed["decisions"].append(decision(reviewed["rows"][-1]))
                self.assertEqual(held["holds"], {section: "SOURCE_BYTES_OR_EVIDENCE_INVALID"})
                self.assertIsNone(held["counts"][section])
                self.assertIsNone(held[HANDOVER_SECTION]["cases"])

    def test_reviewed_receiver_intake_feeds_day_and_opening_without_test_counts(self):
        today, today_test = receipt_values(1), receipt_values(2)
        opening = receipt_values(3, "2026-11-28T19:59:59.999Z")
        opening_test = receipt_values(4, "2026-11-28T19:59:59.998Z")
        day_source = receiver_source([today, today_test], [classify_receipt(today), classify_receipt(today_test, "TEST")])
        opening_source = receiver_source([opening, opening_test],
                                         [classify_receipt(opening), classify_receipt(opening_test, "TEST")])
        self.paths["opening_backlog"] = self.root / "opening-backlog.json"
        self.documents = {
            "intake": day_source, "contacts": [], "delivery": [],
            "opening_backlog": {"cases": opening_source, "contacts": []},
        }

        result = self.report(self.write_inputs(), include_handover=True)
        self.assertEqual(result["holds"], {})
        self.assertEqual(result["counts"]["intake"], {"accepted_enquiries": 1})
        self.assertEqual(result["counts"]["contacts"]["eligible_case_count"], 1)
        self.assertEqual(result["counts"]["opening_backlog"], {
            "opening_cases_awaiting_first_attempt": 1,
            "opening_cases_first_attempted_in_day": 0,
            "opening_cases_still_awaiting_first_attempt_at_close": 1,
        })
        handover = result[HANDOVER_SECTION]
        self.assertEqual(handover["status"], "REVIEWED_OFFLINE")
        self.assertEqual([row["case_key"] for row in handover["cases"]], [opening[0], today[0]])
        aggregate = json.dumps({key: value for key, value in result.items() if key != HANDOVER_SECTION})
        self.assertNotIn("BSRE-", aggregate)
        self.assertNotIn("evt_", aggregate)

        for section, source in (("intake", day_source), ("opening_backlog", opening_source)):
            with self.subTest(section=section):
                removed = source["classifications"].pop()
                held = self.report(self.write_inputs(), include_handover=True)
                source["classifications"].append(removed)
                self.assertEqual(held["holds"], {section: "SOURCE_BYTES_OR_EVIDENCE_INVALID"})
                self.assertIsNone(held["counts"][section])
                self.assertIsNone(held[HANDOVER_SECTION]["cases"])

    def test_reviewed_delivery_links_receipts_and_counts_records_instead_of_rereads(self):
        genuine, test = receipt_values(1), receipt_values(2)
        sheet = sheet_capture("first", genuine)
        inbox = inbox_capture("first", genuine)
        capture = delivery_source([
            sheet, dict(sheet), sheet | {"capture_ref": "synthetic-sheet-reread"}, sheet_capture("test", test),
        ], [
            inbox, inbox | {"capture_ref": "synthetic-inbox-reread"}, inbox_capture("test-one", test),
            inbox_capture("test-two", test),
        ])
        self.documents = {
            "intake": receiver_source([genuine, test], [classify_receipt(genuine), classify_receipt(test, "TEST")]),
            "contacts": [], "delivery": capture,
        }

        result = self.report(self.write_inputs())
        self.assertEqual(result["holds"], {})
        self.assertEqual(result["counts"]["delivery"], {
            "accepted_cases": 1, "both_complete_cases": 1, "delivery_exception_cases": 0,
            "destinations": {
                destination: {"missing_cases": 0, "single_match_cases": 1, "duplicate_cases": 0}
                for destination in ("private_lead_sheet", "marketing_inbox")
            },
        })
        aggregate = json.dumps(result)
        for private_value in (*genuine[:2], *test[:2], sheet["row_ref"], inbox["message_ref"]):
            self.assertNotIn(private_value, aggregate)

        capture["inbox_messages"].append(inbox_capture("genuine-duplicate", genuine))
        duplicate = self.report(self.write_inputs())["counts"]["delivery"]
        self.assertEqual(duplicate["both_complete_cases"], 0)
        self.assertEqual(duplicate["delivery_exception_cases"], 1)
        self.assertEqual(duplicate["destinations"]["marketing_inbox"]["duplicate_cases"], 1)

        capture["inbox_messages"][0] = inbox | {"delivered_to": "outside@example.invalid"}
        held = self.report(self.write_inputs())
        self.assertEqual(held["holds"], {"delivery": "SOURCE_BYTES_OR_EVIDENCE_INVALID"})
        self.assertEqual(held["counts"]["intake"], {"accepted_enquiries": 1})
        self.assertIsNone(held["counts"]["delivery"])

    def test_private_handover_is_unknown_without_all_reviewed_contact_inputs(self):
        v1 = self.report(self.write_inputs(), include_handover=True)
        self.assertEqual(v1[HANDOVER_SECTION]["status"], "HOLD")
        self.assertIsNone(v1[HANDOVER_SECTION]["cases"])
        self.add_opening_backlog()
        for section in ("intake", "contacts", "opening_backlog"):
            with self.subTest(incomplete=section):
                result = self.report(self.write_inputs(incomplete={section}), include_handover=True)
                self.assertEqual(result[HANDOVER_SECTION]["status"], "HOLD")
                self.assertIsNone(result[HANDOVER_SECTION]["cases"])

        pin = self.write_inputs()
        missing = daily_operations_report(
            self.review_path, pin, intake=self.paths["intake"], contacts=self.paths["contacts"],
            delivery=self.paths["delivery"], now_utc=NOW, include_handover=True,
        )
        self.assertEqual(missing[HANDOVER_SECTION]["status"], "HOLD")
        self.assertIsNone(missing[HANDOVER_SECTION]["cases"])

        prior = self.documents["opening_backlog"]["contacts"]
        prior[:2] = [{**prior[0], "event_id": self.documents["contacts"][0]["event_id"]}]
        conflict = self.report(self.write_inputs(), include_handover=True)
        self.assertEqual(conflict[HANDOVER_SECTION]["status"], "HOLD")
        self.assertIsNone(conflict[HANDOVER_SECTION]["cases"])
        self.assertEqual(conflict["holds"]["contacts"], "CROSS_SOURCE_CONTACT_IDENTITY_CONFLICT")

    def test_fixture_handover_marks_completed_empty_input_as_synthetic(self):
        self.add_opening_backlog()
        self.documents = {"intake": [], "contacts": [], "delivery": [], "opening_backlog": {"cases": [], "contacts": []}}
        pin = self.write_inputs(scope="fixture")
        result = self.report(pin, include_handover=True)
        self.assertEqual(result[HANDOVER_SECTION], {
            "schema": "bsre-private-first-attempt-handover-v1", "status": "SYNTHETIC_FIXTURE_ONLY",
            "review_sha256": pin, "at_utc": DAY_END, "cases": [],
        })

    def test_handover_write_can_retry_after_fsync_fails_before_publication(self):
        output = self.root / "private-handover.json"
        handover = {"status": "SYNTHETIC_FIXTURE_ONLY", "cases": [{"case_key": "synthetic-françois"}]}
        expected = (json.dumps(handover, sort_keys=True) + "\n").encode("utf-8")

        def interrupt_after_write(descriptor):
            self.assertFalse(output.exists())
            self.assertEqual(len(list(self.root.iterdir())), 1)
            self.assertEqual(os.fstat(descriptor).st_size, len(expected))
            raise OSError("synthetic fsync failure")

        with patch.object(operations.os, "fsync", side_effect=interrupt_after_write) as fsync:
            with self.assertRaises(OSError):
                operations.write_private_handover(output, handover)
            fsync.assert_called_once()
        self.assertEqual(list(self.root.iterdir()), [])

        self.assertFalse(operations.write_private_handover(output, handover))
        self.assertEqual(output.read_bytes(), expected)
        with self.assertRaises(OSError):
            operations.write_private_handover(output, handover | {"status": "HOLD"})
        self.assertEqual(output.read_bytes(), expected)
        self.assertEqual(list(self.root.iterdir()), [output])

    def test_handover_cleanup_failure_preserves_the_published_file(self):
        output = self.root / "private-handover.json"
        handover = {"status": "SYNTHETIC_FIXTURE_ONLY", "cases": []}
        with patch.object(Path, "unlink", side_effect=PermissionError("synthetic cleanup failure")) as unlink:
            self.assertTrue(operations.write_private_handover(output, handover))
        unlink.assert_called_once()
        self.assertEqual(json.loads(output.read_bytes()), handover)

    def test_cli_writes_handover_only_to_new_private_output(self):
        self.add_opening_backlog()
        pin = self.write_inputs()
        script = Path(__file__).with_name("daily_operations_report.py")
        output = self.root / "private-handover.json"
        args = [sys.executable, "-B", str(script), str(self.review_path), pin, "--now-utc", NOW,
                "--private-handover-output", str(output)]
        for section, path in self.paths.items():
            args.extend(["--" + section.replace("_", "-"), str(path)])
        process = run(args, capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertEqual(json.loads(process.stdout), self.report(pin))
        self.assertNotIn("synthetic-case-", process.stdout)
        original = output.read_bytes()
        self.assertEqual(json.loads(original), self.report(pin, include_handover=True)[HANDOVER_SECTION])

        already_exists = run(args, capture_output=True, text=True, timeout=10)
        self.assertEqual(already_exists.returncode, 2)
        self.assertEqual(already_exists.stderr.strip(), "PRIVATE_HANDOVER_OUTPUT_UNAVAILABLE")
        self.assertNotIn("synthetic-case-", already_exists.stdout)
        self.assertEqual(output.read_bytes(), original)

    def test_cli_rejects_source_checkout_outputs_without_creating_them(self):
        self.add_opening_backlog()
        pin = self.write_inputs()
        script = Path(__file__).with_name("daily_operations_report.py").resolve()
        args = [sys.executable, "-B", str(script), str(self.review_path), pin, "--now-utc", NOW]
        for section, path in self.paths.items():
            args.extend(["--" + section.replace("_", "-"), str(path)])
        with TemporaryDirectory(prefix="synthetic-handover-", dir=script.parent) as checkout_directory:
            checkout = Path(checkout_directory)
            for directory in (checkout, checkout / "missing"):
                with self.subTest(parent_exists=directory.exists()):
                    output = directory / "synthetic-private-path.json"
                    process = run(args + ["--private-handover-output", str(output)],
                                  capture_output=True, text=True, timeout=10)
                    self.assertEqual(process.returncode, 2)
                    self.assertEqual(process.stdout, "")
                    self.assertEqual(process.stderr.strip(), "PRIVATE_HANDOVER_OUTPUT_UNAVAILABLE")
                    self.assertEqual(list(checkout.iterdir()), [])

    def test_cli_v1_handover_is_held_without_holding_aggregate_report(self):
        pin = self.write_inputs()
        script = Path(__file__).with_name("daily_operations_report.py")
        output = self.root / "held-handover.json"
        process = run([sys.executable, "-B", str(script), str(self.review_path), pin, "--now-utc", NOW,
                       "--intake", str(self.paths["intake"]), "--contacts", str(self.paths["contacts"]),
                       "--delivery", str(self.paths["delivery"]), "--private-handover-output", str(output)],
                      capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 3, process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertEqual(json.loads(process.stdout), self.report(pin))
        handover = json.loads(output.read_bytes())
        self.assertEqual(handover["status"], "HOLD")
        self.assertIsNone(handover["cases"])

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
