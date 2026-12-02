import unittest

from daily_delivery import MAX_EVENTS, summarize_delivery


ACCEPTED = "2026-11-30T07:00:00Z"
OBSERVED = "2026-11-30T07:01:00Z"
AS_OF = "2026-11-30T08:00:00Z"
SHEET = "private_lead_sheet"
INBOX = "marketing_inbox"


def case(key, *, test=False):
    return {"case_key": key, "accepted_event_key": f"accepted:{key}",
            "accepted_at_utc": ACCEPTED, "is_test": test}


def row(key, destination, tag):
    return {"event_id": f"e:{tag}", "case_key": key, "accepted_event_key": f"accepted:{key}",
            "destination": destination, "target_record_ref": f"t:{tag}", "observed_at_utc": OBSERVED,
            "source_kind": "authenticated_sheet_row" if destination == SHEET
            else "authenticated_mailbox_message"}


def counts(missing, single, duplicate):
    return {"missing_cases": missing, "single_match_cases": single, "duplicate_cases": duplicate}


class DeliveryTests(unittest.TestCase):
    def test_counts_each_destination_and_excludes_test_receipts(self):
        cases = {key: case(key) for key in ("both", "none", "sheet_only", "duplicates")}
        cases["test"] = case("test", test=True)
        events = [
            row("both", SHEET, "sheet-1"),
            row("both", INBOX, "inbox-1"),
            row("sheet_only", SHEET, "sheet-2"),
            row("duplicates", SHEET, "sheet-3"),
            row("duplicates", SHEET, "sheet-4"),
            row("duplicates", INBOX, "inbox-2"),
            row("test", SHEET, "sheet-test"),
            row("test", INBOX, "inbox-test-1"),
            row("test", INBOX, "inbox-test-2"),
        ]
        expected = {"accepted_cases": 4, "both_complete_cases": 1, "delivery_exception_cases": 3,
                    "destinations": {SHEET: counts(1, 2, 1), INBOX: counts(2, 2, 0)}}
        self.assertEqual(summarize_delivery(cases, events, AS_OF), expected)
        self.assertEqual(summarize_delivery(cases, list(reversed(events)), AS_OF), expected)

    def test_empty_or_only_test_does_not_contribute_to_counts(self):
        expected = {"accepted_cases": 0, "both_complete_cases": 0, "delivery_exception_cases": 0,
                    "destinations": {SHEET: counts(0, 0, 0), INBOX: counts(0, 0, 0)}}
        self.assertEqual(summarize_delivery({}, [], AS_OF), expected)
        events = [row("test", SHEET, "test-sheet"), row("test", INBOX, "test-inbox")]
        self.assertEqual(summarize_delivery({"test": case("test", test=True)}, events, AS_OF), expected)

    def test_exact_event_retries_and_same_target_readbacks_are_idempotent(self):
        a = row("one", SHEET, "sheet")
        later_read = {**a, "event_id": "e:sheet-reread", "observed_at_utc": AS_OF}
        mail = {**row("one", INBOX, "message"), "observed_at_utc": ACCEPTED}
        expected = {"accepted_cases": 1, "both_complete_cases": 1, "delivery_exception_cases": 0,
                    "destinations": {SHEET: counts(0, 1, 0), INBOX: counts(0, 1, 0)}}
        self.assertEqual(summarize_delivery({"one": case("one")}, [a, dict(a), later_read, mail], AS_OF), expected)

    def test_conflicting_reuse_of_event_id_holds(self):
        first = row("one", SHEET, "sheet")
        for change in ({"target_record_ref": "different"}, {"observed_at_utc": AS_OF}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_ID_CONFLICT$"):
                summarize_delivery({"one": case("one")}, [first, {**first, **change}], AS_OF)

    def test_target_identity_cannot_be_bound_to_two_cases_even_when_one_is_test(self):
        first = row("one", SHEET, "sheet")
        second = {**row("two", SHEET, "other"), "target_record_ref": first["target_record_ref"]}
        cases = {"one": case("one"), "two": case("two", test=True)}
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TARGET_CASE_CONFLICT$"):
            summarize_delivery(cases, [first, second], AS_OF)

    def test_sheet_and_mailbox_targets_have_distinct_namespaces(self):
        first = row("one", SHEET, "sheet")
        second = {**row("two", INBOX, "other"), "target_record_ref": first["target_record_ref"]}
        summary = summarize_delivery({"one": case("one"), "two": case("two")}, [first, second], AS_OF)
        self.assertEqual(summary["destinations"], {SHEET: counts(1, 1, 0), INBOX: counts(1, 1, 0)})
        self.assertEqual(summary["both_complete_cases"], 0)

    def test_implicit_or_wrong_delivery_source_never_counts(self):
        evidence = row("one", INBOX, "mail")
        for kind in ("outbox_sent", "authenticated_sheet_row", None):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_SOURCE_INVALID$"):
                summarize_delivery({"one": case("one")}, [{**evidence, "source_kind": kind}], AS_OF)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_FIELDS_INVALID$"):
            summarize_delivery({"one": case("one")}, [{**evidence, "delivered": True}], AS_OF)

    def test_wrong_receipt_and_unknown_case_hold(self):
        evidence = row("one", SHEET, "sheet")
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_CASE_UNKNOWN$"):
            summarize_delivery({}, [evidence], AS_OF)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_ACCEPTED_ID_MISMATCH$"):
            summarize_delivery({"one": case("one")}, [{**evidence, "accepted_event_key": "other"}], AS_OF)

    def test_all_events_must_be_in_the_accepted_case_observation_window(self):
        evidence = row("one", SHEET, "sheet")
        for observed in ("2026-11-30T06:59:59Z", "2026-11-30T08:00:01Z"):
            with self.subTest(observed=observed), self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TIME_OUTSIDE_CASE$"):
                summarize_delivery({"one": case("one")}, [{**evidence, "observed_at_utc": observed}], AS_OF)
        malformed = {**evidence, "observed_at_utc": "2026-11-31T08:00:00Z"}
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TIME_INVALID$"):
            summarize_delivery({"one": case("one")}, [malformed], AS_OF)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_CASE_AFTER_CUTOFF$"):
            summarize_delivery({"one": case("one")}, [], "2026-11-30T06:59:59Z")

    def test_case_receipts_are_unique_and_event_bounds_apply_before_reconciliation(self):
        first = case("one")
        second = {**case("two"), "accepted_event_key": first["accepted_event_key"]}
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_ACCEPTED_ID_CONFLICT$"):
            summarize_delivery({"one": first, "two": second}, [], AS_OF)
        evidence = row("one", SHEET, "sheet")
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_COUNT_INVALID$"):
            summarize_delivery({"one": first}, [evidence] * (MAX_EVENTS + 1), AS_OF)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_ID_INVALID$"):
            summarize_delivery({"one": first}, [{**evidence, "target_record_ref": "x" * 129}], AS_OF)

    def test_reports_true_latency_only_for_genuine_single_targets(self):
        cases = {key: case(key) for key in ("timed", "untimed_sheet", "duplicate_sheet", "absent")}
        cases["test"] = case("test", test=True)
        events = [
            {**row("timed", SHEET, "sheet-timed"), "delivered_at_utc": ACCEPTED},
            {**row("timed", INBOX, "mail-timed"), "delivered_at_utc": OBSERVED},
            row("untimed_sheet", SHEET, "sheet-untimed"),
            {**row("untimed_sheet", INBOX, "mail-second"), "delivered_at_utc": "2026-11-30T07:00:30Z"},
            {**row("duplicate_sheet", SHEET, "sheet-duplicate-a"), "delivered_at_utc": OBSERVED},
            {**row("duplicate_sheet", SHEET, "sheet-duplicate-b"), "delivered_at_utc": OBSERVED},
            {**row("test", INBOX, "mail-test"), "observed_at_utc": AS_OF, "delivered_at_utc": AS_OF},
        ]
        report = summarize_delivery(cases, events, AS_OF, include_timing=True)
        self.assertEqual(report["both_complete_cases"], 2)
        timing = report["delivery_timing"]
        self.assertEqual(timing["destinations"][SHEET], {
            "measured_cases": 1, "matched_cases_without_time": 1,
            "p50_seconds": 0, "p95_seconds": 0, "max_seconds": 0,
            "oldest_missing_record_age_seconds": 3600,
        })
        self.assertEqual(timing["destinations"][INBOX], {
            "measured_cases": 2, "matched_cases_without_time": 0,
            "p50_seconds": 30, "p95_seconds": 60, "max_seconds": 60,
            "oldest_missing_record_age_seconds": 3600,
        })
        self.assertEqual(timing["both_destinations"], {
            "measured_cases": 1, "matched_cases_without_time": 1,
            "p50_seconds": 60, "p95_seconds": 60, "max_seconds": 60,
        })

    def test_legacy_observation_remains_untimed_and_a_reread_can_add_evidence(self):
        cases = {"one": case("one")}
        observed = row("one", INBOX, "mail")
        timing = summarize_delivery(cases, [observed], AS_OF, include_timing=True)["delivery_timing"]
        self.assertEqual(timing["destinations"][INBOX]["matched_cases_without_time"], 1)
        self.assertIsNone(timing["destinations"][INBOX]["p95_seconds"])
        timed = {**observed, "event_id": "e:reread", "observed_at_utc": AS_OF, "delivered_at_utc": OBSERVED}
        for events in ([observed, timed, dict(timed)], [timed, observed, dict(timed)]):
            report = summarize_delivery(cases, events, AS_OF, include_timing=True)
            window = report["delivery_timing"]["destinations"][INBOX]
            self.assertEqual((window["measured_cases"], window["matched_cases_without_time"]), (1, 0))
            self.assertEqual(window["max_seconds"], 60)
            self.assertIsNone(window["oldest_missing_record_age_seconds"])
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_FIELDS_INVALID$"):
            summarize_delivery(cases, [timed], AS_OF)

    def test_delivery_time_must_precede_every_observation_of_the_target(self):
        first = row("one", INBOX, "mail")
        timed = {**first, "event_id": "e:later", "observed_at_utc": AS_OF, "delivered_at_utc": AS_OF}
        for events in ([first, timed], [timed, first]):
            with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TIMESTAMP_OUTSIDE_OBSERVATION$"):
                summarize_delivery({"one": case("one")}, events, AS_OF, include_timing=True)
        for value in ("2026-11-30T06:59:59Z", "2026-11-30T07:01:01Z"):
            with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TIMESTAMP_OUTSIDE_OBSERVATION$"):
                summarize_delivery({"one": case("one")}, [{**first, "delivered_at_utc": value}],
                                   AS_OF, include_timing=True)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TIME_INVALID$"):
            summarize_delivery({"one": case("one")}, [{**first, "delivered_at_utc": None}],
                               AS_OF, include_timing=True)

    def test_conflicting_destination_times_hold_even_for_test_evidence(self):
        a = {**row("one", SHEET, "sheet"), "delivered_at_utc": ACCEPTED}
        b = {**a, "event_id": "e:reread", "delivered_at_utc": OBSERVED}
        for rows in ([a, b], [b, a]):
            with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_TARGET_TIMESTAMP_CONFLICT$"):
                summarize_delivery({"one": case("one", test=True)}, rows, AS_OF, include_timing=True)
        with self.assertRaisesRegex(ValueError, "^DAILY_DELIVERY_EVENT_ID_CONFLICT$"):
            summarize_delivery({"one": case("one")}, [a, {**a, "delivered_at_utc": OBSERVED}],
                               AS_OF, include_timing=True)


if __name__ == "__main__":
    unittest.main()
