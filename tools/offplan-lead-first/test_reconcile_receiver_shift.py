"""Exercise receiver shift reconciliation with invented capture rows."""

from datetime import datetime, timedelta
from unittest import TestCase

from reconcile_receiver_shift import MARKETING, PROJECT, reconcile


def run(start, duration=1.0, status="Completed"):
    return {"date": "Dec 2, 2026", "start_dubai": start, "duration_seconds": duration, "status": status}


def captures():
    opening = datetime(2026, 12, 2, 10, 0, 8)
    runs = [run((opening + timedelta(minutes=5 * index)).strftime("%H:%M:%S")) for index in range(108)]
    runs[1]["status"] = "Failed"
    runs[2]["duration_seconds"] = 1.75
    cadence = {
        "schema": "bsre.private.receiver-cadence-readback.v1",
        "observed_at_utc": "2026-12-02T16:37:00.000Z",
        "date_dubai": "2026-12-02",
        "audited_accounts": 1,
        "executor_mailbox": MARKETING,
        "source": "AUTHENTICATED_APPS_SCRIPT_MY_EXECUTIONS",
        "target_project": PROJECT,
        "function": "processLeadOutbox",
        "route": "Time-Driven",
        "browser_displayed_total_text": "Showing 200 executions of many over last 7 days",
        "scoped_rows_visible": 200,
        "scoped_rows_parsed": 200,
        "staffed_window_dubai": {"start": "10:00:00", "end": "19:00:00"},
        "window_first": "10:00:08",
        "window_last": "18:55:08",
        "displayed_oldest": {**run("04:00:08"), "date": "Dec 1, 2026"},
        "displayed_newest": run("20:35:08"),
        "staffed_status_counts": {"Completed": 107, "Failed": 1},
        "longest_scheduled_start_gap_seconds": 300,
        "shortest_scheduled_start_gap_seconds": 300,
        "shortest_run_seconds": 1.0,
        "longest_run_seconds": 1.75,
        "staffed_runs": runs,
        "trigger": {
            "source": "AUTHENTICATED_APPS_SCRIPT_MY_TRIGGERS",
            "owned_trigger_count": 1,
            "deployment": "Version 2",
            "type": "Time-driven",
            "period_minutes": 5,
            "last_run_shown_dubai": "2026-12-02T20:35:08+04:00",
            "displayed_error_rate": "0.50%",
            "closed_without_save": True,
        },
        "capacity": {
            "target_enquiries_per_day": 345,
            "maximum_attempts_per_execution": 5,
            "minimum_productive_runs_for_target": 69,
            "staffed_window_attempt_upper_bound": 540,
            "actual_productive_runs_verified": False,
            "usable_recipient_quota_verified": False,
            "reconciled_delivery_at_target_verified": False,
            "human_staff_capacity_verified": False,
        },
        "actions": {
            "production_settings_changed": False,
            "lead_submissions": 0,
            "emails_sent": 0,
            "conversions_sent": 0,
        },
    }
    queue = {
        "schema": "bsre.private.receiver-queue-status-readback.v1",
        "source": "AUTHENTICATED_MARKETING_SHEET_EMAIL_STATUS_ONLY",
        "observed_at_utc": "2026-12-02T17:01:00.000Z",
        "range": "Google Ads Leads!G1:G1000",
        "grid_rows_covered": 1000,
        "returned_rows_including_header": 357,
        "explicit_header_verified": True,
        "status_counts": {"SENT": 354, "QUEUED": 1, "AMBIGUOUS": 1},
        "unknown_nonempty_states": 0,
        "interior_blank_rows": 0,
        "currently_pending_statuses": 1,
        "currently_unresolved_statuses": 1,
        "observed_at_shift_open": False,
        "inbox_matches_verified_here": False,
        "prospect_fields_read": 0,
        "rows_changed": 0,
    }
    sender = {
        "schema": "bsre.private.receiver-sender-timing-aggregate.v1",
        "source": "Authenticated Real Estate Marketing workbook cells",
        "observed_from_utc": "2026-12-02T17:03:00.000Z",
        "observed_until_utc": "2026-12-02T17:04:00.000Z",
        "shift_date_dubai": "2026-12-02",
        "shift_utc": {"start": "2026-12-02T06:00:00.000Z", "end": "2026-12-02T15:00:00.000Z"},
        "sheet": "Google Ads Leads",
        "ranges": ["D1:D1000", "G1:G1000", "J1:K1000"],
        "columns": ["accepted_at_utc", "email_status", "email_last_error", "email_sent_at_utc"],
        "projected_rows": 357,
        "retained_status_counts": {"SENT": 356, "AMBIGUOUS": 1},
        "timed_sends_in_shift": {"staffed_shift_intake": 347, "prior_intake": 2},
        "manually_reconciled": 0,
        "manually_reconciled_timed_in_shift": 0,
        "invalid_or_untimed_sent": 0,
        "accepted_in_shift": 350,
        "currently_pending": 0,
        "currently_unresolved": 1,
        "quota_verified": False,
        "opening_carry_in_verified": False,
        "inbox_delivery_verified": False,
        "representative_capacity_verified": False,
        "prospect_fields_read": False,
        "rows_changed": 0,
    }
    return cadence, queue, sender


