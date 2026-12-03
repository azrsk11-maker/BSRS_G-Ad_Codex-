"""Report one reviewed Dubai intake day without opening any live system."""

import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from contact_outcomes import summarize_contact_events
from daily_delivery import summarize_delivery
from release_packet import instant, load_json
from reviewed_delivery_captures import project_delivery_captures
from reviewed_receiver_intake import project_receiver_intake
from reviewed_staff_contacts import project_staff_contacts
from staff_timing import DUBAI, TARGET_SECONDS, evidence_instant, rounded_up_seconds


REVIEW_SCHEMA = "bsre-daily-lead-operations-review-v1"
REPORT_SCHEMA = "bsre-daily-lead-operations-report-v1"
BACKLOG_REVIEW_SCHEMA = "bsre-daily-lead-operations-review-v2"
BACKLOG_REPORT_SCHEMA = "bsre-daily-lead-operations-report-v2"
BACKLOG_SECTION = "opening_backlog"
HANDOVER_SECTION = "private_first_attempt_handover"
HANDOVER_SCHEMA = "bsre-private-first-attempt-handover-v1"
SOURCE_ROOT = Path(__file__).resolve().parents[2]
SECTIONS = ("intake", "contacts", "delivery")
REVIEW_FIELDS = {
    "schema", "scope", "approval_ref", "source_ref", "dubai_date",
    "evidence_as_of_utc", "reviewed_at_utc", "valid_until_utc", "sources",
}
CASE_FIELDS = {"case_key", "accepted_event_key", "accepted_at_utc", "is_test"}
SHA256 = re.compile(r"[a-f0-9]{64}")
OPAQUE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}")


def exact_fields(value, keys):
    return isinstance(value, dict) and value.keys() == keys


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def require(condition):
    if not condition:
        raise ValueError("Daily operations evidence is invalid")


def dates(review, now_utc):
    day = date.fromisoformat(review["dubai_date"])
    require(day.isoformat() == review["dubai_date"])
    start = datetime.combine(day, time.min, DUBAI)
    end = start + timedelta(days=1)
    as_of = instant(review["evidence_as_of_utc"])
    reviewed = instant(review["reviewed_at_utc"])
    expires = instant(review["valid_until_utc"])
    require(end <= as_of <= reviewed <= instant(now_utc) < expires)
    return start, end


def read_review(path, approved_review_sha256, now_utc):
    require(matches(SHA256, approved_review_sha256))
    review = load_json(path, approved_review_sha256)
    require(exact_fields(review, REVIEW_FIELDS) and review["schema"] in (REVIEW_SCHEMA, BACKLOG_REVIEW_SCHEMA))
    require(review["scope"] in ("business", "fixture")
            and matches(OPAQUE_ID, review["approval_ref"]) and matches(OPAQUE_ID, review["source_ref"]))
    sources = review["sources"]
    expected_sources = set(SECTIONS)
    if review["schema"] == BACKLOG_REVIEW_SCHEMA:
        expected_sources.add(BACKLOG_SECTION)
    require(exact_fields(sources, expected_sources))
    for info in sources.values():
        require(exact_fields(info, {"complete", "sha256"}) and type(info["complete"]) is bool)
        require(matches(SHA256, info["sha256"]) if info["complete"] else info["sha256"] is None)
    return review, dates(review, now_utc)


def intake_cases(rows, start, end):
    if isinstance(rows, dict):
        rows = project_receiver_intake(rows)
    require(isinstance(rows, list) and len(rows) <= 10_000)
    cases = {}
    accepted_events = set()
    for row in rows:
        require(exact_fields(row, CASE_FIELDS) and matches(OPAQUE_ID, row["case_key"])
                and matches(OPAQUE_ID, row["accepted_event_key"]) and type(row["is_test"]) is bool)
        accepted = evidence_instant(row["accepted_at_utc"])
        require((start is None or start <= accepted) and accepted < end)
        key = row["case_key"]
        if key in cases:
            require(cases[key] == row)
            continue
        require(row["accepted_event_key"] not in accepted_events)
        cases[key] = row
        accepted_events.add(row["accepted_event_key"])
    return cases


def checked_contact_source(cases, source, as_of_utc, *, occurred_in=None, pending_at=None):
    rows = project_staff_contacts(cases, source, as_of_utc=as_of_utc) if isinstance(source, dict) else source
    summary = summarize_contact_events(cases, rows, as_of_utc, occurred_in=occurred_in, pending_at=pending_at)
    return summary, rows


