"""Verify a saved Google Ads validate-only response without sending requests."""

import json

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_native_draft_readback import exact_fields
from check_offplan_ad_destinations import capture_time


CAPTURE_FIELDS = {"schema", "source", "account_id", "changes_made", "started_at_utc", "completed_at_utc",
                  "request", "http_status", "response"}


def validate_response(capture, account, request, baseline_end, now, *, schema, source):
    exact_fields(capture, CAPTURE_FIELDS, "Expected the original validate-only response capture")
    require(capture["schema"] == schema and capture["source"] == source and capture["account_id"] == account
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
