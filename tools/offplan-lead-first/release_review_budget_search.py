"""Bind the five reviewed budget assignments to a saved Google Ads Search response."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, require
from check_official_ads_readback import ACCOUNT, CUSTOMER, checked_plan


PAUSED_BUDGET_SEARCH = "ads_budget_assignment_search"
SERVING_BUDGET_SEARCH = "ads_serving_budget_assignment_search"
SCHEMA = "bsre.offplan.ads-budget-assignment-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_BUDGET_ASSIGNMENT_SEARCH"
INVALID = "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"
BUDGET_SCHEMA = "bsre.offplan.campaign-budget-assignments.v1"
BUDGET_SOURCE = "AUTHENTICATED_GOOGLE_ADS_CAMPAIGN_BUDGET_READBACK"
ATTRIBUTED_FIELDS = (
    "campaign_budget.resource_name", "campaign_budget.amount_micros", "campaign_budget.period",
    "customer.id", "customer.currency_code",
)
BUDGET_RESOURCE = re.compile(rf"customers/{CUSTOMER}/campaignBudgets/[1-9][0-9]{{0,18}}")


def check_budget_assignments(evidence, stage, account, pools, settings_at, now):
    """Require distinct exact daily budget resources for the five existing pools."""
    code = "ADS_BUDGET_ASSIGNMENTS_INVALID"
    require(evidence.keys() == {"schema", "provenance", "account_id", "currency_code", "observed_at_utc",
                                "scope_sha256", "settings_capture_sha256", "source_evidence_sha256", "assignments"}
            and evidence["schema"] == BUDGET_SCHEMA and evidence["provenance"] == BUDGET_SOURCE
            and evidence["account_id"] == account and evidence["currency_code"] == "AED"
            and evidence["scope_sha256"] == stage["scope_sha256"]
            and evidence["settings_capture_sha256"] == stage["settings_capture_sha256"]
            and isinstance(evidence["source_evidence_sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", evidence["source_evidence_sha256"]), code)
    raw_observed_at = evidence["observed_at_utc"]
    try:
        observed_at = datetime.strptime(raw_observed_at, CAPTURE_TIME_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise ValueError("ADS_READBACK_WINDOW_INVALID") from None
    require(observed_at.strftime(CAPTURE_TIME_FORMAT) == raw_observed_at and settings_at <= observed_at <= now,
            "ADS_READBACK_WINDOW_INVALID")
    assignments = evidence["assignments"]
    require(isinstance(assignments, dict) and assignments.keys() == pools.keys(), code)
    resource_pattern = re.compile(rf"customers/{re.escape(account.replace('-', ''))}/campaignBudgets/[1-9][0-9]{{0,18}}")
    resources = set()
    for country, pool in pools.items():
        row = assignments[country]
        require(isinstance(row, dict) and row.keys() == {"budget_resource_name", "amount_micros", "period",
                                                        "nonremoved_attached_campaign_ids"}, code)
        resource = row["budget_resource_name"]
        require(isinstance(resource, str) and resource_pattern.fullmatch(resource) is not None
                and resource not in resources and row["period"] == "DAILY"
                and row["nonremoved_attached_campaign_ids"] == [pool["id"]]
                and type(row["amount_micros"]) is int
                and row["amount_micros"] == pool["average_daily_budget_AED"] * 1_000_000, code)
        resources.add(resource)
    return observed_at


def prepare_budget_request(assignments):
    """Describe a read of all nonremoved campaigns attached to the exact five budgets."""
    require(isinstance(assignments, dict) and len(assignments) == 5, INVALID)
    resources = [row["budget_resource_name"] for row in assignments.values()]
    require(all(isinstance(value, str) and BUDGET_RESOURCE.fullmatch(value) for value in resources)
            and len(set(resources)) == 5, INVALID)
    quoted = ", ".join(f"'{value}'" for value in sorted(resources))
    return search_request(CUSTOMER, "campaign", ("id", "status", "campaign_budget"),
                          f"campaign.status != 'REMOVED' AND campaign.campaign_budget IN ({quoted})",
                          attributed=ATTRIBUTED_FIELDS)


def positive_int64(value):
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value):
        value = int(value)
    require(type(value) is int and 0 < value < 2**63, INVALID)
    return value


def prepare_parent_budget_lookup():
    _, applied = checked_plan()
    ids = {positive_int64(campaign["id"]) for campaign in applied["campaigns"]}
    require(len(applied["campaigns"]) == len(ids) == 5, INVALID)
    listed = ", ".join(str(identity) for identity in sorted(ids))
    return search_request(CUSTOMER, "campaign", ("id", "campaign_budget"), f"campaign.id IN ({listed})")


def verify_budget_search(capture, capture_pin, summary, *, enabled_ids=()):
    fields = {"schema", "source", "account_id", "scope_sha256", "settings_capture_sha256", "observed_at_utc",
              "changes_made", "pages"}
    require(isinstance(capture, dict) and capture.keys() == fields
            and capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == summary["account_id"] == ACCOUNT
            and capture["changes_made"] is False
            and isinstance(capture_pin, str) and re.fullmatch(r"[a-f0-9]{64}", capture_pin)
            and summary["source_evidence_sha256"] == capture_pin
            and all(capture[key] == summary[key] for key in ("scope_sha256", "settings_capture_sha256", "observed_at_utc")),
            INVALID)
    assignments = summary["assignments"]
    request = prepare_budget_request(assignments)
    try:
        rows = complete_rows(capture["pages"], request, require_field_mask=True)
    except ValueError as error:
        raise ValueError(INVALID) from error
    expected = {row["budget_resource_name"]: row for row in assignments.values()}
    require(len(rows) == len(expected), INVALID)
    for row in rows:
        require(row.keys() == {"campaign", "campaignBudget", "customer"}, INVALID)
        campaign, budget, customer = (row[key] for key in ("campaign", "campaignBudget", "customer"))
        resource = budget["resourceName"]
        require(isinstance(resource, str) and resource in expected, INVALID)
        matched = expected.pop(resource)
        identity = str(positive_int64(campaign["id"]))
        require(str(positive_int64(customer["id"])) == CUSTOMER and customer["currencyCode"] == summary["currency_code"]
                and customer.get("resourceName", f"customers/{CUSTOMER}") == f"customers/{CUSTOMER}"
                and campaign["campaignBudget"] == resource and [identity] == matched["nonremoved_attached_campaign_ids"]
                and campaign.get("resourceName", f"customers/{CUSTOMER}/campaigns/{identity}")
                == f"customers/{CUSTOMER}/campaigns/{identity}"
                and campaign["status"] == ("ENABLED" if identity in enabled_ids else "PAUSED")
                and budget["period"] == matched["period"]
                and positive_int64(budget["amountMicros"]) == matched["amount_micros"], INVALID)
    require(not expected, INVALID)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path, nargs="?")
    parser.add_argument("summary_sha256", nargs="?")
    parser.add_argument("--discover", action="store_true", help="Print the known parent IDs' budget lookup.")
    args = parser.parse_args()
    if args.discover:
        if args.summary is not None or args.summary_sha256 is not None:
            parser.error("--discover takes no summary arguments")
        print(json.dumps(prepare_parent_budget_lookup(), indent=2))
        return
    if args.summary is None or args.summary_sha256 is None:
        parser.error("Supply the summary and its SHA-256, or use --discover")
    try:
        summary = pinned_capture(args.summary, args.summary_sha256)
        require(summary["account_id"] == ACCOUNT, INVALID)
        request = prepare_budget_request(summary["assignments"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, "A pinned summary for the five exact Real Estate budgets is required.\n")
    print(json.dumps(request, indent=2))


if __name__ == "__main__":
    main()
