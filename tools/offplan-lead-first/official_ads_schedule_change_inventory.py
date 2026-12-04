"""Verify original all-account Google Ads Search captures for a paused schedule change."""

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import require
from check_staffed_schedules import DAYS, SHIFT, ZONE, exact_week
from official_ads_automation_inventory import require_customer, verify_capture_scope
from official_ads_schedule_inventory import ACCOUNT, CUSTOMER, CRITERION_FIELDS, LIFECYCLE, as_clock
from release_review_budget_search import BUDGET_RESOURCE, positive_int64


SCHEMA = "bsre.offplan.schedule-change-inventory.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_ACCOUNT_SCHEDULE_SEARCH"
OWNER = f"customers/{CUSTOMER}"


def prepare_requests():
    return {
        "customer": search_request(CUSTOMER, "customer", ("id", "time_zone", "currency_code"),
                                   f"customer.id = {CUSTOMER}"),
        "roster": search_request(CUSTOMER, "campaign", ("id", "name", "status", "campaign_budget"),
                                 "campaign.status IN ('ENABLED', 'PAUSED', 'REMOVED')", attributed=(
                                     "customer.id", "campaign_budget.resource_name", "campaign_budget.amount_micros",
                                     "campaign_budget.total_amount_micros", "campaign_budget.period")),
        "schedule": search_request(CUSTOMER, "campaign_criterion", CRITERION_FIELDS,
                                   "campaign_criterion.type = 'AD_SCHEDULE' "
                                   "AND campaign_criterion.status IN ('ENABLED', 'PAUSED', 'REMOVED')",
                                   attributed=("customer.id", "campaign.id", "campaign.status")),
    }


def campaign_roster(rows, baseline):
    result = {}
    for row in rows:
        require_customer(row["customer"])
        campaign = row["campaign"]
        identity = str(positive_int64(campaign["id"]))
        resource = f"{OWNER}/campaigns/{identity}"
        require(identity in baseline and identity not in result
                and campaign.get("resourceName", resource) == resource
                and campaign["status"] in ("PAUSED", "REMOVED")
                and campaign["status"] == baseline[identity]["state"].upper(),
                "Campaign identity, paused/removed state, or roster completeness differs")
        name = campaign["name"]
        require(isinstance(name, str) and name and name == baseline[identity].get("campaign", name),
                "Saved campaign name differs")
        budget = campaign.get("campaignBudget")
        budget_fields = row.get("campaignBudget", {})
        require((budget is None and not budget_fields)
                or (isinstance(budget, str) and BUDGET_RESOURCE.fullmatch(budget)
                    and budget_fields["resourceName"] == budget), "Budget resource or assignment differs")
        result[identity] = (name, campaign["status"], budget, budget_fields)
    require(len(result) == 24 and result.keys() == baseline.keys(), "Complete 24-campaign roster required")
    return result


def schedule_inventory(rows, roster):
    result = {}
    for row in rows:
        require_customer(row["customer"])
        campaign = row["campaign"]
        identity = str(positive_int64(campaign["id"]))
        campaign_resource = f"{OWNER}/campaigns/{identity}"
        require(identity in roster and campaign["status"] == roster[identity][1]
                and campaign.get("resourceName", campaign_resource) == campaign_resource,
                "Schedule parent differs from the paused/removed roster")
        criterion = row["campaignCriterion"]
        criterion_id = positive_int64(criterion["criterionId"])
        resource = f"{OWNER}/campaignCriteria/{identity}~{criterion_id}"
        require(criterion["resourceName"] == resource and resource not in result
                and criterion["campaign"] == campaign_resource and criterion["type"] == "AD_SCHEDULE"
                and criterion["status"] in LIFECYCLE and criterion.get("negative", False) is False,
                "Schedule criterion identity, lifecycle, or polarity differs")
        slot = criterion["adSchedule"]
        day = slot["dayOfWeek"].title()
        start = as_clock(slot["startHour"], slot["startMinute"])
        end = as_clock(slot["endHour"], slot["endMinute"], end=True)
        modifier = criterion.get("bidModifier")
        require(day in DAYS and start < end and ("bidModifier" not in criterion
                or (type(modifier) in (int, float) and 0.1 <= modifier <= 10)), "Invalid schedule interval or modifier")
        result[resource] = (identity, criterion["status"], day, start, end, modifier)
    return result


def read_inventory(capture, digest, not_before, now, baseline, pools):
    verify_capture_scope(capture, digest, not_before, now, schema=SCHEMA, source=SOURCE, label="schedule change")
    requests = prepare_requests()
    require(capture["pages"].keys() == requests.keys(), "Expected customer, roster and account schedule searches")
    pages = {key: complete_rows(capture["pages"][key], request, require_field_mask=True)
             for key, request in requests.items()}
    require(len(pages["customer"]) == 1, "Expected exactly one advertiser time-zone row")
    customer = pages["customer"][0]["customer"]
    require_customer({key: customer[key] for key in ("id", "resourceName") if key in customer})
    require(customer["timeZone"] == ZONE and customer["currencyCode"] == "AED", "Advertiser time zone or currency differs")
    roster = campaign_roster(pages["roster"], baseline)
    for pool in pools.values():
        identity = pool["id"]
        _, status, budget, details = roster[identity]
        attached = {key for key, state in roster.items() if state[2] == budget and state[1] != "REMOVED"}
        require(status == "PAUSED" and attached == {identity} and details.get("period") == "DAILY"
                and positive_int64(details["amountMicros"]) == pool["average_daily_budget_AED"] * 1_000_000,
                "Five separate paused daily budget pools must match the reviewed amounts")
    return roster, schedule_inventory(pages["schedule"], roster)


def verify_preimage(rows, target_ids, uae, schedule_receipt):
    configured = [row for row in rows.values() if row[1] != "REMOVED"]
    view = schedule_receipt["provider_view"]
    expected_range = f"1 - {len(configured)} of {len(configured)}"
    require(len(configured) == 28 and view["complete_displayed_range"] == expected_range
            and view["displayed_named_schedule_campaign_count"] == len({row[0] for row in configured}) == 4,
            "Account configured schedule count changed from the preview baseline")
    require(not any(row[0] in target_ids for row in configured), "A target already has a configured schedule criterion")
    uae_rows = [row for row in configured if row[0] == uae]
    require(len(uae_rows) == len(DAYS)
            and {(state, day, start, end) for _, state, day, start, end, _ in uae_rows}
            == {("ENABLED", day, *SHIFT) for day in DAYS}, "Preserved UAE week differs")
    return len(configured)


def additions(before, after, target_ids):
    require(all(after.get(resource) == row for resource, row in before.items()),
            "An original schedule criterion changed or disappeared")
    added = {resource: after[resource] for resource in sorted(after.keys() - before.keys())}
    require(len(added) == len(target_ids) * len(DAYS) and {row[0] for row in added.values()} == target_ids,
            "Schedule additions differ from the four reviewed paused parents")
    for identity in target_ids:
        slots = [{"day": day, "start": start, "end": end, "bid_adjustment_percent": 0 if modifier == 1 else None}
                 for campaign, state, day, start, end, modifier in added.values()
                 if campaign == identity and state == "ENABLED"]
        require(exact_week(slots), "Added week must have seven enabled 10:00–19:00 Dubai intervals with neutral modifiers")
    return added
