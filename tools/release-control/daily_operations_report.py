"""Report one reviewed Dubai intake day without opening any live system."""

import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import re

from contact_outcomes import summarize_contact_events
from daily_delivery import summarize_delivery
from release_packet import instant, load_json
from staff_timing import DUBAI


REVIEW_SCHEMA = "bsre-daily-lead-operations-review-v1"
REPORT_SCHEMA = "bsre-daily-lead-operations-report-v1"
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
    require(exact_fields(review, REVIEW_FIELDS) and review["schema"] == REVIEW_SCHEMA)
    require(review["scope"] in ("business", "fixture")
            and matches(OPAQUE_ID, review["approval_ref"]) and matches(OPAQUE_ID, review["source_ref"]))
    sources = review["sources"]
    require(exact_fields(sources, set(SECTIONS)))
    for info in sources.values():
        require(exact_fields(info, {"complete", "sha256"}) and type(info["complete"]) is bool)
        require(matches(SHA256, info["sha256"]) if info["complete"] else info["sha256"] is None)
    return review, dates(review, now_utc)


def intake_cases(rows, start, end):
    require(isinstance(rows, list) and len(rows) <= 10_000)
    cases = {}
    accepted_events = set()
    for row in rows:
        require(exact_fields(row, CASE_FIELDS) and matches(OPAQUE_ID, row["case_key"])
                and matches(OPAQUE_ID, row["accepted_event_key"]) and type(row["is_test"]) is bool)
        require(start <= instant(row["accepted_at_utc"]) < end)
        key = row["case_key"]
        if key in cases:
            require(cases[key] == row)
            continue
        require(row["accepted_event_key"] not in accepted_events)
        cases[key] = row
        accepted_events.add(row["accepted_event_key"])
    return cases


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


def daily_operations_report(review_path, approved_review_sha256, *, intake, contacts=None, delivery=None, now_utc):
    """Approval and source completeness are established by the authorized operator."""
    result = empty_result()
    holds = result["holds"]
    try:
        review, (start, end) = read_review(review_path, approved_review_sha256, now_utc)
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        holds["review"] = "CURRENT_APPROVED_DAILY_REVIEW_REQUIRED"
        return result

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

    counts = {
        "intake": {"accepted_enquiries": sum(not row["is_test"] for row in cases.values())},
        "contacts": resolve_source("contacts", sources["contacts"], contacts, holds,
                                   lambda rows: summarize_contact_events(cases, rows, as_of_utc)),
        "delivery": resolve_source("delivery", sources["delivery"], delivery, holds,
                                   lambda rows: summarize_delivery(cases, rows, as_of_utc)),
    }
    if review["scope"] == "fixture":
        result.update(status="SYNTHETIC_FIXTURE_ONLY", fixture_counts=counts)
    else:
        status = "PARTIAL_REVIEWED_EXTRACT" if holds else "CALCULATED_OFFLINE_REVIEWED_EXTRACT"
        result.update(status=status, counts=counts)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("approved_review_sha256")
    parser.add_argument("--intake", required=True, type=Path)
    parser.add_argument("--contacts", type=Path)
    parser.add_argument("--delivery", type=Path)
    parser.add_argument("--now-utc", required=True)
    args = parser.parse_args()
    report = daily_operations_report(
        args.review, args.approved_review_sha256, intake=args.intake, contacts=args.contacts,
        delivery=args.delivery, now_utc=args.now_utc,
    )
    print(json.dumps(report, sort_keys=True))
    return 3 if report["holds"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
