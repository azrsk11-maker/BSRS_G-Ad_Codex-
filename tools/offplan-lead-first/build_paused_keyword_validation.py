"""Prepare a validate-only request for the exact paused purchase keyword review."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json

from ads_validate_only import validate_response
from check_ads_settings_readback import require
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_keyword_inventory import HELD, read_pinned, verify as verify_baseline
from purchase_keyword_review import reviewed_keyword_identities


SCHEMA = "bsre.offplan.paused-keyword-validation-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_KEYWORD_VALIDATE_ONLY"
HOLD = {**HELD, "provider_preview_verified": False, "import_readiness": "HOLD",
        "provider_validation_capture_matched": False, "provider_provenance_verified_here": False}


def build(scope, review, children, *, scope_sha256, review_sha256, child_pins, not_before, before, before_sha256,
          validation=None, validation_sha256=None, now=None):
    require(before is not None and valid_digest(before_sha256), "Expected a complete original before capture and SHA-256")
    require((validation is None) == (validation_sha256 is None)
            and (validation is None or valid_digest(validation_sha256)),
            "Expected the original validation capture and its SHA-256 together")
    now = datetime.now(timezone.utc) if now is None else now
    baseline = verify_baseline(scope, review, children, scope_sha256=scope_sha256, review_sha256=review_sha256,
                               child_pins=child_pins, not_before=not_before, before=before,
                               before_sha256=before_sha256, now=now)
    require(baseline["status"] == "MATCHED_EMPTY_PAUSED_KEYWORD_BASELINE",
            "Expected a verified all-status empty positive keyword baseline")
    account = baseline["account_id"]
    groups = {row["ad_group_id"]: row for row in scope["groups"]}
    identities = reviewed_keyword_identities(groups, review, review_sha256)
    owner = f"customers/{account.replace('-', '')}"
    operations = [{"create": {"adGroup": f"{owner}/adGroups/{group}", "status": "PAUSED", "negative": False,
                              "keyword": {"text": text, "matchType": match}}} for group, text, match in sorted(identities)]
    request = {"method": "POST", "url": f"https://googleads.googleapis.com/v26/{owner}/adGroupCriteria:mutate",
               "body": {"validateOnly": True, "partialFailure": False, "operations": operations}}
    result = {**baseline, **HOLD, "status": "HELD_LOCAL_VALIDATE_ONLY", "request": request,
              "capture_schema": SCHEMA, "capture_source": SOURCE}
    if validation is None:
        return result
    completed = validate_response(validation, account, request, capture_time(baseline["latest_before_utc"]), now,
                                  schema=SCHEMA, source=SOURCE)
    return {**result, "status": "MATCHED_VALIDATE_ONLY_RESPONSE", "provider_validation_capture_matched": True,
            "validation_capture_sha256": validation_sha256.lower(), "validation_completed_utc": completed}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--purchase-review", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--children", action="append", nargs=3, metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--before", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--validation", nargs=2, metavar=("FILE", "SHA256"))
    args = parser.parse_args()
    try:
        scope, scope_pin = read_pinned(args.scope)
        review, review_pin = read_pinned(args.purchase_review)
        children, pins = {}, {}
        for market, path, pin in args.children:
            require(market not in children, "Duplicate native group readback market")
            children[market], pins[market] = read_pinned((path, pin))
        before, before_pin = read_pinned(args.before)
        validation, validation_pin = read_pinned(args.validation) if args.validation is not None else (None, None)
        result = build(scope, review, children, scope_sha256=scope_pin, review_sha256=review_pin,
                       child_pins=pins, not_before=args.not_before, before=before, before_sha256=before_pin,
                       validation=validation, validation_sha256=validation_pin)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **HOLD}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