class ReceiverShiftReconciliationTests(TestCase):
    def test_replays_observations_without_inferring_capacity_even_at_target_volume(self):
        report = reconcile(*captures())
        self.assertEqual(report["observed_trigger_runs"], 108)
        self.assertEqual(report["completed_trigger_runs"], 107)
        self.assertAlmostEqual(report["completed_run_seconds"], 107.75)
        self.assertEqual(report["scheduled_attempt_upper_bound"], 540)
        self.assertEqual(report["staffed_shift_accepts"], 350)
        self.assertEqual(report["staffed_shift_sender_sends"], 349)
        self.assertEqual(report["retained_sender_sent_states"], 356)
        self.assertEqual(report["outstanding_at_postshift_queue_read"], 2)
        for key in ("quota_verified", "opening_carry_in_verified", "inbox_delivery_verified",
                    "receiver_capacity_verified"):
            self.assertIs(report[key], False, key)

    def test_rejects_visible_span_that_does_not_cover_both_shift_boundaries(self):
        for bound, start in (("displayed_oldest", "10:00:08"), ("displayed_newest", "18:59:59")):
            with self.subTest(bound=bound):
                cadence, queue, sender = captures()
                cadence[bound] = run(start)
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_rejects_duplicate_and_outside_shift_starts(self):
        for start in ("10:00:08", "19:00:00"):
            with self.subTest(start=start):
                cadence, queue, sender = captures()
                cadence["staffed_runs"][3]["start_dubai"] = start
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_rejects_invalid_execution_duration(self):
        for duration in (True, -1, float("nan"), float("inf"), 86400):
            with self.subTest(duration=duration):
                cadence, queue, sender = captures()
                cadence["staffed_runs"][0]["duration_seconds"] = duration
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_rejects_changed_cadence_metadata(self):
        for key, value in (
            ("source", "synthetic fixture source"),
            ("date_dubai", "2026-12-03"),
            ("scoped_rows_parsed", 199),
            ("staffed_status_counts", {"Completed": 108}),
            ("window_last", "18:55:09"),
        ):
            with self.subTest(key=key):
                cadence, queue, sender = captures()
                cadence[key] = value
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_rejects_invalid_queue_coverage_or_capture_time(self):
        for key, value in (
            ("explicit_header_verified", False),
            ("returned_rows_including_header", 356),
            ("grid_rows_covered", 356),
            ("unknown_nonempty_states", 1),
            ("status_counts", {"INVALID": 356}),
            ("observed_at_utc", "2026-12-02T14:59:59.000Z"),
            ("observed_at_utc", "2026-12-02T17:01:00"),
            ("observed_at_utc", "2026-12-03T17:01:00.000Z"),
        ):
            with self.subTest(key=key, value=value):
                cadence, queue, sender = captures()
                queue[key] = value
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_rejects_inconsistent_sender_counts_or_observation_window(self):
        for key, value in (
            ("projected_rows", 356),
            ("accepted_in_shift", 346),
            ("timed_sends_in_shift", {"staffed_shift_intake": 347, "prior_intake": 10}),
            ("shift_utc", {"start": "2026-12-02T06:00:01.000Z", "end": "2026-12-02T15:00:00.000Z"}),
            ("observed_from_utc", "2026-12-02T14:59:59.000Z"),
            ("observed_until_utc", "2026-12-02T17:02:59.000Z"),
            ("observed_until_utc", "2026-12-02T20:00:00.000Z"),
        ):
            with self.subTest(key=key, value=value):
                cadence, queue, sender = captures()
                sender[key] = value
                with self.assertRaises(ValueError):
                    reconcile(cadence, queue, sender)

    def test_postshift_observations_can_be_collected_in_either_order(self):
        cadence, queue, sender = captures()
        expected = reconcile(cadence, queue, sender)
        queue["observed_at_utc"] = "2026-12-02T17:06:00.000Z"
        self.assertEqual(reconcile(cadence, queue, sender), expected)
