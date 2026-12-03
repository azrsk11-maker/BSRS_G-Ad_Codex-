"""Replay retained receiver observations for one staffed Dubai shift."""

from argparse import ArgumentParser
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import json
from math import isfinite
from pathlib import Path
import re

from check_ads_settings_readback import pinned_capture, require
from release_review_authority import DAILY_ENQUIRY_TARGET


MARKETING = "marketing@blackswanrealestate.ae"
PROJECT = "Black Swan Real Estate — Signed Lead Receiver"
DUBAI = timezone(timedelta(hours=4))
STATUSES = {"QUEUED", "RETRY_WAIT", "SENDING", "AMBIGUOUS", "NEEDS_REVIEW", "SENT"}
UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z")
WALL = re.compile(r"\d{2}:\d{2}:\d{2}")
ATTEMPTS_PER_RUN = 5  # Observed Version 2 source limit.
HOLD = "Incomplete or inconsistent receiver shift capture"


def count(value):
    require(type(value) is int and value >= 0, HOLD)
    return value


def instant(value):
    require(isinstance(value, str) and UTC.fullmatch(value), HOLD)
    return datetime.fromisoformat(value)


def row_time(row):
    require(WALL.fullmatch(row["start_dubai"]), HOLD)
    day = datetime.strptime(row["date"], "%b %d, %Y").date()
    return datetime.combine(day, time.fromisoformat(row["start_dubai"]), tzinfo=DUBAI)


def status_counts(values):
    require(isinstance(values, dict) and values.keys() <= STATUSES, HOLD)
    return {status: count(total) for status, total in values.items()}


def check_cadence(capture, start, end):
    observed = instant(capture["observed_at_utc"])
    trigger = capture["trigger"]
    require(capture["schema"] == "bsre.private.receiver-cadence-readback.v1"
            and capture["source"] == "AUTHENTICATED_APPS_SCRIPT_MY_EXECUTIONS"
            and capture["executor_mailbox"] == MARKETING and capture["target_project"] == PROJECT
            and capture["function"] == "processLeadOutbox"
            and capture["staffed_window_dubai"] == {"start": "10:00:00", "end": "19:00:00"}
            and trigger["deployment"] == "Version 2" and trigger["type"] == "Time-driven"
            and count(trigger["owned_trigger_count"]) == 1 and count(trigger["period_minutes"]) == 5
            and trigger["closed_without_save"] is True, HOLD)
    oldest, newest = row_time(capture["displayed_oldest"]), row_time(capture["displayed_newest"])
    require(oldest <= start < end <= newest <= observed, HOLD)
    rows = capture["staffed_runs"]
    require(isinstance(rows, list) and 0 < len(rows) <= count(capture["scoped_rows_parsed"])
            == count(capture["scoped_rows_visible"]), HOLD)
    starts = [row_time(row) for row in rows]
    require(all(start <= moment < end for moment in starts) and len(starts) == len(set(starts)), HOLD)
    require(capture["window_first"] == min(starts).strftime("%H:%M:%S")
            and capture["window_last"] == max(starts).strftime("%H:%M:%S"), HOLD)
    statuses = Counter()
    run_seconds = []
    for row, started in zip(rows, starts):
        duration, status = row["duration_seconds"], row["status"]
        require(type(duration) in (float, int) and isfinite(duration) and duration >= 0
                and isinstance(status, str) and bool(status), HOLD)
        statuses[status] += 1
        if status == "Completed":
            require(duration <= (observed - started).total_seconds(), HOLD)
            run_seconds.append(duration)
    require({key: count(total) for key, total in capture["staffed_status_counts"].items()} == statuses, HOLD)
    return observed, len(starts), statuses["Completed"], round(sum(run_seconds), 3)


