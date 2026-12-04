"""Replay original v26 schedule rows for the five off-plan parents."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, read_plan, require
from check_official_ads_readback import ACCOUNT, CUSTOMER
from check_staffed_schedules import DAYS, SHIFT, ZONE, exact_week
from official_ads_automation_inventory import verify_capture_scope


SCHEMA = "bsre.offplan.ads-staffed-schedule-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_STAFFED_SCHEDULE_SEARCH"
MINUTE = {"ZERO": 0, "FIFTEEN": 15, "THIRTY": 30, "FORTY_FIVE": 45}
CRITERION_FIELDS = ("resource_name", "criterion_id", "campaign", "type", "status", "negative", "bid_modifier",
                    "ad_schedule.day_of_week", "ad_schedule.start_hour", "ad_schedule.start_minute",
                    "ad_schedule.end_hour", "ad_schedule.end_minute")
LIFECYCLE = {"ENABLED", "PAUSED", "REMOVED"}
REVIEW_ONLY = {"activation_authorized": False, "staff_capacity_verified": False}


def campaign_ids():
    plan, applied = read_plan()
    markets = {row["country_code"]: row for row in plan["markets"]}
    ids = {row["country"]: row["id"] for row in applied["campaigns"]}
    require(plan["account_id"] == applied["account_id"] == ACCOUNT and len(markets) == len(ids) == 5
            and set(ids) == set(markets) and len(set(ids.values())) == 5
            and all(re.fullmatch(r"[1-9][0-9]*", value) for value in ids.values())
            and all(market["schedule_timezone"] == ZONE
                    and market["schedule"] == f"{SHIFT[0]}-{SHIFT[1]} daily" for market in markets.values()),
            "Unexpected five-market schedule scope")
    return ids


def prepare_requests(markets=None, *, serving=False):
    ids = ", ".join(sorted((campaign_ids() if markets is None else markets).values()))
    criteria = f"customer.id = {CUSTOMER} AND campaign.id IN ({ids}) AND campaign_criterion.type = 'AD_SCHEDULE'"
    if serving:
        statuses = ", ".join(f"'{status}'" for status in sorted(LIFECYCLE))
        criteria += f" AND campaign_criterion.status IN ({statuses})"
    return {
        "time_zone": search_request(CUSTOMER, "customer", ("id", "time_zone"), f"customer.id = {CUSTOMER}"),
        "schedule": search_request(CUSTOMER, "campaign_criterion", CRITERION_FIELDS, criteria,
            attributed=("customer.id", "campaign.id", "campaign.status")),
    }


def as_clock(hour, minute, *, end=False):
    maximum_hour = 24 if end else 23
    require(type(hour) is int and 0 <= hour <= maximum_hour and minute in MINUTE
            and (hour != 24 or minute == "ZERO"), "Invalid Ads schedule clock")
    return f"{hour:02}:{MINUTE[minute]:02}"


def identity_matches(row, identifier, resource):
    return (isinstance(row, dict) and str(row.get("id")) == identifier
            and row.get("resourceName", resource) == resource)


def verify(capture, digest, not_before, *, now=None, enabled_ids=None):
    verify_capture_scope(capture, digest, not_before, now, schema=SCHEMA, source=SOURCE, label="staffed schedule")
    ids = campaign_ids()
    serving = enabled_ids is not None
    enabled = set(enabled_ids) if serving else set()
    require(not serving or (enabled and enabled <= set(ids.values())), "Unexpected serving schedule campaign set")
    requests = prepare_requests(ids, serving=serving)
    require(isinstance(capture["pages"], dict) and capture["pages"].keys() == requests.keys(),
            "Expected separate complete account time-zone and schedule searches")
    all_rows = {name: complete_rows(capture["pages"][name], request, require_field_mask=True)
                for name, request in requests.items()}
    customer = all_rows["time_zone"][0].get("customer") if len(all_rows["time_zone"]) == 1 else None
    owner = f"customers/{CUSTOMER}"
    require(identity_matches(customer, CUSTOMER, owner) and customer.get("timeZone") == ZONE,
            "Advertiser time zone is missing or differs from the approved Dubai schedule")
    active = {identifier: [] for identifier in ids.values()}
    resources = set()
    for row in all_rows["schedule"]:
        require(row.keys() == {"customer", "campaign", "campaignCriterion"}
                and identity_matches(row["customer"], CUSTOMER, owner), "Unexpected schedule row or advertiser")
        campaign = row["campaign"]
        require(isinstance(campaign, dict), "Expected campaign fields")
        campaign_id = str(campaign.get("id"))
        campaign_name = f"{owner}/campaigns/{campaign_id}"
        expected_status = "ENABLED" if campaign_id in enabled else "PAUSED"
        require(campaign_id in active and identity_matches(campaign, campaign_id, campaign_name)
                and campaign.get("status") == expected_status,
                "Schedule row has a different parent or serving status" if serving
                else "Schedule row has a different or non-paused parent")
        criterion = row["campaignCriterion"]
        require(isinstance(criterion, dict), "Expected campaign criterion fields")
        criterion_id = str(criterion.get("criterionId"))
        resource = f"{owner}/campaignCriteria/{campaign_id}~{criterion_id}"
        require(re.fullmatch(r"[1-9][0-9]*", criterion_id) and criterion.get("resourceName") == resource
                and resource not in resources and criterion.get("campaign") == campaign_name
                and criterion.get("type") == "AD_SCHEDULE" and criterion.get("status") in LIFECYCLE
                and criterion.get("negative", False) is False, "Unexpected, duplicate or negative schedule criterion")
        resources.add(resource)
        if criterion["status"] != "ENABLED":
            continue
        slot = criterion["adSchedule"]
        day = slot["dayOfWeek"].title()
        start = as_clock(slot["startHour"], slot["startMinute"])
        end = as_clock(slot["endHour"], slot["endMinute"], end=True)
        require(day in DAYS and start < end, "Schedule day or interval differs from the provider format")
        modifier = criterion.get("bidModifier")
        active[campaign_id].append({"day": day, "start": start, "end": end,
            "bid_adjustment_percent": 0 if type(modifier) in (int, float) and modifier == 1 else None})
    markets = []
    for country, identifier in ids.items():
        rows = active[identifier]
        state = "NO_ENABLED_SCHEDULE_ROWS" if not rows else "WEEKLY_DETAIL_DIFFERS"
        if exact_week(rows):
            state = "EXACT_WEEK_MATCHED"
        markets.append({"country": country, "campaign_id": identifier, "active_rows": len(rows), "state": state})
    return {"status": "SERVING_SCHEDULE_API_REVIEW" if serving else "PAUSED_SCHEDULE_API_REVIEW",
            "account_id": ACCOUNT, "account_time_zone": ZONE,
            "capture_sha256": digest, "observed_at_utc": capture["observed_at_utc"], "markets": markets,
            **REVIEW_ONLY}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="?")
    parser.add_argument("sha256", nargs="?")
    parser.add_argument("--not-before")
    parser.add_argument("--request", action="store_true", help="Print both read-only requests without sending them")
    parser.add_argument("--serving", action="store_true", help="With --request, include all schedule statuses")
    args = parser.parse_args()
    if args.request and not any((args.capture, args.sha256, args.not_before)):
        print(json.dumps(prepare_requests(serving=args.serving), indent=2))
        return 0
    if args.request or args.serving or not all((args.capture, args.sha256, args.not_before)):
        parser.error("Provide a capture, SHA-256 and --not-before, or use --request")
    try:
        result = verify(pinned_capture(args.capture, args.sha256), args.sha256.lower(), args.not_before)
    except (OSError, KeyError, TypeError, AttributeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **REVIEW_ONLY}))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if all(row["state"] == "EXACT_WEEK_MATCHED" for row in result["markets"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
