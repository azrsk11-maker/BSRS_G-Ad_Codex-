"""Exercise opening-window bindings using invented receiver captures."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from reconcile_receiver_shift import HOLD, MARKETING, PROJECT, main, reconcile
from test_reconcile_receiver_shift import captures


WORKBOOK_PIN = "a" * 64
PROJECT_PIN = "b" * 64
TIMESTAMPS = {
    "observation_started_at_utc": "2026-12-02T05:59:30.000Z",
    "quota_read_started_at_utc": "2026-12-02T05:59:59.500Z",
    "quota_read_finished_at_utc": "2026-12-02T06:00:00.500Z",
    "observation_finished_at_utc": "2026-12-02T06:00:03.000Z",
}
QUEUE = {
    "due_queued": 3,
    "due_retry_wait": 2,
    "scheduled_future": 4,
    "invalid_schedule": 1,
    "sending": 1,
    "ambiguous": 2,
    "needs_review": 1,
    "recorded_sent": 13,
    "unclassified": 0,
}


def opening_capture():
    return {
        "schema": "bsre.private.receiver-opening-window-readback.v1",
        "source": "AUTHENTICATED_MARKETING_APPS_SCRIPT_EXECUTION",
        "executor_mailbox": MARKETING,
        "target_project": PROJECT,
        "project_sha256": PROJECT_PIN,
        "active_deployment": "Version 2",
        "observation": {
            "schema": "bsre.offplan.receiver-opening-window.v1",
            "workbook_sha256": WORKBOOK_PIN,
            **TIMESTAMPS,
            "remaining_recipient_slots": 345,
            "mail_enabled": True,
            "projected_reads_match": True,
            "queue": QUEUE.copy(),
        },
    }


def replay(capture, *, workbook_pin=WORKBOOK_PIN, project_pin=PROJECT_PIN):
    return reconcile(*captures(), opening=capture, workbook_sha256=workbook_pin, project_sha256=project_pin)


class ReceiverOpeningReplayTests(TestCase):
    def test_legacy_replay_stays_byte_identical(self):
        raw = (json.dumps(reconcile(*captures()), indent=2) + "\n").encode("utf-8")
        self.assertEqual(sha256(raw).hexdigest(), "1b42a427efd9fafe58fba767b8b81ecf8099d2e3459aa744a9fdf2f9d15b7873")

    def test_append_opening_observation_without_lifting_capacity_flags(self):
        report = replay(opening_capture())
        opening = report.pop("opening_observation")
        self.assertEqual(opening, {
            **TIMESTAMPS,
            "remaining_recipient_slots": 345,
            "mail_enabled": True,
            "projected_reads_match": True,
            "queue": QUEUE,
        })
        self.assertEqual(report, reconcile(*captures()))
        for flag in ("quota_verified", "opening_carry_in_verified", "inbox_delivery_verified",
                     "receiver_capacity_verified"):
            self.assertIs(report[flag], False)

    def test_accepts_inclusive_capture_bounds_from_five_minutes_prior_to_first_run(self):
        capture = opening_capture()
        observation = capture["observation"]
        observation["observation_started_at_utc"] = "2026-12-02T05:55:00.000Z"
        observation["observation_finished_at_utc"] = "2026-12-02T06:00:08.000Z"
        output = replay(capture)["opening_observation"]
        self.assertEqual(output["observation_started_at_utc"], observation["observation_started_at_utc"])
        self.assertEqual(output["observation_finished_at_utc"], observation["observation_finished_at_utc"])

    def test_changed_projection_withholds_queue_but_preserves_zero_slots_and_disabled_mail(self):
        capture = opening_capture()
        capture["observation"].update(
            projected_reads_match=False, queue=None, remaining_recipient_slots=0, mail_enabled=False,
        )
        self.assertEqual(replay(capture)["opening_observation"], {
            **TIMESTAMPS,
            "remaining_recipient_slots": 0,
            "mail_enabled": False,
            "projected_reads_match": False,
            "queue": None,
        })

    def test_opening_and_both_independent_identity_pins_are_all_or_none(self):
        for kwargs in (
            {"opening": opening_capture()},
            {"opening": opening_capture(), "workbook_sha256": WORKBOOK_PIN},
            {"opening": opening_capture(), "project_sha256": PROJECT_PIN},
            {"workbook_sha256": WORKBOOK_PIN, "project_sha256": PROJECT_PIN},
        ):
            with self.subTest(supplied=sorted(kwargs)), self.assertRaises(ValueError):
                reconcile(*captures(), **kwargs)

    def test_rejects_crossed_or_malformed_pin_inputs(self):
        for workbook_pin, project_pin in (
            (PROJECT_PIN, WORKBOOK_PIN),
            ("c" * 64, PROJECT_PIN),
            (WORKBOOK_PIN, "c" * 64),
            (WORKBOOK_PIN.upper(), PROJECT_PIN),
            (WORKBOOK_PIN, PROJECT_PIN[:-1]),
        ):
            with self.subTest(workbook=workbook_pin, project=project_pin), self.assertRaises(ValueError):
                replay(opening_capture(), workbook_pin=workbook_pin, project_pin=project_pin)

    def test_rejects_wrong_provenance_and_extra_envelope_fields(self):
        for key, value in (
            ("schema", "bsre.private.receiver-opening-window-readback.v2"),
            ("source", "SYNTHETIC_APPS_SCRIPT_EXECUTION"),
            ("executor_mailbox", "synthetic@example.invalid"),
            ("target_project", "Synthetic other project"),
            ("project_sha256", WORKBOOK_PIN),
            ("active_deployment", "Version 3"),
            ("inbox_delivery_verified", True),
        ):
            capture = opening_capture()
            capture[key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                replay(capture)

    def test_rejects_capture_window_outside_shift_start_and_first_trigger(self):
        for changed in (
            {"observation_started_at_utc": "2026-12-02T05:54:59.999Z"},
            {"observation_started_at_utc": "2026-12-02T06:00:00.001Z",
             "quota_read_started_at_utc": "2026-12-02T06:00:00.010Z"},
            {"observation_finished_at_utc": "2026-12-02T05:59:59.999Z",
             "quota_read_finished_at_utc": "2026-12-02T05:59:59.600Z"},
            {"observation_finished_at_utc": "2026-12-02T06:00:08.001Z"},
            {key: instant.replace("2026-12-02", "2026-12-03") for key, instant in TIMESTAMPS.items()},
            {"quota_read_started_at_utc": "2026-12-02T05:59:29.999Z"},
            {"quota_read_started_at_utc": "2026-12-02T06:00:00.501Z"},
            {"quota_read_finished_at_utc": "2026-12-02T06:00:03.001Z"},
        ):
            capture = opening_capture()
            capture["observation"].update(changed)
            with self.subTest(timestamps=changed), self.assertRaises(ValueError):
                replay(capture)

    def test_rejects_extra_observation_data_and_non_exact_scalar_types(self):
        for key, value in (
            ("schema", "bsre.offplan.receiver-opening-window.v2"),
            ("workbook_sha256", PROJECT_PIN),
            ("remaining_recipient_slots", True),
            ("remaining_recipient_slots", -1),
            ("mail_enabled", 1),
            ("projected_reads_match", 1),
            ("raw_rows", []),
        ):
            capture = opening_capture()
            capture["observation"][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                replay(capture)

    def test_stable_queue_requires_all_nine_exact_nonnegative_integer_counters(self):
        missing = QUEUE.copy()
        del missing["invalid_schedule"]
        for queue in (missing, {**QUEUE, "other": 0}, {**QUEUE, "due_queued": True},
                      {**QUEUE, "due_retry_wait": -1}, {**QUEUE, "recorded_sent": 13.0}, None):
            capture = opening_capture()
            capture["observation"]["queue"] = queue
            with self.subTest(queue=queue), self.assertRaises(ValueError):
                replay(capture)

        capture = opening_capture()
        capture["observation"]["projected_reads_match"] = False
        with self.assertRaises(ValueError):
            replay(capture)

    def test_cli_pins_opening_bytes_and_requires_complete_option_group(self):
        with TemporaryDirectory() as directory:
            paths = Path(directory)
            legacy_args = []
            for name, capture in zip(("cadence", "queue", "sender"), captures(), strict=True):
                path = paths / f"{name}.json"
                raw = json.dumps(capture).encode("utf-8")
                path.write_bytes(raw)
                legacy_args.extend([f"--{name}", str(path), f"--{name}-sha256", sha256(raw).hexdigest()])

            path = paths / "opening.json"
            raw = json.dumps(opening_capture()).encode("utf-8")
            path.write_bytes(raw)
            opening_pin = sha256(raw).hexdigest()
            opening_args = ["--opening", str(path), "--opening-sha256", opening_pin,
                            "--workbook-sha256", WORKBOOK_PIN, "--project-sha256", PROJECT_PIN]

            stdout = StringIO()
            with patch("sys.argv", ["reconcile_receiver_shift.py", *legacy_args, *opening_args]), redirect_stdout(stdout):
                main()
            report = json.loads(stdout.getvalue())
            self.assertEqual(report["source_sha256"]["opening"], opening_pin)
            self.assertEqual(report["opening_observation"]["queue"], QUEUE)

            wrong_pin = opening_args.copy()
            wrong_pin[3] = "c" * 64
            for invalid in (opening_args[:-2], wrong_pin):
                stdout, stderr = StringIO(), StringIO()
                with self.subTest(supplied=len(invalid)):
                    with patch("sys.argv", ["reconcile_receiver_shift.py", *legacy_args, *invalid]):
                        with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as stopped:
                            main()
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertEqual(stderr.getvalue(), HOLD + "\n")
