"""Compare bounded, private receipt projections for a pending WordPress capture."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re

from daily_delivery import is_opaque_id, require
from release_packet import load_json


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{3})?Z")
RECEIPT_FIELDS = {"lead_id", "event_id", "accepted_at_utc"}
MAX_ROWS_PER_SOURCE = 32


def matches_uuid(value):
    return isinstance(value, str) and UUID.fullmatch(value) is not None


def check_fields(value, fields, code):
    require(isinstance(value, dict) and value.keys() == fields, code)


def receipt_time(value):
    require(isinstance(value, str) and UTC.fullmatch(value) is not None, "INVALID_UTC_RECEIPT_TIME")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_receipt(row, cutoff):
    for field, prefix in (("lead_id", "BSRE-"), ("event_id", "evt_")):
        value = row[field]
        require(isinstance(value, str) and value.startswith(prefix) and matches_uuid(value[len(prefix):]),
                "INVALID_RECEIPT_ID")
    require(receipt_time(row["accepted_at_utc"]) <= cutoff, "RECEIPT_AFTER_OBSERVATION")


def compare_sources(snapshot):
    """Match one aborted request, allowing for an acknowledgement lost after commit."""
    check_fields(snapshot, {"schema", "observed_at_utc", "capture", "lead_sheet", "marketing_inbox"},
                 "INVALID_RECOVERY_SNAPSHOT")
    require(snapshot["schema"] == "bsre-first-rollback-delivery-v1", "INVALID_RECOVERY_SCHEMA")
    cutoff = receipt_time(snapshot["observed_at_utc"])
    capture = snapshot["capture"]
    check_fields(capture, {"request_id", "state", "delivery_pending", "lead_id", "event_id"},
                 "INVALID_CAPTURE_FIELDS")
    require(matches_uuid(capture["request_id"]) and capture["state"] == "STAGED"
            and type(capture["delivery_pending"]) is int and capture["delivery_pending"] == 1
            and capture["lead_id"] == capture["event_id"] == "", "EXPECTED_UNLINKED_PENDING_CAPTURE")
    rows = snapshot["lead_sheet"]
    messages = snapshot["marketing_inbox"]
    for source in (rows, messages):
        require(isinstance(source, list) and len(source) <= MAX_ROWS_PER_SOURCE, "INVALID_SOURCE_COUNT")
    for row in rows:
        check_fields(row, RECEIPT_FIELDS | {"request_id"}, "INVALID_LEAD_SHEET_FIELDS")
        require(row["request_id"] == capture["request_id"], "LEAD_SHEET_REQUEST_MISMATCH")
        check_receipt(row, cutoff)
    for message in messages:
        check_fields(message, RECEIPT_FIELDS | {"message_ref", "observed_at_utc"}, "INVALID_MARKETING_INBOX_FIELDS")
        require(is_opaque_id(message["message_ref"]), "INVALID_MAIL_REFERENCE")
        check_receipt(message, cutoff)
        require(receipt_time(message["accepted_at_utc"]) <= receipt_time(message["observed_at_utc"]) <= cutoff,
                "INVALID_MAIL_OBSERVATION_WINDOW")

    if not rows:
        status = "RECEIVER_ROW_NOT_OBSERVED_HOLD"
    elif len(rows) != 1:
        status = "MULTIPLE_RECEIVER_ROWS_HOLD"
    elif not messages:
        status = "RECEIVER_COMMITTED_INBOX_UNVERIFIED"
    elif len(messages) != 1:
        status = "MULTIPLE_INBOX_OBSERVATIONS_HOLD"
    elif any(rows[0][field] != messages[0][field] for field in RECEIPT_FIELDS):
        status = "INBOX_RECEIPT_MISMATCH_HOLD"
    else:
        status = "ONE_RECEIVER_AND_ONE_INBOX_RECEIPT_MATCH"

    return {"scope": "SUPPLIED_RECEIPT_PROJECTIONS", "status": status, "receiver_rows": len(rows),
            "inbox_observations": len(messages), "wordpress_capture_linked": False,
            "source_custody_verified": False, "reentry_authorized": False, "release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("snapshot_sha256")
    args = parser.parse_args()
    try:
        result = compare_sources(load_json(args.snapshot, args.snapshot_sha256))
    except (OSError, ValueError):
        parser.exit(2, "Invalid or unverified recovery snapshot. Preserve the original request.\n")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "ONE_RECEIVER_AND_ONE_INBOX_RECEIPT_MATCH" else 3


if __name__ == "__main__":
    raise SystemExit(main())
