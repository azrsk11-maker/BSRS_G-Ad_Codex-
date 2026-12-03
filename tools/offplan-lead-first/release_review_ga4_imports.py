"""Check that the owned GA4 enquiry event has no active Google Ads import."""

from argparse import ArgumentParser
from pathlib import Path
import json

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_official_ads_readback import ACCOUNT, CUSTOMER, checked_plan
from check_offplan_activation_scope import valid_group_id
from check_offplan_ad_destinations import DUBAI, capture_time, valid_digest
from ga4_event_rules import requests as event_rule_requests, verify_rules
from release_review_ads import read_time
from release_review_conversion_goals import parent_scope


DOCUMENT = "ads_ga4_imports"
SCHEMA = "bsre.offplan.ads-ga4-import-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_GA4_IMPORT_SEARCH"
# Native data-stream readback in docs/audit/TRACKING_CONFIGURATION_READBACK_2026-11-08.json.
OWNED_PROPERTY_ID = "559502861"
RECEIPT_EVENT = "generate_lead"
SELF = f"customers/{CUSTOMER}"
GA4_TYPES = tuple(f"GOOGLE_ANALYTICS_4_{name}" for name in (
    "CUSTOM", "GENERATE_LEAD", "PURCHASE", "QUALIFY_LEAD", "CLOSE_CONVERT_LEAD",
))


def prepare(scope):
    plan, _ = checked_plan()
    require(plan["accepted_conversion_policy"]["duplicate_ga4_import"] is False, "GA4 import policy differs")
    parent_scope(scope)
    types = ", ".join(f"'{kind}'" for kind in GA4_TYPES)
    return {
        "conversion_owner": search_request(CUSTOMER, "customer", (
            "resource_name", "id", "conversion_tracking_setting.google_ads_conversion_customer",
            "conversion_tracking_setting.conversion_tracking_status",
        ), f"customer.id = {CUSTOMER}"),
        "ga4_import_actions": search_request(CUSTOMER, "conversion_action", (
            "resource_name", "id", "owner_customer", "type", "status", "google_analytics_4_settings.property_id",
            "google_analytics_4_settings.event_name",
        ), f"conversion_action.type IN ({types}) AND "
           f"conversion_action.google_analytics_4_settings.property_id = {OWNED_PROPERTY_ID}"),
    }


def verify_owner(rows):
    require(len(rows) == 1, "Expected one Google Ads conversion customer readback")
    customer = rows[0]["customer"]
    settings = customer["conversionTrackingSetting"]
    require(customer["resourceName"] == SELF and str(customer["id"]) == CUSTOMER
            and settings["googleAdsConversionCustomer"] == SELF
            and settings["conversionTrackingStatus"] == "CONVERSION_TRACKING_MANAGED_BY_SELF",
            "The approved Ads action must be managed by the recorded Real Estate customer")


def check_imports(rows):
    seen = set()
    enabled_events = set()
    for item in rows:
        action = item["conversionAction"]
        identity, state = str(action["id"]), action["status"]
        settings = action["googleAnalytics4Settings"]
        event = settings["eventName"]
        owner = action.get("ownerCustomer")
        require(valid_group_id(identity) and identity not in seen
                and action["resourceName"] == f"{SELF}/conversionActions/{identity}"
                and action["type"] in GA4_TYPES and state in {"ENABLED", "HIDDEN", "REMOVED"}
                and (owner == SELF or (state != "ENABLED" and owner in {None, ""}))
                and str(settings["propertyId"]) == OWNED_PROPERTY_ID
                and isinstance(event, str) and bool(event.strip()), "Unexpected or incomplete owned GA4 action row")
        if state == "ENABLED":
            require(event != RECEIPT_EVENT, "An enabled GA4 import duplicates the native enquiry action")
            enabled_events.add(event)
        seen.add(identity)
    return enabled_events


def verify_ga4_imports(documents, pins, ads, *, not_before, now):
    capture = documents[DOCUMENT]
    scope_pin = pins["ads_scope"]
    fields = {
        "schema", "source", "account_id", "scope_sha256", "observed_at_utc", "changes_made", "requests",
    }
    require(isinstance(capture, dict) and fields <= capture.keys() <= fields | {"analytics_admin"}
            and capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == ads["account_id"] == ACCOUNT
            and capture["scope_sha256"] == ads["scope_sha256"] == scope_pin
            and valid_digest(scope_pin) and valid_digest(pins[DOCUMENT]) and capture["changes_made"] is False,
            "GA4 import evidence does not belong to the reviewed Ads scope")
    observed = capture_time(capture["observed_at_utc"])
    require(not_before <= read_time(ads["latest_readback_utc"], allow_milliseconds=True) <= observed <= now
            and not_before.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "GA4 import evidence is outside the current release window")
    expected = prepare(documents["ads_scope"])
    pages = capture["requests"]
    require(isinstance(pages, dict) and pages.keys() == expected.keys(), "Incomplete Ads import capture")
    verify_owner(complete_rows(pages["conversion_owner"], expected["conversion_owner"], require_field_mask=True))
    imports = complete_rows(pages["ga4_import_actions"], expected["ga4_import_actions"], require_field_mask=True)
    enabled_events = check_imports(imports)
    rule_summary = None
    if enabled_events:
        admin = capture.get("analytics_admin")
        require(isinstance(admin, dict) and admin.keys() == {"source", "observed_at_utc", "requests"}
                and admin["source"] == "AUTHENTICATED_GOOGLE_ANALYTICS_ADMIN_REST"
                and observed <= capture_time(admin["observed_at_utc"]) <= now,
                "Enabled owned Analytics imports require current Analytics Admin rule evidence")
        rule_summary = verify_rules(admin["requests"], receipt_event=RECEIPT_EVENT, enabled_imports=enabled_events)
    return {"capture_sha256": pins[DOCUMENT], "observed_at_utc": capture["observed_at_utc"],
            "property_id": OWNED_PROPERTY_ID, "event_name": RECEIPT_EVENT, "actions_checked": len(imports),
            "active_duplicate_imports": 0, "analytics_rules": rule_summary, "launch_authorized": False}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument("--analytics-admin", action="store_true",
                        help="Print the follow-up read descriptors for enabled owned Analytics imports.")
    args = parser.parse_args()
    try:
        requests = prepare(pinned_capture(args.scope, args.scope_sha256))
        if args.analytics_admin:
            requests = event_rule_requests()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, "GA4 import requests require the pinned Real Estate Ads scope.\n")
    print(json.dumps(requests, indent=2))


if __name__ == "__main__":
    main()
