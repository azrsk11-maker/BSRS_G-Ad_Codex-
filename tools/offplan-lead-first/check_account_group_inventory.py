"""Check account-wide native ad-group absence before paused group creation."""

from datetime import datetime, timedelta
import re

from check_ads_settings_readback import require, roster
from check_native_draft_readback import DUBAI, exact_fields
from check_offplan_activation_scope import valid_group_id
from check_uae_activation_scope import AD_GROUP_STATUSES
from release_review_keyword_state import observation_time


SCHEMA = "bsre.offplan.native-account-adgroup-inventory.v1"
METHOD = "ACCOUNT_WIDE_ALL_STATUS_INVENTORY"
ACCOUNT_SOURCE = "Authenticated Google Ads all-campaign Ad groups table"
CAMPAIGN_FILTER = '- \'button "Campaign status: All"\': "Campaign status: All"'
GROUP_FILTER = '- \'button "Ad group status: All"\': "Ad group status: All"'
FIELDS = {"schema", "account_id", "source", "campaign_or_ad_group_changes", "captured_utc", "ids",
          "scroll_samples", "range", "campaign_filter", "group_filter", "scope"}
ROW_FIELDS = {"ad_group_id", "campaign_id", "status"}
NATIVE_GROUP_STATUSES = {*AD_GROUP_STATUSES, "Not eligible"}
NATIVE_RANGE = re.compile(r"- generic: 1 ?[-–] ?([1-9][0-9]*) of \1")
WINDOW_HOLD = "Account-wide readbacks must be inside the current Dubai verification window"


def check_native_view(inventory, account_id):
    exact_fields(inventory, FIELDS, "Incomplete account-wide native group evidence")
    require(inventory["schema"] == SCHEMA and inventory["account_id"] == account_id
            and inventory["campaign_or_ad_group_changes"] is False,
            "Wrong account-wide group evidence schema, account or change state")
    scope = inventory["scope"]
    exact_fields(scope, {"account", "campaignId", "path", "view_filter_count", "other_filters"},
                 "Incomplete account-wide Ads view scope")
    require(scope["account"] is True and scope["campaignId"] is None and scope["path"] == "/aw/adgroups"
            and type(scope["view_filter_count"]) is int and scope["view_filter_count"] == 2 and scope["other_filters"] == []
            and inventory["campaign_filter"] == CAMPAIGN_FILTER and inventory["group_filter"] == GROUP_FILTER,
            "Expected the account-wide native Ad groups view with both status filters set to All")

    samples = inventory["scroll_samples"]
    require(type(samples) is int and samples > 0, "Missing native viewport evidence")
    count = "five" if samples == 5 else str(samples)
    suffix = "viewport" if samples == 1 else "viewports"
    require(inventory["source"] in (f"{ACCOUNT_SOURCE}, {count} native {suffix}",
                                    f"{ACCOUNT_SOURCE}, {samples} native {suffix}"),
            "Unexpected native Ad groups source or viewport count")
    rows, displayed = inventory["ids"], inventory["range"]
    match = NATIVE_RANGE.fullmatch(displayed) if isinstance(displayed, str) else None
    require(isinstance(rows, list) and match is not None and match[1] == str(len(rows)),
            "Incomplete native Ad groups range or row count")
    return rows


def verify_empty_account_parents(inventory, campaign_roster, *, account_id, parent_ids, protected_parent_id,
                                 protected_group_ids, not_before, now):
    """Verify selected paused campaigns have no groups in the complete pinned account inventory."""
    require(isinstance(account_id, str) and re.fullmatch(r"[0-9]{3}-[0-9]{3}-[0-9]{4}", account_id),
            "Expected an exact Ads account ID")
    rows = check_native_view(inventory, account_id)
    try:
        campaigns = roster(campaign_roster, account_id)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError("Incomplete or mismatched paused account Settings roster") from error
    require(isinstance(parent_ids, (set, frozenset, list, tuple)) and bool(parent_ids)
            and all(valid_group_id(parent) and parent in campaigns and campaigns[parent]["campaign_state"] == "Paused"
                    for parent in parent_ids) and len(parent_ids) == len(set(parent_ids)),
            "Every selected parent must exist and be Paused in the complete Settings roster")
    require(valid_group_id(protected_parent_id) and protected_parent_id in campaigns
            and protected_parent_id not in parent_ids
            and isinstance(protected_group_ids, (set, frozenset, list, tuple)) and bool(protected_group_ids)
            and all(valid_group_id(group) for group in protected_group_ids)
            and len(protected_group_ids) == len(set(protected_group_ids)),
            "Invalid protected UAE parent or group scope")

    settings_value, groups_value = campaign_roster["captured_at_utc"], inventory["captured_utc"]
    try:
        start = observation_time(not_before) if isinstance(not_before, str) else not_before
        settings_at, groups_at = observation_time(settings_value), observation_time(groups_value)
    except ValueError as error:
        raise ValueError(WINDOW_HOLD) from error
    require(all(isinstance(value, datetime) and value.utcoffset() == timedelta(0) for value in (start, now))
            and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date()
            and all(start <= observed <= now for observed in (settings_at, groups_at)), WINDOW_HOLD)

    group_parents = {}
    for row in rows:
        exact_fields(row, ROW_FIELDS, "Incomplete native account ad-group row")
        group, parent, status = row["ad_group_id"], row["campaign_id"], row["status"]
        require(valid_group_id(group) and group not in group_parents and valid_group_id(parent) and parent in campaigns
                and isinstance(status, str) and status in NATIVE_GROUP_STATUSES,
                "Invalid, duplicate or unbound native account ad-group identity")
        group_parents[group] = parent
    require(not set(parent_ids).intersection(group_parents.values()),
            "A selected paused parent already has a saved ad group")
    require(all(group_parents.get(group) == protected_parent_id for group in protected_group_ids),
            "A protected UAE group is missing or appears under another parent")

    first, last = (settings_value, groups_value) if settings_at <= groups_at else (groups_value, settings_value)
    return {"native_readback_method": METHOD, "earliest_native_readback_utc": first,
            "latest_native_readback_utc": last, "native_campaign_roster_observed_at_utc": settings_value,
            "native_group_inventory_observed_at_utc": groups_value, "account_ad_group_count": len(group_parents)}
