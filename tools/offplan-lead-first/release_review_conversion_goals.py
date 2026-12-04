"""Verify the approved Secondary action remains outside selected custom bidding goals."""

from argparse import ArgumentParser
from pathlib import Path
import json
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_official_ads_readback import ACCOUNT, ACTION, ACTION_FIELDS, CUSTOMER, check_action, checked_plan
from check_offplan_ad_destinations import DUBAI, capture_time, valid_digest
from release_review_ads import planned_scope, read_time


DOCUMENT = "ads_conversion_goals"
SCHEMA = "bsre.offplan.ads-conversion-goal-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_CONVERSION_GOAL_SEARCH"
ACTION_NAME = re.compile(r"customers/[0-9]{10}/conversionActions/[1-9][0-9]{0,18}")
GOAL_NAME = re.compile(r"customers/[0-9]{10}/customConversionGoals/[1-9][0-9]{0,18}")
APPROVED_ACTION_NAME = ACTION_FIELDS["conversion_action.resource_name"]


def parent_scope(scope):
    account, pools, selected, _ = planned_scope(scope)
    require(account == ACCOUNT, "Conversion goals must be checked in the recorded Real Estate account")
    return {f"customers/{CUSTOMER}/campaigns/{pools[market]['id']}": pools[market]["id"] for market in selected}


def prepare(scope):
    checked_plan()
    parents = ", ".join(f"'{name}'" for name in sorted(parent_scope(scope)))
    prefix = "conversion_goal_campaign_config"
    return {
        "accepted_action": search_request(CUSTOMER, "conversion_action",
            tuple(key.split(".", 1)[1] for key in ACTION_FIELDS), f"conversion_action.id = {ACTION}"),
        "campaign_goals": search_request(CUSTOMER, prefix,
            ("resource_name", "campaign", "goal_config_level", "custom_conversion_goal"),
            f"{prefix}.campaign IN ({parents})",
            ("custom_conversion_goal.resource_name", "custom_conversion_goal.status",
             "custom_conversion_goal.conversion_actions")),
    }


def rest_field(row, field):
    for part in field.split("."):
        first, *others = part.split("_")
        row = row[first + "".join(piece.capitalize() for piece in others)]
    return row


def accepted_action(rows):
    require(len(rows) == 1, "Expected exactly one approved accepted-enquiry action")
    flat = {field: rest_field(rows[0], field) for field in ACTION_FIELDS}
    identity = "conversion_action.id"
    if flat[identity] == str(ACTION):
        flat[identity] = ACTION
    check_action([flat])


def referenced_goals(rows, parents):
    seen = set()
    goals = {}
    for row in rows:
        config = row["conversionGoalCampaignConfig"]
        parent = config["campaign"]
        require(parent in parents and parent not in seen and config["resourceName"] == (
            f"customers/{CUSTOMER}/conversionGoalCampaignConfigs/{parents[parent]}"
        ) and config["goalConfigLevel"] in {"CUSTOMER", "CAMPAIGN"}, "Unexpected selected campaign goal setup")
        seen.add(parent)
        pointer = config.get("customConversionGoal", "")
        joined = row.get("customConversionGoal", {})
        if pointer == "":
            require(joined == {}, "Unexpected custom goal attached to a blank pointer")
            continue
        require(config["goalConfigLevel"] == "CAMPAIGN" and isinstance(pointer, str) and GOAL_NAME.fullmatch(pointer)
                and isinstance(joined, dict) and joined.get("resourceName") == pointer and joined.get("status") == "ENABLED",
                "A selected custom goal is unresolved or inactive")
        actions = joined.get("conversionActions")
        require(isinstance(actions, list) and bool(actions)
                and all(isinstance(action, str) and ACTION_NAME.fullmatch(action) for action in actions)
                and len(actions) == len(set(actions)), "A selected custom goal has an incomplete action roster")
        require(APPROVED_ACTION_NAME not in actions, "A selected custom goal makes accepted enquiries biddable")
        action_set = frozenset(actions)
        require(pointer not in goals or goals[pointer] == action_set, "The same custom goal has conflicting action rosters")
        goals[pointer] = action_set
    require(seen == parents.keys(), "Campaign goal setup did not cover every selected parent")
    return len(goals)


def verify_conversion_goals(documents, pins, ads, *, not_before, now):
    scope = documents["ads_scope"]
    capture = documents[DOCUMENT]
    scope_pin = pins["ads_scope"]
    require(isinstance(capture, dict) and capture.keys() == {
        "schema", "source", "account_id", "scope_sha256", "observed_at_utc", "changes_made", "requests",
    } and capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == ads["account_id"] == ACCOUNT
            and valid_digest(scope_pin) and capture["scope_sha256"] == scope_pin == ads["scope_sha256"]
            and valid_digest(pins[DOCUMENT]) and capture["changes_made"] is False
            and ads["selected_markets"] == sorted(scope["markets"]), "Conversion goal evidence does not match the reviewed Ads scope")
    observed_at = capture_time(capture["observed_at_utc"])
    require(not_before <= read_time(ads["latest_readback_utc"], allow_milliseconds=True) <= observed_at <= now
            and not_before.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Conversion goals need a current selected-campaign readback")
    requests = prepare(scope)
    captured = capture["requests"]
    require(isinstance(captured, dict) and captured.keys() == requests.keys(), "Incomplete native conversion goal Search capture")
    accepted_action(complete_rows(captured["accepted_action"], requests["accepted_action"], require_field_mask=True))
    parents = parent_scope(scope)
    goal_rows = complete_rows(captured["campaign_goals"], requests["campaign_goals"], require_field_mask=True)
    goals = referenced_goals(goal_rows, parents)
    return {"capture_sha256": pins[DOCUMENT], "observed_at_utc": capture["observed_at_utc"],
            "campaigns_checked": len(parents), "custom_goals_checked": goals, "accepted_enquiry_biddable": False,
            "launch_authorized": False}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    args = parser.parse_args()
    try:
        requests = prepare(pinned_capture(args.scope, args.scope_sha256))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, "Conversion goal requests require the pinned Real Estate Ads scope.\n")
    print(json.dumps(requests, indent=2))


if __name__ == "__main__":
    main()
