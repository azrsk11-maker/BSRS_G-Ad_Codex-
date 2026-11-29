"""Build two exact read requests and check their saved official Google Ads MCP rows."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
import re

from check_ads_settings_readback import check_applied_pools, pinned_capture, read_plan, require, roster


ACCOUNT = "573-038-4686"
CUSTOMER = ACCOUNT.replace("-", "")
ACTION = 7873290954
REFERENCE_SHA256 = "10d0844f3aae0a1e886a3af1b464494848c5eb07e2aaf070e666b6ee39f69a09"
BUDGET_RESOURCE = re.compile(rf"customers/{CUSTOMER}/campaignBudgets/[1-9][0-9]{{0,18}}")
CAMPAIGN_FIELDS = (
    "customer.id", "customer.currency_code", "campaign.id", "campaign.name",
    "campaign.resource_name", "campaign.status", "campaign.campaign_budget",
    "campaign_budget.resource_name", "campaign_budget.amount_micros", "campaign_budget.period",
)
ACTION_FIELDS = {
    "conversion_action.id": ACTION,
    "conversion_action.resource_name": f"customers/{CUSTOMER}/conversionActions/{ACTION}",
    "conversion_action.owner_customer": f"customers/{CUSTOMER}",
    "conversion_action.name": "BSRE Accepted Enquiry (Secondary)",
    "conversion_action.status": "ENABLED",
    "conversion_action.type": "WEBPAGE",
    "conversion_action.origin": "WEBSITE",
    "conversion_action.primary_for_goal": False,
    "conversion_action.counting_type": "ONE_PER_CLICK",
    "conversion_action.value_settings.default_value": 0.0,
    "conversion_action.value_settings.default_currency_code": "AED",
    "conversion_action.value_settings.always_use_default_value": False,
}


def checked_plan():
    plan, applied = read_plan()
    policy = plan["accepted_conversion_policy"]
    require(plan["account_id"] == applied["account_id"] == ACCOUNT
            and policy["action_id"] == str(ACTION) and policy["optimization"] == "SECONDARY"
            and policy["count"] == "ONE" and policy["fallback_value_aed"] == 0,
            "Official readback scope differs from the recorded plan")
    return plan, applied


def query_pack():
    checked_plan()
    return {
        "campaigns": {
            "name": "search_search",
            "arguments": {
                "customer_id": CUSTOMER, "resource": "campaign", "fields": list(CAMPAIGN_FIELDS),
                "orderings": ["campaign.id ASC"],
            },
        },
        "conversion_action": {
            "name": "search_search",
            "arguments": {
                "customer_id": CUSTOMER, "resource": "conversion_action", "fields": list(ACTION_FIELDS),
                "conditions": [f"conversion_action.id = {ACTION}"],
            },
        },
    }


def campaign_assignments(rows, reference_rows, pools):
    require(isinstance(rows, list) and len(rows) == len(reference_rows), "Incomplete official campaign roster")
    current = {}
    attached = defaultdict(list)
    for row in rows:
        require(isinstance(row, dict) and row.keys() == set(CAMPAIGN_FIELDS), "Unexpected official campaign fields")
        number = row["campaign.id"]
        identifier = str(number)
        require(type(number) is int and identifier in reference_rows and identifier not in current,
                "Unexpected or duplicate official campaign")
        state = reference_rows[identifier]["campaign_state"]
        require(type(row["customer.id"]) is int and row["customer.id"] == int(CUSTOMER)
                and row["customer.currency_code"] == "AED"
                and row["campaign.resource_name"] == f"customers/{CUSTOMER}/campaigns/{identifier}"
                and row["campaign.status"] == state.upper(), "Official campaign account, currency or state differs")
        budget = row["campaign.campaign_budget"]
        require(isinstance(budget, str) and (BUDGET_RESOURCE.fullmatch(budget) is not None
                                             or (state == "Removed" and budget == "")),
                "Invalid official campaign budget link")
        if state != "Removed":
            attached[budget].append(identifier)
        current[identifier] = row

    assignments = {}
    for country, pool in pools.items():
        identifier = pool["id"]
        row = current[identifier]
        budget = row["campaign.campaign_budget"]
        amount = row["campaign_budget.amount_micros"]
        period = row["campaign_budget.period"]
        require(row["campaign.name"] == pool["name"] and row["campaign_budget.resource_name"] == budget
                and attached[budget] == [identifier] and period == "DAILY"
                and type(amount) is int and amount == pool["average_daily_budget_AED"] * 1_000_000,
                f"Official budget or parent campaign differs for {country}")
        assignments[country] = {
            "budget_resource_name": budget, "amount_micros": amount, "period": period,
            "nonremoved_attached_campaign_ids": attached[budget],
        }
    return assignments


def check_action(rows):
    require(isinstance(rows, list) and len(rows) == 1, "Expected one owned conversion action")
    row = rows[0]
    require(isinstance(row, dict) and row.keys() == ACTION_FIELDS.keys(), "Unexpected official conversion fields")
    for field, expected in ACTION_FIELDS.items():
        value = row[field]
        allowed = (int, float) if type(expected) is float else (type(expected),)
        require(type(value) in allowed and value == expected, f"Official conversion configuration differs at {field}")


def verify(campaign_path, campaign_sha256, action_path, action_sha256, reference_path):
    plan, applied = checked_plan()
    reference = pinned_capture(reference_path, REFERENCE_SHA256)
    reference_rows = roster(reference, ACCOUNT)
    pools, total = check_applied_pools(reference_rows, plan, applied)
    campaign_rows = pinned_capture(campaign_path, campaign_sha256)
    action_rows = pinned_capture(action_path, action_sha256)
    assignments = campaign_assignments(campaign_rows, reference_rows, pools)
    check_action(action_rows)
    return {
        "status": "MATCHED_SAVED_OFFICIAL_ADS_CONFIGURATION_ROWS",
        "account_id": ACCOUNT,
        "currency_code": "AED",
        "campaign_roster_reference_sha256": REFERENCE_SHA256,
        "campaign_rows_sha256": campaign_sha256.lower(),
        "action_rows_sha256": action_sha256.lower(),
        "campaigns_compared": len(reference_rows),
        "observed_configuration_status_counts": reference["observed_campaign_states"] | {"Enabled": 0},
        "configured_average_daily_budget_aed": total,
        "assignments": assignments,
        "conversion_action": ACTION_FIELDS.copy(),
        "authenticated_capture_verified": False,
        "provider_action_health_verified": False,
        "actual_serving_verified": False,
        "launch_authorized": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("queries", help="Print the two exact tools/call argument objects")
    check = subcommands.add_parser("verify", help="Verify saved JSON row arrays against the retained paused roster")
    check.add_argument("--campaign-rows", type=Path, required=True)
    check.add_argument("--campaign-sha256", required=True)
    check.add_argument("--action-rows", type=Path, required=True)
    check.add_argument("--action-sha256", required=True)
    check.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = query_pack() if args.command == "queries" else verify(
            args.campaign_rows, args.campaign_sha256, args.action_rows, args.action_sha256, args.reference,
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"Official Ads readback held: {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