def checked_delivery_source(cases, source, as_of_utc):
    rows = project_delivery_captures(cases, source) if isinstance(source, dict) else source
    return summarize_delivery(cases, rows, as_of_utc)


def summarize_opening_backlog(projection, day_cases, start, end, as_of_utc, *, pending_at=None):
    require(exact_fields(projection, {"cases", "contacts"}))
    prior = intake_cases(projection["cases"], None, start)
    day_events = {row["accepted_event_key"] for row in day_cases.values()}
    require(prior.keys().isdisjoint(day_cases))
    require(all(row["accepted_event_key"] not in day_events for row in prior.values()))
    summary, contact_rows = checked_contact_source(
        prior, projection["contacts"], as_of_utc, occurred_in=(start, end), pending_at=pending_at,
    )
    opening = summary["eligible_case_count"]
    remaining = summary["first_attempt_timing"]["missing_first_attempt_count"]
    counts = {
        "opening_cases_awaiting_first_attempt": opening,
        "opening_cases_first_attempted_in_day": opening - remaining,
        "opening_cases_still_awaiting_first_attempt_at_close": remaining,
    }
    return counts, contact_rows, summary.get("pending_for_handover")


def contact_sources_conflict(day_contacts, prior_contacts):
    day_event_ids = {row["event_id"] for row in day_contacts}
    day_occurrences = {(row["source_kind"], row["source_evidence_ref"]) for row in day_contacts}
    return any(row["event_id"] in day_event_ids
               or (row["source_kind"], row["source_evidence_ref"]) in day_occurrences
               for row in prior_contacts)


def empty_result():
    return {
        "schema": REPORT_SCHEMA, "status": "HOLD", "holds": {},
        "window": None, "review_sha256": None, "counts": dict.fromkeys(SECTIONS),
        "network_calls": 0, "production_writes": 0,
    }


def resolve_source(section, info, path, holds, calculate):
    if not info["complete"] or path is None:
        holds[section] = "COMPLETE_REVIEWED_SOURCE_REQUIRED"
        return None
    try:
        return calculate(load_json(path, info["sha256"]))
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        holds[section] = "SOURCE_BYTES_OR_EVIDENCE_INVALID"
        return None


