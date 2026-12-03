"""Verify reviewed Ads readbacks without performing account operations."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import re

from check_ads_settings_readback import (CAPTURE_TIME_FORMAT, SCHEDULES, check_visible_search_settings, read_plan,
                                         roster, verify as verify_account_settings)
from check_offplan_activation_scope import MATCHED, PROTECTED_CHILD_STATES, STAGED_CHILD_CAPTURE, selected_groups
from check_offplan_ad_destinations import DUBAI, HELD_GATES, LOCALES, SITE, capture_time, check_review, valid_digest
from check_staffed_schedules import ZONE, exact_week
from official_ads_schedule_inventory import verify as verify_schedule_search
from release_review_budget_search import (
    BUDGET_SCHEMA, BUDGET_SOURCE, PAUSED_BUDGET_SEARCH, check_budget_assignments, verify_budget_search,
)


ADS_RECEIPT_DOCUMENTS = ("ads_scope", "ads_staged", "ads_destination_review", "ads_destinations", "ads_schedule",
                         "ads_budget_assignments")
ADS_DOCUMENTS = (*ADS_RECEIPT_DOCUMENTS, "ads_account_settings", "ads_account_reference", "ads_campaign_details")
SERVING_CAMPAIGN_DETAILS_DOCUMENT = "ads_serving_campaign_details"
STAGED_CHILDREN_DOCUMENT = "ads_staged_ad_groups"
PAUSED_SCHEDULE_SEARCH = "ads_schedule_search"
ADS_ACCOUNT_ROSTER_INVALID = "ADS_ACCOUNT_ROSTER_INVALID"
ADS_CAMPAIGN_DETAIL_INVALID = "ADS_CAMPAIGN_DETAIL_INVALID"
ADS_CAMPAIGN_GEOGRAPHY_INVALID = "ADS_CAMPAIGN_GEOGRAPHY_INVALID"
CAMPAIGN_DETAIL_SCHEMA = "bsre.offplan.campaign-detail-readback.v2"
CAMPAIGN_DETAIL_CAPTURE_METHOD = (
    "Authenticated Google Ads Campaigns > Settings, individual Search campaign; direct UI observation"
)
PRESENCE_TARGET_OPTION = "Presence: People in or regularly in your included locations"
LOCATIONS_VIEW_SOURCE = "AUTHENTICATED_GOOGLE_ADS_LOCATIONS_VIEW"
EXCLUSIONS_VIEW_SOURCE = "AUTHENTICATED_GOOGLE_ADS_LOCATION_EXCLUSIONS_VIEW"
GEO_REFERENCE = Path(__file__).with_name("global-localization") / "GOOGLE-GEO-REFERENCE.json"
STAGED_FIELDS = {
    "status", "scope_match", "launch_authorized", "stage", "account_id", "campaigns_compared",
    "scope_sha256", "reference_sha256", "settings_capture_sha256", "earliest_readback_utc", "latest_readback_utc",
    "selected_markets", "child_readback_markets", "configured_daily_budget_aed", "enabled_daily_budget_aed",
    "uae_resale_ad_group_state", "actual_serving_verified", "staffed_weekly_schedule_verified",
}
DESTINATION_FIELDS = {
    "status", "configured_ad_destinations_verified", "account_id", "not_before_utc", "latest_ad_readback_utc",
    "capture_sha256", "review_sha256", "scope_sha256", "staged_sha256", "selected_groups", "ad_rows_compared",
    "reviewed_ads_matched", *HELD_GATES,
}
SCHEDULE_FIELDS = {
    "status", "launch_readiness", "launch_authorized", "account_id", "planned_schedule_time_zone",
    "capture_sha256", "captured_at_utc", "reference_sha256", "weekly_detail_evidence",
    "paused_or_removed_campaign_count", "average_daily_budget_aed", "weekly_detail_supplied",
    "reviewed_week", "campaigns",
}


def require(condition, code):
    if not condition:
        raise ValueError(code)


def equal_count(value, expected):
    return type(value) is int and value == expected


def pin(value):
    return valid_digest(value) and value == value.lower()


def format_utc_milliseconds(observed):
    return observed.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def read_time(value, *, allow_milliseconds=False):
    try:
        if allow_milliseconds and isinstance(value, str) and len(value) == 24 and value.endswith("Z"):
            observed = datetime.fromisoformat(value[:-1] + "+00:00")
            if format_utc_milliseconds(observed) == value:
                return observed
        return capture_time(value)
    except ValueError:
        raise ValueError("ADS_READBACK_WINDOW_INVALID") from None


def _planned_scope(scope):
    try:
        plan, applied = read_plan()
        account = plan["account_id"]
        markets = {row["country_code"]: row for row in plan["markets"]}
        pools = {row["country"]: row for row in applied["campaigns"]}
        require(account == applied["account_id"] and markets.keys() == pools.keys() == LOCALES.keys()
                and len(plan["markets"]) == len(applied["campaigns"]) == len(pools)
                and len({pool["id"] for pool in pools.values()}) == len(pools), "invalid account plan")
        require(all(type(pool["average_daily_budget_AED"]) is int and pool["average_daily_budget_AED"] > 0
                    and pool["average_daily_budget_AED"] == markets[country]["daily_average_budget_aed"]
                    and pool["status"] == "Paused" for country, pool in pools.items()), "invalid applied pools")
        configured = sum(pool["average_daily_budget_AED"] for pool in pools.values())
        require(configured == plan["aggregate_average_daily_budget_aed"]
                == applied["aggregate_offplan_average_daily_budget_AED"] == 2500, "invalid configured budget")
        uae_group = markets["AE"]["offplan_ad_group_id"]
        resale_group = plan["resale_ad_group_keep_paused"]
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise ValueError("ADS_FIXED_POOL_PLAN_INVALID") from None
    try:
        selected = selected_groups(scope, account, pools, uae_group, resale_group)
    except (KeyError, TypeError, ValueError):
        raise ValueError("ADS_REVIEWED_SCOPE_INVALID") from None
    return account, pools, selected, configured, markets


def planned_scope(scope):
    account, pools, selected, configured, _ = _planned_scope(scope)
    return account, pools, selected, configured


def check_staged(staged, scope_pin, account, selected, configured):
    child_pins = {PROTECTED_CHILD_STATES, STAGED_CHILD_CAPTURE}
    require((staged.keys() == STAGED_FIELDS
             or staged.keys() == STAGED_FIELDS | child_pins and all(pin(staged[key]) for key in child_pins))
            and staged["status"] == MATCHED and staged["stage"] == "staged"
            and staged["scope_match"] is True and staged["launch_authorized"] is False
            and staged["account_id"] == account and staged["scope_sha256"] == scope_pin
            and staged["selected_markets"] == sorted(selected)
            and staged["child_readback_markets"] == sorted(selected.keys() | {"AE"})
            and equal_count(staged["campaigns_compared"], 24)
            and equal_count(staged["configured_daily_budget_aed"], configured)
            and equal_count(staged["enabled_daily_budget_aed"], 0)
            and staged["uae_resale_ad_group_state"] == "Paused"
            and staged["actual_serving_verified"] is False and staged["staffed_weekly_schedule_verified"] is False
            and pin(staged["settings_capture_sha256"]) and pin(staged["reference_sha256"])
            and staged["settings_capture_sha256"] != staged["reference_sha256"], "ADS_STAGED_RECEIPT_INVALID")
    return read_time(staged["earliest_readback_utc"]), read_time(staged["latest_readback_utc"])


def check_destinations(receipt, review, pins, account, groups, not_before):
    try:
        reviewed = check_review(review, account, pins["ads_scope"], groups)
    except (KeyError, TypeError, ValueError):
        raise ValueError("ADS_DESTINATION_REVIEW_INVALID") from None
    require(receipt.keys() == DESTINATION_FIELDS
            and receipt["status"] == "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS"
            and receipt["configured_ad_destinations_verified"] is True and receipt["account_id"] == account
            and receipt["scope_sha256"] == pins["ads_scope"] and receipt["review_sha256"] == pins["ads_destination_review"]
            and receipt["staged_sha256"] == pins["ads_staged"] and pin(receipt["capture_sha256"])
            and equal_count(receipt["selected_groups"], len(groups))
            and equal_count(receipt["reviewed_ads_matched"], len(reviewed))
            and type(receipt["ad_rows_compared"]) is int and receipt["ad_rows_compared"] >= len(reviewed)
            and all(receipt[field] is False for field in HELD_GATES), "ADS_DESTINATION_RECEIPT_INVALID")
    require(read_time(receipt["not_before_utc"]) == not_before, "ADS_READBACK_WINDOW_INVALID")
    routes = {row["final_url"][len(SITE):]: {"country": row["country"], "locale": row["locale"]}
              for row in reviewed.values()}
    return dict(sorted(routes.items())), read_time(receipt["latest_ad_readback_utc"])


def check_schedule(schedule, staged, account, pools, selected, configured, not_before):
    require(schedule.keys() == SCHEDULE_FIELDS and schedule["status"] == "PAUSED_SCHEDULE_REVIEW"
            and schedule["launch_readiness"] == "HOLD" and schedule["launch_authorized"] is False
            and schedule["account_id"] == account and schedule["planned_schedule_time_zone"] == ZONE
            and schedule["capture_sha256"] == staged["settings_capture_sha256"]
            and schedule["reference_sha256"] == staged["reference_sha256"]
            and equal_count(schedule["paused_or_removed_campaign_count"], 24)
            and equal_count(schedule["average_daily_budget_aed"], configured)
            and schedule["weekly_detail_supplied"] is True, "ADS_SCHEDULE_RECEIPT_INVALID")
    detail = schedule["weekly_detail_evidence"]
    require(isinstance(detail, dict) and detail.keys() == {
        "detail_sha256", "original_source_sha256", "not_before_utc", "captured_at_utc",
    } and pin(detail["detail_sha256"]) and pin(detail["original_source_sha256"]),
        "ADS_SCHEDULE_RECEIPT_INVALID")
    try:
        expected_week = exact_week(schedule["reviewed_week"])
    except (KeyError, TypeError, ValueError):
        expected_week = False
    require(expected_week, "ADS_SCHEDULE_RECEIPT_INVALID")
    rows = schedule["campaigns"]
    require(isinstance(rows, list) and len(rows) == len(pools), "ADS_SCHEDULE_RECEIPT_INVALID")
    seen = set()
    for row in rows:
        require(isinstance(row, dict) and row.keys() == {"country", "campaign_id", "state", "observed_schedule"}
                and isinstance(row["country"], str) and row["country"] in pools and row["country"] not in seen,
                "ADS_SCHEDULE_RECEIPT_INVALID")
        country = row["country"]
        state = row["state"]
        observed = row["observed_schedule"]
        require(row["campaign_id"] == pools[country]["id"] and isinstance(observed, str) and bool(observed)
                and state in ("EXACT_WEEK_MATCHED", "GRID_OR_WEEKLY_DETAIL_DIFFERS"),
                "ADS_SCHEDULE_RECEIPT_INVALID")
        require(state != "EXACT_WEEK_MATCHED" or observed == SCHEDULES["10:00-19:00 daily"],
                "ADS_SCHEDULE_RECEIPT_INVALID")
        require(country not in selected or state == "EXACT_WEEK_MATCHED", "ADS_SELECTED_SCHEDULE_NOT_MATCHED")
        seen.add(country)
    require(read_time(detail["not_before_utc"]) == not_before, "ADS_READBACK_WINDOW_INVALID")
    return read_time(schedule["captured_at_utc"]), read_time(detail["captured_at_utc"])


def check_account_roster(documents, pins, staged, settings_at, not_before):
    current = documents.get("ads_account_settings")
    reference = documents.get("ads_account_reference")
    require(isinstance(current, dict) and isinstance(reference, dict)
            and pins.get("ads_account_settings") == staged["settings_capture_sha256"]
            and pins.get("ads_account_reference") == staged["reference_sha256"], ADS_ACCOUNT_ROSTER_INVALID)
    try:
        verify_account_settings(current, reference)
        current_at = read_time(current["captured_at_utc"])
        reference_at = read_time(reference["captured_at_utc"])
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise ValueError(ADS_ACCOUNT_ROSTER_INVALID) from None
    require(current_at == settings_at and reference_at < not_before, "ADS_READBACK_WINDOW_INVALID")
    return current["campaigns"]


def campaign_detail_rows(details):
    require(isinstance(details, dict) and details.keys() == {
        "schema", "account_id", "scope_sha256", "settings_capture_sha256", "campaigns", "geography",
    } and details["schema"] == CAMPAIGN_DETAIL_SCHEMA
            and isinstance(details["account_id"], str)
            and pin(details["scope_sha256"]) and pin(details["settings_capture_sha256"]), ADS_CAMPAIGN_DETAIL_INVALID)
    rows = details["campaigns"]
    require(isinstance(rows, dict) and rows and rows.keys() <= LOCALES.keys()
            and all(isinstance(row, dict) and "captured_at_utc" in row for row in rows.values()),
            ADS_CAMPAIGN_DETAIL_INVALID)
    return rows


def campaign_geography_views(details):
    geography = details["geography"]
    require(isinstance(geography, dict) and geography.keys() == {"locations", "exclusions"}
            and all(isinstance(view, dict) for view in geography.values()), ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    return geography["locations"], geography["exclusions"]


def latest_campaign_detail_time(details):
    """Return the last Settings or geography observation in the campaign detail document."""
    campaigns = campaign_detail_rows(details)
    settings_at = [read_time(row.get("captured_at_utc")) for row in campaigns.values()]
    locations_at = [read_time(view.get("captured_at_utc"), allow_milliseconds=True)
                    for view in campaign_geography_views(details)]
    return max(*settings_at, *locations_at)


def location_rows(view, source, account, names, selected_names):
    require(view.keys() == {"source", "account_id", "campaign_filter", "campaign_status", "ad_group_status",
                            "other_filters", "captured_at_utc", "view_total", "rows"}
            and view["source"] == source and view["account_id"] == account
            and view["campaign_filter"] == view["campaign_status"] == view["ad_group_status"] == "All"
            and view["other_filters"] == [] and isinstance(view["rows"], list)
            and equal_count(view["view_total"], len(view["rows"])), ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    by_campaign = {name: [] for name in selected_names}
    for row in view["rows"]:
        require(isinstance(row, dict) and {"name", "campaign_name"} <= row.keys()
                <= {"name", "campaign_name", "target_type", "criterion_id"}
                and all(isinstance(value, str) and value.strip() == value and value for value in row.values())
                and row["campaign_name"] in names
                and ("criterion_id" not in row or re.fullmatch(r"[1-9][0-9]*", row["criterion_id"])),
                ADS_CAMPAIGN_GEOGRAPHY_INVALID)
        if row["campaign_name"] in by_campaign:
            by_campaign[row["campaign_name"]].append(row)
    return by_campaign


def matches_location(row, reference):
    return (row["name"] == reference["catalogue_name"]
            and row.get("target_type", reference["target_type"]) == reference["target_type"]
            and row.get("criterion_id", reference["criteria_id"]) == reference["criteria_id"])


def check_campaign_geography(details, account, settings_rows, selected_pools):
    locations, exclusions = campaign_geography_views(details)
    names = [row.get("campaign_name") for row in settings_rows]
    require(all(isinstance(name, str) and name for name in names), ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    ids_by_name = {row["campaign_name"]: row["campaign_id"] for row in settings_rows}
    selected_names = {pool["name"] for pool in selected_pools.values()}
    require(all(names.count(pool["name"]) == 1 and ids_by_name[pool["name"]] == pool["id"]
                for pool in selected_pools.values()), ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    included = location_rows(locations, LOCATIONS_VIEW_SOURCE, account, ids_by_name, selected_names)
    excluded = location_rows(exclusions, EXCLUSIONS_VIEW_SOURCE, account, ids_by_name, selected_names)
    reference = json.loads(GEO_REFERENCE.read_bytes())
    targets = {row["code"]: row for row in reference["planned_markets"]}
    required_exclusions = reference["planned_exclusions"]
    require(reference["account_id"] == account and targets.keys() >= selected_pools.keys()
            and {row["code"] for row in required_exclusions} == {"BD", "PK"}, ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    for country, pool in selected_pools.items():
        name = pool["name"]
        target = targets[country]
        require(len(included[name]) == 1 and matches_location(included[name][0], target)
                and len(excluded[name]) == len(required_exclusions)
                and all(any(matches_location(location, required) for location in excluded[name])
                        for required in required_exclusions), ADS_CAMPAIGN_GEOGRAPHY_INVALID)
    return (read_time(locations["captured_at_utc"], allow_milliseconds=True),
            read_time(exclusions["captured_at_utc"], allow_milliseconds=True))


def check_campaign_details(details, pins, receipt, account, settings_rows, pools, selected, markets, not_before, now,
                           *, serving_settings_at=None):
    serving = serving_settings_at is not None
    detail_document = SERVING_CAMPAIGN_DETAILS_DOCUMENT if serving else "ads_campaign_details"
    expected_status = "Enabled" if serving else "Paused"
    rows = campaign_detail_rows(details)
    require(pin(pins.get(detail_document)) and details["account_id"] == account
            and details["scope_sha256"] == pins["ads_scope"]
            and details["settings_capture_sha256"] == receipt["settings_capture_sha256"]
            and rows.keys() == selected.keys(), ADS_CAMPAIGN_DETAIL_INVALID)
    observed_times = []
    for country, row in rows.items():
        pool, market = pools[country], markets[country]
        bidding, geography = row.get("bidding"), row.get("geography")
        banner = row.get("no_ads_running_banner")
        require(row.get("account_id") == account and row.get("campaign_id") == pool["id"]
                and row.get("campaign_name") == pool["name"] == market["campaign_name"]
                and equal_count(row.get("average_daily_budget_aed"), pool["average_daily_budget_AED"])
                and row.get("campaign_type") == "Search" and row.get("status_display") == expected_status
                and row.get("capture_method") == CAMPAIGN_DETAIL_CAPTURE_METHOD
                and (type(banner) is bool if serving else banner is True)
                and equal_count(row.get("provider_config_writes"), 0),
                ADS_CAMPAIGN_DETAIL_INVALID)
        require(isinstance(bidding, dict) and bidding.get("strategy") == market["bidding_label"]
                and bidding.get("maximum_cpc_enabled") is True
                and type(market["max_cpc_aed"]) is int and market["max_cpc_aed"] > 0
                and equal_count(bidding.get("maximum_cpc_aed"), market["max_cpc_aed"])
                and isinstance(geography, dict) and geography.get("location") == market["country_name"]
                and market["location_option"] == "PRESENCE_OR_REGULARLY_IN"
                and geography.get("target_option") == PRESENCE_TARGET_OPTION, ADS_CAMPAIGN_DETAIL_INVALID)
        observed_times.append(read_time(row["captured_at_utc"], allow_milliseconds=serving))
    selected_pools = {country: pools[country] for country in selected}
    observed_times.extend(check_campaign_geography(details, account, settings_rows, selected_pools))
    require(all(not_before <= observed <= now for observed in observed_times), "ADS_READBACK_WINDOW_INVALID")
    if serving:
        require(serving_settings_at < min(observed_times), "ADS_READBACK_WINDOW_INVALID")
    return max(observed_times)


def verify_serving_campaign_details(documents, pins, *, not_before, now):
    """Check enabled campaign settings and complete native location tables in the serving window."""
    settings_name = "ads_serving_account_settings"
    require(all(pin(pins.get(name)) for name in ("ads_scope", settings_name, SERVING_CAMPAIGN_DETAILS_DOCUMENT)),
            ADS_CAMPAIGN_DETAIL_INVALID)
    account, pools, selected, _, markets = _planned_scope(documents.get("ads_scope"))
    serving, settings = documents.get("ads_serving"), documents.get(settings_name)
    require(isinstance(serving, dict) and serving.get("status") == MATCHED and serving.get("stage") == "serving"
            and serving.get("scope_match") is True and serving.get("launch_authorized") is False
            and serving.get("account_id") == account and serving.get("scope_sha256") == pins["ads_scope"]
            and serving.get("selected_markets") == sorted(selected)
            and serving.get("settings_capture_sha256") == pins[settings_name], ADS_CAMPAIGN_DETAIL_INVALID)
    require(isinstance(settings, dict), ADS_ACCOUNT_ROSTER_INVALID)
    try:
        by_id = roster(settings, account, enabled_campaign_ids={pools[country]["id"] for country in selected})
        for country in selected:
            check_visible_search_settings(by_id[pools[country]["id"]], markets[country])
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError(ADS_ACCOUNT_ROSTER_INVALID) from None
    settings_at = read_time(settings["captured_at_utc"])
    return check_campaign_details(documents.get(SERVING_CAMPAIGN_DETAILS_DOCUMENT), pins, serving,
                                  account, list(by_id.values()), pools, selected, markets, not_before, now,
                                  serving_settings_at=settings_at)


def verify_ads_evidence(documents, pins, *, not_before, now, require_native_budget=False):
    """Join readback receipts and recheck the underlying account Settings captures."""
    require(isinstance(documents, dict) and isinstance(pins, dict)
            and all(isinstance(documents.get(name), dict) and pin(pins.get(name)) for name in ADS_RECEIPT_DOCUMENTS),
            "ADS_REVIEWED_DOCUMENTS_REQUIRED")
    require(all(isinstance(value, datetime) and value.utcoffset() == timedelta(0) for value in (not_before, now))
            and not_before <= now and not_before.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "ADS_READBACK_WINDOW_INVALID")
    account, pools, selected, configured, markets = _planned_scope(documents["ads_scope"])
    groups = {group: (country, pools[country]["id"]) for country, ids in selected.items() for group in ids}
    staged = documents["ads_staged"]
    first_staged_at, staged_at = check_staged(staged, pins["ads_scope"], account, selected, configured)
    destinations = documents["ads_destinations"]
    routes, latest_ad = check_destinations(destinations, documents["ads_destination_review"],
                                          pins, account, groups, not_before)
    schedule = documents["ads_schedule"]
    settings_at, schedule_at = check_schedule(schedule, staged, account, pools, selected, configured, not_before)
    require(not_before <= first_staged_at <= settings_at <= staged_at < latest_ad <= now
            and settings_at <= schedule_at <= now,
            "ADS_READBACK_WINDOW_INVALID")
    settings_rows = check_account_roster(documents, pins, staged, settings_at, not_before)
    schedule_search_evidence = {}
    schedule_search_at = schedule_at
    if PAUSED_SCHEDULE_SEARCH in pins or PAUSED_SCHEDULE_SEARCH in documents:
        search = verify_schedule_search(documents.get(PAUSED_SCHEDULE_SEARCH), pins.get(PAUSED_SCHEDULE_SEARCH),
                                        not_before.strftime(CAPTURE_TIME_FORMAT), now=now)
        require(all(row["state"] == "EXACT_WEEK_MATCHED" for row in search["markets"] if row["country"] in selected),
                "ADS_SELECTED_SCHEDULE_SEARCH_NOT_MATCHED")
        schedule_search_at = capture_time(search["observed_at_utc"])
        schedule_search_evidence = {
            "schedule_search_sha256": search["capture_sha256"],
            "schedule_search_observed_at_utc": search["observed_at_utc"],
        }
    budgets = documents["ads_budget_assignments"]
    budget_at = check_budget_assignments(budgets, staged, account, pools, settings_at, now)
    native_budget_present = PAUSED_BUDGET_SEARCH in documents
    if require_native_budget or native_budget_present:
        verify_budget_search(documents.get(PAUSED_BUDGET_SEARCH), pins.get(PAUSED_BUDGET_SEARCH), budgets)
    detail_at = check_campaign_details(documents.get("ads_campaign_details"), pins, staged, account, settings_rows, pools,
                                       selected, markets, not_before, now)
    latest = max(latest_ad, schedule_at, schedule_search_at, budget_at, detail_at)
    return {
        "account_id": account,
        "scope_sha256": pins["ads_scope"],
        "selected_markets": sorted(selected),
        "routes": routes,
        "selected_average_daily_budget_aed": sum(pools[country]["average_daily_budget_AED"] for country in selected),
        "configured_average_daily_budget_aed": configured,
        "enabled_average_daily_budget_aed": 0,
        "account_roster_verified": True,
        "settings_capture_sha256": staged["settings_capture_sha256"],
        "reference_sha256": staged["reference_sha256"],
        "staged_sha256": pins["ads_staged"],
        "destination_review_sha256": pins["ads_destination_review"],
        "destination_receipt_sha256": pins["ads_destinations"],
        "destination_capture_sha256": destinations["capture_sha256"],
        "schedule_receipt_sha256": pins["ads_schedule"],
        "schedule_detail_sha256": schedule["weekly_detail_evidence"]["detail_sha256"],
        "schedule_original_source_sha256": schedule["weekly_detail_evidence"]["original_source_sha256"],
        **schedule_search_evidence,
        "budget_assignments_sha256": pins["ads_budget_assignments"],
        **({"budget_assignment_search_sha256": pins[PAUSED_BUDGET_SEARCH]} if native_budget_present else {}),
        "campaign_details_sha256": pins["ads_campaign_details"],
        "campaign_details_observed_at_utc": (format_utc_milliseconds(detail_at) if detail_at.microsecond
                                             else detail_at.strftime(CAPTURE_TIME_FORMAT)),
        "latest_readback_utc": format_utc_milliseconds(latest) if latest.microsecond else latest.strftime(CAPTURE_TIME_FORMAT),
    }