def check_queue(capture, end):
    observed = instant(capture["observed_at_utc"])
    states = status_counts(capture["status_counts"])
    rows, grid = count(capture["returned_rows_including_header"]), count(capture["grid_rows_covered"])
    require(capture["schema"] == "bsre.private.receiver-queue-status-readback.v1"
            and capture["source"] == "AUTHENTICATED_MARKETING_SHEET_EMAIL_STATUS_ONLY"
            and observed >= end and capture["observed_at_shift_open"] is False
            and capture["explicit_header_verified"] is True
            and 1 <= rows <= grid and sum(states.values()) + 1 == rows
            and count(capture["unknown_nonempty_states"]) == count(capture["interior_blank_rows"]) == 0
            and count(capture["prospect_fields_read"]) == count(capture["rows_changed"]) == 0, HOLD)
    return observed, rows - 1 - states.get("SENT", 0)


def check_sender(capture, day, start, end):
    started = instant(capture["observed_from_utc"])
    observed = instant(capture["observed_until_utc"])
    window, sends = capture["shift_utc"], capture["timed_sends_in_shift"]
    states = status_counts(capture["retained_status_counts"])
    require(capture["schema"] == "bsre.private.receiver-sender-timing-aggregate.v1"
            and capture["source"] == "Authenticated Real Estate Marketing workbook cells"
            and capture["shift_date_dubai"] == day.isoformat()
            and window.keys() == {"start", "end"} and instant(window["start"]) == start
            and instant(window["end"]) == end
            and end <= started <= observed
            and observed.astimezone(DUBAI).date() == day
            and capture["prospect_fields_read"] is False and count(capture["rows_changed"]) == 0
            and count(capture["projected_rows"]) == sum(states.values())
            and sends.keys() == {"staffed_shift_intake", "prior_intake"}, HOLD)
    accepted = count(capture["accepted_in_shift"])
    new_sends, prior_sends = count(sends["staffed_shift_intake"]), count(sends["prior_intake"])
    require(new_sends <= accepted <= capture["projected_rows"] and new_sends + prior_sends <= states.get("SENT", 0),
            HOLD)
    return accepted, new_sends + prior_sends, states.get("SENT", 0)


def reconcile(cadence, queue, sender):
    day = date.fromisoformat(cadence["date_dubai"])
    require(cadence["date_dubai"] == day.isoformat(), HOLD)
    start, end = (datetime.combine(day, time(hour), tzinfo=DUBAI) for hour in (10, 19))
    cadence_observed, runs, completed, seconds = check_cadence(cadence, start, end)
    queue_observed, queued = check_queue(queue, end)
    require(cadence_observed.astimezone(DUBAI).date() == day == queue_observed.astimezone(DUBAI).date(), HOLD)
    accepted, sent, retained_sent = check_sender(sender, day, start, end)
    return {
        "schema": "bsre.offplan.receiver-shift-replay.v1",
        "dubai_date": day.isoformat(),
        "target_enquiries": DAILY_ENQUIRY_TARGET,
        "observed_trigger_runs": runs,
        "completed_trigger_runs": completed,
        "completed_run_seconds": seconds,
        "scheduled_attempt_upper_bound": runs * ATTEMPTS_PER_RUN,
        "staffed_shift_accepts": accepted,
        "staffed_shift_sender_sends": sent,
        "retained_sender_sent_states": retained_sent,
        "outstanding_at_postshift_queue_read": queued,
        "quota_verified": False,
        "opening_carry_in_verified": False,
        "inbox_delivery_verified": False,
        "receiver_capacity_verified": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    names = ("cadence", "queue", "sender")
    for name in names:
        parser.add_argument(f"--{name}", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    args = parser.parse_args()
    pins = {name: getattr(args, f"{name}_sha256") for name in names}
    try:
        captures = [pinned_capture(getattr(args, name), pins[name]) for name in names]
        report = reconcile(*captures)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        parser.exit(2, HOLD + "\n")
    print(json.dumps({**report, "source_sha256": pins}, indent=2))


if __name__ == "__main__":
    main()
