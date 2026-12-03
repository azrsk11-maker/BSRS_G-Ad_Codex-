"""Describe and replay a read-only v26 account recommendation subscription Search."""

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
RESOURCE_NAME = re.compile(rf"customers/{CUSTOMER}/recommendationSubscriptions/[A-Z0-9_]+")
RECOMMENDATION_TYPE = re.compile(r"[A-Z][A-Z0-9_]*")
REVIEW_ONLY = {"complete_account_automation_verified": False, "activation_authorized": False}


def prepare_request():
    return search_request(
        CUSTOMER, "recommendation_subscription", ("resource_name", "type", "status"),
        f"customer.id = {CUSTOMER}", attributed=("customer.id",),
    )


def verify(capture, capture_sha256, not_before, *, now=None):
    require(isinstance(capture, dict) and capture.keys() == {
        "schema", "source", "account_id", "observed_at_utc", "changes_made", "pages",
    }, "Complete recommendation subscription capture required")
    require(capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == ACCOUNT and capture["changes_made"] is False,
            "Expected the read-only Real Estate account subscription capture")
    require(isinstance(capture_sha256, str) and re.fullmatch(r"[a-f0-9]{64}", capture_sha256),
            "Expected the pinned capture SHA-256")
    now = datetime.now(timezone.utc) if now is None else now
    start = timestamp(not_before)
    observed = timestamp(capture["observed_at_utc"])
    require(start <= observed <= now and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Subscription capture must fall inside the current Dubai-day review window")

    rows = complete_rows(capture["pages"], prepare_request(), require_field_mask=True)
    subscriptions = {}
    resources = set()
    for row in rows:
        require(row.keys() == {"recommendationSubscription", "customer"}, "Unexpected Search row fields")
        subscription, customer = row["recommendationSubscription"], row["customer"]
        require(isinstance(customer, dict) and customer.keys() in ({"id"}, {"id", "resourceName"})
                and str(customer["id"]) == CUSTOMER
                and customer.get("resourceName", f"customers/{CUSTOMER}") == f"customers/{CUSTOMER}",
                "Search row belongs to another customer")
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


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="?")
    parser.add_argument("capture_sha256", nargs="?")
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    parser.add_argument("--request", action="store_true", help="Print the read-only Search request without sending it")
    args = parser.parse_args()
    if args.request:
        if any((args.capture, args.capture_sha256, args.not_before)):
            parser.error("--request takes no capture arguments")
        print(json.dumps(prepare_request(), indent=2))
        return 0
    if not all((args.capture, args.capture_sha256, args.not_before)):
        parser.error("Supply the capture, its pinned SHA-256 and --not-before, or use --request")
    try:
        capture = pinned_capture(args.capture, args.capture_sha256)
        result = verify(capture, args.capture_sha256.lower(), args.not_before)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        result = {"status": "HOLD", "reason": "CURRENT_PINNED_SUBSCRIPTION_CAPTURE_REQUIRED", **REVIEW_ONLY}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "NO_ENABLED_API_SUBSCRIPTIONS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
