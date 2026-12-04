"""Prepare and reconcile the paused off-plan staffed week without sending Ads requests."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json

from ads_validate_only import validate_response
from check_ads_settings_readback import read_plan, require
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_group_type_readback import OPERATOR_GATES, read_pinned
from check_staffed_schedules import DAYS, SHIFT, ZONE, exact_week
from official_ads_schedule_change_inventory import additions, prepare_requests, read_inventory, verify_preimage
from official_ads_schedule_inventory import ACCOUNT, CUSTOMER, campaign_ids


ROSTER_REFERENCE_SHA256 = "85b3cb81ded7e1de4705ce5e0047ab71e9e3c4849f2009f0437f8cc38846de89"
SCHEDULE_REFERENCE_SHA256 = "f254e9dc1d86b7bcffa2db3e8a7bdd69af0ac21557bbe87100622472cc60e47a"
SCHEMA = "bsre.offplan.paused-schedule-validation-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_SCHEDULE_VALIDATE_ONLY"
HOLD = {**OPERATOR_GATES, "staff_capacity_verified": False, "provider_provenance_verified_here": False}
INTERNATIONAL = ("DE", "FR", "IN", "TW")


def reviewed_baseline(roster, roster_sha256, schedule, schedule_sha256):
    require(valid_digest(roster_sha256) and roster_sha256.lower() == ROSTER_REFERENCE_SHA256
            and valid_digest(schedule_sha256) and schedule_sha256.lower() == SCHEDULE_REFERENCE_SHA256,
            "Expected the exact reviewed account roster and schedule preimage references")
    plan, applied = read_plan()
    ids = campaign_ids()
    pools = {row["country"]: row for row in applied["campaigns"]}
    require(roster["account"]["id"] == schedule["account_id"] == plan["account_id"] == applied["account_id"] == ACCOUNT
            and set(ids) == {"AE", *INTERNATIONAL} == set(pools)
            and all(pools[country]["id"] == identifier for country, identifier in ids.items())
            and sum(row["average_daily_budget_AED"] for row in pools.values()) == 2500,
            "Reviewed Real Estate account, off-plan parent IDs or AED2,500 daily allocation differs")
    rows = roster["campaigns"]
    baseline = {row["campaign_id"]: row for row in rows}
    require(len(rows) == len(baseline) == 24 and roster["status_counts"] == {"paused": 21, "removed": 3, "enabled": 0}
            and all(baseline[identifier]["state"] == "Paused" for identifier in ids.values()),
            "Expected the exact complete paused and removed account roster")
    return ids, pools, baseline


def validation_request(ids):
    start, end = (int(clock.split(":")[0]) for clock in SHIFT)
    require(SHIFT == ("10:00", "19:00") and ZONE == "Asia/Dubai",
            "Expected the reviewed account-local staffed window")
    owner = f"customers/{CUSTOMER}"
    operations = [
        {"create": {"campaign": f"{owner}/campaigns/{ids[country]}",
                    "adSchedule": {"dayOfWeek": day.upper(), "startHour": start, "startMinute": "ZERO",
                                   "endHour": end, "endMinute": "ZERO"}}}
        for country in INTERNATIONAL for day in DAYS
    ]
    return {"method": "POST", "url": f"https://googleads.googleapis.com/v26/{owner}/campaignCriteria:mutate",
            "body": {"validateOnly": True, "partialFailure": False, "operations": operations}}


def build(roster, schedule, before, *, roster_sha256, schedule_sha256, before_sha256, not_before,
          validation=None, validation_sha256=None, after=None, after_sha256=None, now=None):
    require((validation is None) == (validation_sha256 is None)
            and (validation is None or valid_digest(validation_sha256)),
            "Expected the original schedule validation capture and its SHA-256 together")
    require((after is None) == (after_sha256 is None)
            and (after is None or (validation is not None and valid_digest(after_sha256))),
            "After Search requires its own SHA-256 and the original validation response")
    now = datetime.now(timezone.utc) if now is None else now
    ids, pools, baseline = reviewed_baseline(roster, roster_sha256, schedule, schedule_sha256)
    targets = {ids[country] for country in INTERNATIONAL}
    review_time = datetime.fromisoformat(schedule["observed_at_utc"])
    start = capture_time(not_before)
    require(review_time < start, "The original schedule Search must use a new current window")
    before_roster, before_rows = read_inventory(before, before_sha256, not_before, now, baseline, pools)
    count = verify_preimage(before_rows, targets, ids["AE"], schedule)
    uae_slots = [{"day": day, "start": opening, "end": closing,
                  "bid_adjustment_percent": 0 if modifier == 1 else None}
                 for parent, state, day, opening, closing, modifier in before_rows.values()
                 if parent == ids["AE"] and state == "ENABLED"]
    require(exact_week(uae_slots), "The protected UAE week must retain its exact neutral 10:00–19:00 schedule")
    request = validation_request(ids)
    result = {"status": "HELD_LOCAL_VALIDATE_ONLY", "account_id": ACCOUNT, "account_time_zone": ZONE,
              "provider_validation_capture_matched": False, "before_sha256": before_sha256.lower(),
              "roster_reference_sha256": roster_sha256.lower(), "schedule_reference_sha256": schedule_sha256.lower(),
              "protected_uae_campaign_id": ids["AE"], "configured_preimage_rows": count,
              "selected_markets": list(INTERNATIONAL), "proposed_intervals": len(request["body"]["operations"]),
              "request": request, "capture_schema": SCHEMA, "capture_source": SOURCE, **HOLD}
    if validation is None:
        return result
    completed = validate_response(validation, ACCOUNT, request, capture_time(before["observed_at_utc"]), now,
                                  schema=SCHEMA, source=SOURCE)
    result.update(status="MATCHED_VALIDATE_ONLY_RESPONSE", provider_validation_capture_matched=True,
                  validation_sha256=validation_sha256.lower(), validation_completed_utc=completed)
    if after is None:
        return result
    require(capture_time(completed) < capture_time(after["observed_at_utc"]),
            "The after Search must follow the completed validation")
    after_roster, after_rows = read_inventory(after, after_sha256, not_before, now, baseline, pools)
    require(before_roster == after_roster, "After Search changed a campaign state or its budget assignment")
    added = additions(before_rows, after_rows, targets)
    return {**result, "status": "MATCHED_PAUSED_SCHEDULE_DELTA", "after_sha256": after_sha256.lower(),
            "configured_after_rows": count + len(added), "added_criterion_resources": list(added)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--request", action="store_true", help="Print the three read-only original Search requests")
    for label in ("roster", "schedule", "before", "validation", "after"):
        parser.add_argument(f"--{label}", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    if args.request and not any((args.roster, args.schedule, args.before, args.validation, args.after, args.not_before)):
        print(json.dumps(prepare_requests(), indent=2))
        return 0
    if args.request or not all((args.roster, args.schedule, args.before, args.not_before)):
        parser.error("Provide --roster, --schedule, --before and --not-before, or use --request")
    try:
        roster, roster_pin = read_pinned(args.roster)
        schedule, schedule_pin = read_pinned(args.schedule)
        before, before_pin = read_pinned(args.before)
        validation, validation_pin = read_pinned(args.validation) if args.validation else (None, None)
        after, after_pin = read_pinned(args.after) if args.after else (None, None)
        result = build(roster, schedule, before, roster_sha256=roster_pin, schedule_sha256=schedule_pin,
                       before_sha256=before_pin, not_before=args.not_before, validation=validation,
                       validation_sha256=validation_pin, after=after, after_sha256=after_pin)
    except (OSError, KeyError, TypeError, AttributeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **HOLD}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