def utc_text(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def daily_operations_report(review_path, approved_review_sha256, *, intake, contacts=None, delivery=None,
                            opening_backlog=None, now_utc, include_handover=False):
    """Approval and source completeness are established by the authorized operator."""
    result = empty_result()
    holds = result["holds"]
    handover = None
    if include_handover:
        handover = {
            "schema": HANDOVER_SCHEMA, "status": "HOLD",
            "review_sha256": None, "at_utc": None, "cases": None,
        }
        result[HANDOVER_SECTION] = handover
    try:
        review, (start, end) = read_review(review_path, approved_review_sha256, now_utc)
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        holds["review"] = "CURRENT_APPROVED_DAILY_REVIEW_REQUIRED"
        return result

    include_backlog = review["schema"] == BACKLOG_REVIEW_SCHEMA
    if not include_backlog and opening_backlog is not None:
        holds["review"] = "CURRENT_APPROVED_DAILY_BACKLOG_REVIEW_REQUIRED"
        return result
    if include_backlog:
        result["schema"] = BACKLOG_REPORT_SCHEMA
        result["counts"][BACKLOG_SECTION] = None
    pending_at = end if handover is not None and include_backlog else None
    if handover is not None:
        handover.update(review_sha256=approved_review_sha256, at_utc=utc_text(end))
    as_of_utc = review["evidence_as_of_utc"]
    result["review_sha256"] = approved_review_sha256
    result["window"] = {
        "dubai_date": review["dubai_date"], "timezone": "Asia/Dubai",
        "from_utc": utc_text(start), "to_utc": utc_text(end), "end_exclusive": True,
        "evidence_as_of_utc": as_of_utc,
    }
    sources = review["sources"]
    cases = resolve_source("intake", sources["intake"], intake, holds, lambda rows: intake_cases(rows, start, end))
    if cases is None:
        return result

    day_contacts = resolve_source("contacts", sources["contacts"], contacts, holds,
                                  lambda rows: checked_contact_source(cases, rows, as_of_utc, pending_at=pending_at))
    contact_counts, contact_rows = day_contacts if day_contacts is not None else (None, ())
    day_queue = contact_counts.pop("pending_for_handover", None) if contact_counts is not None else None
    counts = {
        "intake": {"accepted_enquiries": sum(not row["is_test"] for row in cases.values())},
        "contacts": contact_counts,
        "delivery": resolve_source("delivery", sources["delivery"], delivery, holds,
                                   lambda rows: checked_delivery_source(cases, rows, as_of_utc)),
    }
    if include_backlog:
        backlog = resolve_source(
            BACKLOG_SECTION, sources[BACKLOG_SECTION], opening_backlog, holds,
            lambda projection: summarize_opening_backlog(projection, cases, start, end, as_of_utc,
                                                           pending_at=pending_at),
        )
        backlog_counts, backlog_contacts, backlog_queue = backlog if backlog is not None else (None, (), None)
        counts[BACKLOG_SECTION] = backlog_counts
        if contact_sources_conflict(contact_rows, backlog_contacts):
            for section in ("contacts", BACKLOG_SECTION):
                counts[section] = None
                holds[section] = "CROSS_SOURCE_CONTACT_IDENTITY_CONFLICT"
        elif pending_at is not None and day_queue is not None and backlog_queue is not None:
            queue = [
                {"case_key": key, "staffed_seconds_elapsed": rounded_up_seconds(elapsed_ms),
                 "overdue": elapsed_ms > TARGET_SECONDS * 1000}
                for _, key, elapsed_ms in sorted(day_queue + backlog_queue)
            ]
            handover.update(status="SYNTHETIC_FIXTURE_ONLY" if review["scope"] == "fixture" else "REVIEWED_OFFLINE",
                            cases=queue)
    if review["scope"] == "fixture":
        result.update(status="SYNTHETIC_FIXTURE_ONLY", fixture_counts=counts)
    else:
        status = "PARTIAL_REVIEWED_EXTRACT" if holds else "CALCULATED_OFFLINE_REVIEWED_EXTRACT"
        result.update(status=status, counts=counts)
    return result


def write_private_handover(destination, handover):
    """Expose a complete file without replacing an earlier handover."""
    output = destination.parent.resolve() / destination.name
    if output.is_relative_to(SOURCE_ROOT):
        raise OSError("Private handover directory required")
    raw = (json.dumps(handover, sort_keys=True) + "\n").encode("utf-8")
    fd, name = tempfile.mkstemp(prefix=".bsre-handover-", suffix=".partial", dir=output.parent)
    staged = Path(name)
    published = False
    cleanup_required = False
    try:
        with os.fdopen(fd, "wb") as stream:
            if stream.write(raw) != len(raw):
                raise OSError("Incomplete handover write")
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(staged, output)
        else:
            os.link(staged, output)
        published = True
    finally:
        try:
            staged.unlink(missing_ok=True)
        except OSError:
            if not published:
                raise
            cleanup_required = True
    return cleanup_required


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("approved_review_sha256")
    parser.add_argument("--intake", required=True, type=Path)
    parser.add_argument("--contacts", type=Path)
    parser.add_argument("--delivery", type=Path)
    parser.add_argument("--opening-backlog", type=Path)
    parser.add_argument("--private-handover-output", type=Path, help="Create a new private first-attempt queue file")
    parser.add_argument("--now-utc", required=True)
    args = parser.parse_args()
    report = daily_operations_report(
        args.review, args.approved_review_sha256, intake=args.intake, contacts=args.contacts,
        delivery=args.delivery, opening_backlog=args.opening_backlog, now_utc=args.now_utc,
        include_handover=args.private_handover_output is not None,
    )
    held = bool(report["holds"])
    if args.private_handover_output is not None:
        handover = report.pop(HANDOVER_SECTION)
        held |= handover["status"] == "HOLD"
        try:
            cleanup_required = write_private_handover(args.private_handover_output, handover)
        except (OSError, RuntimeError, ValueError):
            print("PRIVATE_HANDOVER_OUTPUT_UNAVAILABLE", file=sys.stderr)
            return 2
        if cleanup_required:
            print("PRIVATE_HANDOVER_STAGING_CLEANUP_REQUIRED", file=sys.stderr)
    print(json.dumps(report, sort_keys=True))
    return 3 if held else 0


if __name__ == "__main__":
    raise SystemExit(main())
