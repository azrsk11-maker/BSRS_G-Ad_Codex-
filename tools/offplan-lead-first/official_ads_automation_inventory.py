"""Describe and replay read-only v26 account automation scope searches."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_native_draft_readback import DUBAI
from check_official_ads_readback import ACCOUNT, CUSTOMER
from check_uae_activation_scope import timestamp


SCHEMA = "bsre.offplan.ads-recommendation-subscriptions.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_RECOMMENDATION_SUBSCRIPTION_SEARCH"
MANAGER_SCHEMA = "bsre.offplan.ads-direct-manager-links.v1"
MANAGER_SOURCE = "AUTHENTICATED_GOOGLE_ADS_CUSTOMER_MANAGER_LINK_SEARCH"
RESOURCE_NAME = re.compile(rf"customers/{CUSTOMER}/recommendationSubscriptions/[A-Z0-9_]+")
RECOMMENDATION_TYPE = re.compile(r"[A-Z][A-Z0-9_]*")
MANAGER_NAME = re.compile(r"customers/([0-9]{10})")
LINK_ID = re.compile(r"[1-9][0-9]{0,18}")
LINK_STATUSES = {"ACTIVE", "CANCELED", "INACTIVE", "PENDING", "REFUSED"}
REVIEW_ONLY = {"complete_account_automation_verified": False, "activation_authorized": False}


def prepare_request():
    return search_request(
        CUSTOMER, "recommendation_subscription", ("resource_name", "type", "status"),
        f"customer.id = {CUSTOMER}", attributed=("customer.id",),
    )


def prepare_manager_links_request():
    return search_request(
        CUSTOMER, "customer_manager_link", ("resource_name", "manager_customer", "manager_link_id", "status"),
        f"customer.id = {CUSTOMER}", attributed=("customer.id",),
    )


def verify_capture_scope(capture, capture_sha256, not_before, now, *, schema, source, label):
    require(isinstance(capture, dict) and capture.keys() == {
        "schema", "source", "account_id", "observed_at_utc", "changes_made", "pages",
    }, f"Complete {label} capture required")
    require(capture["schema"] == schema and capture["source"] == source
            and capture["account_id"] == ACCOUNT and capture["changes_made"] is False,
            f"Expected the read-only Real Estate {label} capture")
    require(isinstance(capture_sha256, str) and re.fullmatch(r"[a-f0-9]{64}", capture_sha256),
            "Expected the pinned capture SHA-256")
    now = datetime.now(timezone.utc) if now is None else now
    start = timestamp(not_before)
    observed = timestamp(capture["observed_at_utc"])
    require(start <= observed <= now and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            f"The {label} capture must fall inside the current Dubai-day review window")


def require_customer(customer):
    require(isinstance(customer, dict) and customer.keys() in ({"id"}, {"id", "resourceName"})
            and str(customer["id"]) == CUSTOMER
            and customer.get("resourceName", f"customers/{CUSTOMER}") == f"customers/{CUSTOMER}",
            "Search row belongs to another customer")


def verify(capture, capture_sha256, not_before, *, now=None):
    verify_capture_scope(capture, capture_sha256, not_before, now,
                         schema=SCHEMA, source=SOURCE, label="recommendation subscription")
    rows = complete_rows(capture["pages"], prepare_request(), require_field_mask=True)
    subscriptions = {}
    resources = set()
    for row in rows:
        require(row.keys() == {"recommendationSubscription", "customer"}, "Unexpected Search row fields")
        subscription, customer = row["recommendationSubscription"], row["customer"]
        require_customer(customer)
        require(isinstance(subscription, dict) and subscription.keys() == {"resourceName", "type", "status"},
                "Incomplete subscription identity or status")
        name, kind, status = (subscription[key] for key in ("resourceName", "type", "status"))
        require(isinstance(name, str) and RESOURCE_NAME.fullmatch(name) and name not in resources
                and isinstance(kind, str) and RECOMMENDATION_TYPE.fullmatch(kind)
                and kind not in ("UNKNOWN", "UNSPECIFIED") and kind not in subscriptions
                and status in ("PAUSED", "ENABLED"), "Unexpected or duplicate recommendation subscription")
        resources.add(name)
        subscriptions[kind] = status

    enabled = sorted(kind for kind, status in subscriptions.items() if status == "ENABLED")
    return {
        "status": "ENABLED_RECOMMENDATION_SUBSCRIPTIONS" if enabled else "NO_ENABLED_API_SUBSCRIPTIONS",
        "account_id": ACCOUNT, "capture_sha256": capture_sha256, "observed_at_utc": capture["observed_at_utc"],
        "subscriptions_observed": len(subscriptions), "enabled_recommendation_types": enabled, **REVIEW_ONLY,
    }


def verify_manager_links(capture, capture_sha256, not_before, *, now=None):
    verify_capture_scope(capture, capture_sha256, not_before, now,
                         schema=MANAGER_SCHEMA, source=MANAGER_SOURCE, label="direct manager link")
    rows = complete_rows(capture["pages"], prepare_manager_links_request(), require_field_mask=True)
    resources = set()
    active = set()
    pending = set()
    for row in rows:
        require(row.keys() == {"customerManagerLink", "customer"}, "Unexpected manager link Search row fields")
        require_customer(row["customer"])
        link = row["customerManagerLink"]
        require(isinstance(link, dict) and link.keys() == {"resourceName", "managerCustomer", "managerLinkId", "status"},
                "Incomplete manager link identity or status")
        manager = MANAGER_NAME.fullmatch(link["managerCustomer"]) if isinstance(link["managerCustomer"], str) else None
        link_id = str(link["managerLinkId"])
        status = link["status"]
        require(manager is not None and manager[1] != CUSTOMER and LINK_ID.fullmatch(link_id)
                and int(link_id) < 2**63 and isinstance(status, str) and status in LINK_STATUSES,
                "Unexpected manager link identity or status")
        expected = f"customers/{CUSTOMER}/customerManagerLinks/{manager[1]}~{link_id}"
        require(link["resourceName"] == expected and expected not in resources,
                "Mismatched or duplicate manager link resource name")
        resources.add(expected)
        if status == "ACTIVE":
            active.add(manager[1])
        elif status == "PENDING":
            pending.add(manager[1])
    return {
        "status": "DIRECT_MANAGER_LINKS_OBSERVED", "account_id": ACCOUNT, "capture_sha256": capture_sha256,
        "observed_at_utc": capture["observed_at_utc"], "links_observed": len(rows),
        "active_direct_manager_ids": sorted(active), "pending_direct_manager_ids": sorted(pending),
        "manager_ancestry_verified": False, **REVIEW_ONLY,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="?")
    parser.add_argument("capture_sha256", nargs="?")
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    parser.add_argument("--request", action="store_true", help="Print the read-only Search request without sending it")
    parser.add_argument("--manager-links", action="store_true", help="Use the direct customer-manager link scope")
    args = parser.parse_args()
    if args.request:
        if any((args.capture, args.capture_sha256, args.not_before)):
            parser.error("--request takes no capture arguments")
        prepare = prepare_manager_links_request if args.manager_links else prepare_request
        print(json.dumps(prepare(), indent=2))
        return 0
    if not all((args.capture, args.capture_sha256, args.not_before)):
        parser.error("Supply the capture, its pinned SHA-256 and --not-before, or use --request")
    try:
        capture = pinned_capture(args.capture, args.capture_sha256)
        replay = verify_manager_links if args.manager_links else verify
        result = replay(capture, args.capture_sha256.lower(), args.not_before)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        reason = ("CURRENT_PINNED_DIRECT_MANAGER_LINK_CAPTURE_REQUIRED" if args.manager_links
                  else "CURRENT_PINNED_SUBSCRIPTION_CAPTURE_REQUIRED")
        result = {"status": "HOLD", "reason": reason, **REVIEW_ONLY}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] in {"NO_ENABLED_API_SUBSCRIPTIONS", "DIRECT_MANAGER_LINKS_OBSERVED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
