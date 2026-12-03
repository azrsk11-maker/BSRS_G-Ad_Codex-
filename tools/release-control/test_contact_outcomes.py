"""All contact evidence in the focused tests is synthetic."""

import json
import unittest

from contact_outcomes import summarize_contact_events


ACCEPTED = "2026-11-10T06:00:00Z"
AS_OF = "2026-11-10T07:15:00Z"


def case(key, accepted_at=ACCEPTED, is_test=False):
    return {
        "case_key": key, "accepted_event_key": f"accepted-{key}",
        "accepted_at_utc": accepted_at, "is_test": is_test,
    }


def event(ref, key, stage, channel, source_kind, occurred_at="2026-11-10T06:10:00Z", **changes):
    return {
        "event_id": f"event-{ref}", "case_key": key, "stage": stage, "channel": channel,
        "source_kind": source_kind, "source_evidence_ref": f"evidence-{ref}",
        "occurred_at_utc": occurred_at, "recorded_at_utc": occurred_at, **changes,
    }


def attempt(ref, key, occurred_at="2026-11-10T06:10:00Z"):
    return event(ref, key, "human_attempt", "phone", "authorized_ledger", occurred_at)


class ContactOutcomeTests(unittest.TestCase):
    def test_clicks_and_ack_do_not_supply_attempt_or_conversation(self):
        cases = {"click-only": case("click-only")}
        events = [
            event("phone-click", "click-only", "phone_click", "phone", "browser_diagnostic",
                  "2026-11-10T05:58:00Z"),
            event("whatsapp-click", "click-only", "whatsapp_click", "whatsapp", "browser_diagnostic"),
            event("ack", "click-only", "automated_ack", "email", "system_ack"),
        ]
        observed = summarize_contact_events(cases, events, AS_OF)
        self.assertEqual(observed["eligible_case_count"], 1)
        self.assertEqual(observed["verified_contact_case_count"], 0)
        self.assertEqual(observed["first_attempt_timing"], {
            "peak_first_contact_sample_count": 0, "peak_first_contact_max_seconds": None,
            "missing_first_attempt_count": 1, "late_first_attempt_count": 1,
            "within_target_for_supplied_sample": False,
        })

    def test_unanswered_attempt_is_timing_only_and_contact_does_not_supply_attempt(self):
        cases = {key: case(key) for key in ("unanswered", "two-way")}
        events = [
            attempt("outbound", "unanswered"),
            event("verified-call", "two-way", "conversation_verified", "phone", "contact_provider"),
        ]
        observed = summarize_contact_events(cases, events, AS_OF)
        self.assertEqual(observed["eligible_case_count"], 2)
        self.assertEqual(observed["verified_contact_case_count"], 1)
        self.assertEqual(observed["verified_contact_cases_by_channel"], {"phone": 1, "whatsapp": 0, "email": 0})
        self.assertEqual(observed["first_attempt_timing"], {
            "peak_first_contact_sample_count": 1, "peak_first_contact_max_seconds": 600,
            "missing_first_attempt_count": 1, "late_first_attempt_count": 1,
            "within_target_for_supplied_sample": False,
        })

    def test_exact_overnight_30_minute_edge_and_late_second(self):
        accepted = "2026-11-09T14:50:00Z"  # 18:50 Dubai
        edge = "2026-11-10T06:20:00Z"  # 10:20 Dubai
        exact = summarize_contact_events({"on-time": case("on-time", accepted)}, [attempt("edge", "on-time", edge)], AS_OF)
        self.assertEqual(exact["first_attempt_timing"]["peak_first_contact_max_seconds"], 1800)
        self.assertEqual(exact["first_attempt_timing"]["late_first_attempt_count"], 0)
        self.assertTrue(exact["first_attempt_timing"]["within_target_for_supplied_sample"])
        late = summarize_contact_events({"late": case("late", accepted)}, [
            attempt("later", "late", "2026-11-10T06:20:01Z"),
        ], AS_OF)
        self.assertEqual(late["first_attempt_timing"]["peak_first_contact_max_seconds"], 1801)
        self.assertEqual(late["first_attempt_timing"]["late_first_attempt_count"], 1)

    def test_mixed_precision_earliest_attempt_at_the_overnight_target(self):
        cases = {"case-one": case("case-one", "2026-11-09T14:50:00.000Z")}
        exact = attempt("exact", "case-one", "2026-11-10T06:20:00Z")
        later = attempt("later", "case-one", "2026-11-10T06:20:00.001Z")
        for events, seconds, late in (([later, exact], 1800, False), ([later], 1801, True)):
            with self.subTest(seconds=seconds):
                timing = summarize_contact_events(cases, events, AS_OF)["first_attempt_timing"]
                self.assertEqual(timing["peak_first_contact_sample_count"], 1)
                self.assertIs(type(timing["peak_first_contact_max_seconds"]), int)
                self.assertEqual(timing["peak_first_contact_max_seconds"], seconds)
                self.assertEqual(timing["late_first_attempt_count"], int(late))
                self.assertIs(timing["within_target_for_supplied_sample"], not late)

    def test_attempt_one_millisecond_before_acceptance_is_rejected(self):
        accepted = "2026-11-10T06:00:00.001Z"
        cases = {"case-one": case("case-one", accepted)}
        early = dict(attempt("early", "case-one", "2026-11-10T06:00:00Z"), recorded_at_utc=accepted)
        with self.assertRaisesRegex(ValueError, "^CONTACT_EVENT_CLOCK_CONFLICT$"):
            summarize_contact_events(cases, [early], AS_OF)
        timing = summarize_contact_events(cases, [attempt("equal", "case-one", accepted)], AS_OF)["first_attempt_timing"]
        self.assertEqual(timing["peak_first_contact_max_seconds"], 0)
        self.assertIs(timing["within_target_for_supplied_sample"], True)

    def test_exact_retries_fold_and_earliest_attempt_uses_occurrence_time(self):
        cases = {"case-one": case("case-one")}
        first = event(
            "first", "case-one", "human_attempt", "whatsapp", "authorized_ledger", "2026-11-10T06:15:00Z",
        )
        first["recorded_at_utc"] = "2026-11-10T07:00:00Z"
        later = attempt("later", "case-one", "2026-11-10T06:45:00Z")
        reordered_retry = dict(reversed(list(first.items())))
        result = summarize_contact_events(cases, [later, first, reordered_retry], AS_OF)
        self.assertEqual(result["first_attempt_timing"]["peak_first_contact_sample_count"], 1)
        self.assertEqual(result["first_attempt_timing"]["peak_first_contact_max_seconds"], 900)
        self.assertEqual(result["first_attempt_timing"]["late_first_attempt_count"], 0)

    def test_contact_cases_deduplicate_within_and_across_channels_and_exclude_test(self):
        cases = {key: case(key, is_test=key == "test") for key in ("one", "two", "three", "test")}
        events = [
            event("phone1", "one", "conversation_verified", "phone", "contact_provider"),
            event("phone2", "one", "conversation_verified", "phone", "authorized_ledger"),
            event("whatsapp1", "one", "conversation_verified", "whatsapp", "authorized_ledger"),
            event("whatsapp2", "two", "conversation_verified", "whatsapp", "contact_provider"),
            event("email1", "three", "conversation_verified", "email", "authorized_ledger"),
            event("test-conversation", "test", "conversation_verified", "email", "authorized_ledger"),
            attempt("test-attempt", "test"),
        ]
        result = summarize_contact_events(cases, events, AS_OF)
        self.assertEqual(result["eligible_case_count"], 3)
        self.assertEqual(result["verified_contact_case_count"], 3)
        self.assertEqual(result["verified_contact_cases_by_channel"], {"phone": 1, "whatsapp": 2, "email": 1})
        self.assertEqual(result["first_attempt_timing"]["peak_first_contact_sample_count"], 0)
        self.assertEqual(result["first_attempt_timing"]["missing_first_attempt_count"], 3)
        self.assertNotIn("evidence-", json.dumps(result))
        self.assertNotIn("event-", json.dumps(result))

    def test_known_empty_and_only_test_have_zero_counts_and_no_measured_maximum(self):
        for cases, events in [({}, []), ({"test": case("test", is_test=True)}, [attempt("qa", "test")])]:
            result = summarize_contact_events(cases, events, AS_OF)
            self.assertEqual(result["eligible_case_count"], 0)
            self.assertEqual(result["verified_contact_case_count"], 0)
            self.assertEqual(result["verified_contact_cases_by_channel"], {"phone": 0, "whatsapp": 0, "email": 0})
            self.assertEqual(result["first_attempt_timing"], {
                "peak_first_contact_sample_count": 0, "peak_first_contact_max_seconds": None,
                "missing_first_attempt_count": 0, "late_first_attempt_count": 0,
                "within_target_for_supplied_sample": None,
            })

    def test_unlinked_and_changed_ids_or_reused_evidence_fail_with_only_fixed_codes(self):
        cases = {"private-a": case("private-a"), "private-b": case("private-b")}
        initial = attempt("private-reference", "private-a")
        for rows, error in [
            ([attempt("private-unlinked", "private-unlinked")], "CONTACT_CASE_LINK_REQUIRED"),
            ([initial, dict(initial, case_key="private-b")], "CONTACT_EVENT_ID_CONFLICT"),
            ([initial, dict(initial, event_id="private-new")], "CONTACT_EVIDENCE_REFERENCE_REUSED"),
        ]:
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, f"^{error}$") as context:
                    summarize_contact_events(cases, rows, AS_OF)
                self.assertNotIn("private-", str(context.exception))

    def test_only_expected_channel_and_evidence_combinations_are_accepted(self):
        cases = {"case-one": case("case-one")}
        for stage, channel, source_kind in [
            ("conversation_verified", "phone", "browser_diagnostic"),
            ("human_attempt", "whatsapp", "contact_provider"),
            ("phone_click", "whatsapp", "browser_diagnostic"),
            ("automated_ack", "email", "authorized_ledger"),
            ("viewing_attended", "phone", "authorized_ledger"),
        ]:
            with self.subTest(stage=stage, channel=channel, source=source_kind):
                with self.assertRaisesRegex(ValueError, "^CONTACT_STAGE_EVIDENCE_INVALID$"):
                    summarize_contact_events(cases, [event("broken", "case-one", stage, channel, source_kind)], AS_OF)

    def test_operational_chronology_and_strict_utc_fail_closed(self):
        cases = {"case-one": case("case-one")}
        good = attempt("valid", "case-one")
        for changed in [
            attempt("before", "case-one", "2026-11-10T05:59:59Z"),
            dict(good, recorded_at_utc="2026-11-10T06:09:59Z"),
            dict(good, recorded_at_utc="2026-11-10T07:15:01Z"),
        ]:
            with self.assertRaisesRegex(ValueError, "^CONTACT_EVENT_CLOCK_CONFLICT$"):
                summarize_contact_events(cases, [changed], AS_OF)
        for timestamp in ["2026-02-30T06:00:00Z", "2026-11-10T06:10:00+00:00", "2026-11-10T06:10:00.1Z",
                          "2026-11-10T06:10:00.1234Z", "private-clock-input"]:
            with self.assertRaisesRegex(ValueError, "^CONTACT_UTC_SECONDS_REQUIRED$"):
                summarize_contact_events(cases, [dict(good, occurred_at_utc=timestamp)], AS_OF)

    def test_projections_reject_unknown_fields_wrong_boolean_and_bounded_overflow(self):
        good = case("case-one")
        with self.assertRaisesRegex(ValueError, "^CONTACT_CASE_INVALID$"):
            summarize_contact_events({"case-one": dict(good, is_test=1)}, [], AS_OF)
        with self.assertRaisesRegex(ValueError, "^CONTACT_CASE_CLOCK_CONFLICT$"):
            summarize_contact_events({"case-one": case("case-one", "2026-11-10T08:00:00Z")}, [], AS_OF)
        with self.assertRaisesRegex(ValueError, "^CONTACT_EVENT_FIELDS_INVALID$"):
            summarize_contact_events({"case-one": good}, [dict(attempt("fields", "case-one"), unexpected=True)], AS_OF)
        with self.assertRaisesRegex(ValueError, "^CONTACT_EVENTS_INVALID$"):
            summarize_contact_events({}, [None] * 50_001, AS_OF)


if __name__ == "__main__":
    unittest.main()
