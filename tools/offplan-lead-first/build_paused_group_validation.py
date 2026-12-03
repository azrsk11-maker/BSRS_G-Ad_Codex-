"""Prepare a validate-only Search ad-group request and replay a saved response offline."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import csv
import json
from pathlib import Path

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_native_draft_readback import exact_fields
from check_native_paused_children import MAX_BYTES, paused_scope
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_group_type_readback import OPERATOR_GATES, read_pinned, verify as verify_baseline


SCHEMA = "bsre.offplan.paused-group-validation-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_VALIDATE_ONLY"
CAPTURE_FIELDS = {"schema", "source", "account_id", "changes_made", "started_at_utc", "completed_at_utc",
                  "request", "http_status", "response"}
HOLD = {**OPERATOR_GATES, "provider_validation_capture_matched": False, "provider_provenance_verified_here": False}


def validate_response(capture, account, request, baseline_end, now):
    exact_fields(capture, CAPTURE_FIELDS, "Expected the original validate-only response capture")
    require(capture["schema"] == SCHEMA and capture["source"] == SOURCE and capture["account_id"] == account
            and capture["changes_made"] is False, "Invalid validate-only capture scope")
    start = capture_time(capture["started_at_utc"])
    end = capture_time(capture["completed_at_utc"])
    require(baseline_end < start <= end <= now, "Validation must follow the complete original baseline")
    # Python equality would otherwise treat integer flags as booleans.
    require(json.dumps(capture["request"], sort_keys=True, allow_nan=False)
            == json.dumps(request, sort_keys=True, allow_nan=False), "Captured request differs from validate-only request")
    require(type(capture["http_status"]) is int and capture["http_status"] == 200,
            "Validate-only request did not succeed")
    require(capture["response"] in ({}, {"results": []}),
            "Validate-only response must contain no mutation results or errors")
    return end.strftime(CAPTURE_TIME_FORMAT)


def build(raw, scope, campaign_roster, *, csv_sha256, scope_sha256, roster_sha256, not_before, before, before_sha256,
          validation=None, validation_sha256=None, now=None):
    require(before is not None and valid_digest(before_sha256), "Expected a complete original before capture and SHA-256")
    require((validation is None) == (validation_sha256 is None)
            and (validation is None or valid_digest(validation_sha256)),
            "Expected the original validation capture and its SHA-256 together")
    now = datetime.now(timezone.utc) if now is None else now
    baseline = verify_baseline(raw, scope, campaign_roster, csv_sha256=csv_sha256, scope_sha256=scope_sha256,
                               roster_sha256=roster_sha256, not_before=not_before, before=before,
                               before_sha256=before_sha256, now=now)
    require(baseline["status"] == "MATCHED_EMPTY_PAUSED_GROUP_TYPE_BASELINE",
            "Expected a verified all-status empty group baseline")
    account, _, _, _, groups = paused_scope(scope, "groups")
    customer = account.replace("-", "")
    owner = f"customers/{customer}"
    operations = [{"create": {"campaign": f"{owner}/campaigns/{parent}", "name": name,
                              "status": "PAUSED", "type": "SEARCH_STANDARD"}} for parent, name in groups]
    request = {"method": "POST", "url": f"https://googleads.googleapis.com/v26/{owner}/adGroups:mutate",
               "body": {"validateOnly": True, "partialFailure": False, "operations": operations}}
    result = {**baseline, **HOLD, "status": "HELD_LOCAL_VALIDATE_ONLY", "request": request,
              "capture_schema": SCHEMA, "capture_source": SOURCE}
    if validation is None:
        return result
    completed = validate_response(validation, account, request, capture_time(baseline["latest_before_utc"]), now)
    return {**result, "status": "MATCHED_VALIDATE_ONLY_RESPONSE", "provider_validation_capture_matched": True,
            "validation_capture_sha256": validation_sha256.lower(), "validation_completed_utc": completed}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--csv", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--scope", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--campaign-roster", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--before", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--validation", nargs=2, metavar=("FILE", "SHA256"))
    args = parser.parse_args()
    try:
        csv_file, csv_pin = args.csv
        with Path(csv_file).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        scope, scope_pin = read_pinned(args.scope)
        roster, roster_pin = read_pinned(args.campaign_roster)
        before, before_pin = read_pinned(args.before)
        validation, validation_pin = read_pinned(args.validation) if args.validation is not None else (None, None)
        result = build(raw, scope, roster, csv_sha256=csv_pin, scope_sha256=scope_pin, roster_sha256=roster_pin,
                       not_before=args.not_before, before=before, before_sha256=before_pin,
                       validation=validation, validation_sha256=validation_pin)
    except (OSError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **HOLD}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
