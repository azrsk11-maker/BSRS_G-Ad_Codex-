"""Prepare and replay original all-status Search pages for a paused RSA creation batch."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, require
from check_native_draft_readback import exact_fields
from check_native_paused_children import (
    check_native_readbacks, paused_scope, reviewed_ads_by_group,
)
from check_offplan_ad_destinations import capture_time, valid_digest
from official_ads_url_inventory import (
    FINAL_URL_FIELDS, FINAL_URLS, STATUSES, URL_OPTION_FIELDS, URL_OPTIONS, check_entity,
    destination_urls, identifier, lifecycle, url_options,
)


SCHEMA = "bsre.offplan.paused-rsa-search-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_RSA_SEARCH"
FIELDS = (
    "resource_name", "status", "ad.id", "ad.type",
    *(f"ad.{field}" for field in (*FINAL_URL_FIELDS, *URL_OPTION_FIELDS, "final_app_urls")),
    "ad.responsive_search_ad.headlines", "ad.responsive_search_ad.descriptions",
    "ad.responsive_search_ad.path1", "ad.responsive_search_ad.path2",
)
ATTRIBUTED = ("customer.id", "campaign.id", "campaign.status", "ad_group.id", "ad_group.status")
HELD = {"provider_requests_executed": 0, "apply_authorized": False, "activation_authorized": False}
PHASE_FIELDS = {"schema", "source", "account_id", "changes_made", "started_at_utc", "completed_at_utc", "pages"}
ASSET_FIELDS = {"pinnedField", "assetPerformanceLabel", "policySummaryInfo"}
PIN_POSITIONS = {
    "headlines": ("HEADLINE_1", "HEADLINE_2", "HEADLINE_3"),
    "descriptions": ("DESCRIPTION_1", "DESCRIPTION_2"),
}


def prepare_request(customer, groups):
    statuses = ", ".join(f"'{status}'" for status in STATUSES)
    campaign_ids = ", ".join(sorted({group["campaign_id"] for group in groups.values()}))
    group_ids = ", ".join(sorted(groups))
    return search_request(customer, "ad_group_ad", FIELDS,
                          f"campaign.id IN ({campaign_ids}) AND ad_group.id IN ({group_ids})"
                          f" AND ad_group_ad.status IN ({statuses})", ATTRIBUTED)


def read_capture(capture, account, request, earliest, now):
    exact_fields(capture, PHASE_FIELDS, "Expected complete original paused RSA Search captures")
    require(capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == account and capture["changes_made"] is False,
            "Expected read-only RSA Search captures for the Real Estate account")
    start = capture_time(capture["started_at_utc"])
    end = capture_time(capture["completed_at_utc"])
    require(earliest <= start <= end <= now, "RSA Search capture is outside its action window")
    return complete_rows(capture["pages"], request, require_field_mask=True), end


def provider_order(observed, expected, kind):
    require(isinstance(observed, list) and len(observed) == len(expected),
            "Saved RSA does not have the reviewed asset count")
    ranks = {(asset["text"], asset["pinned_field"]): index for index, asset in enumerate(expected, 1)}
    positions = PIN_POSITIONS[kind]
    order = []
    for asset in observed:
        check_entity(asset, {"text"}, ASSET_FIELDS)
        text = asset["text"]
        pin = asset.get("pinnedField", "UNSPECIFIED")
        require(isinstance(text, str) and isinstance(pin, str) and (pin == "UNSPECIFIED" or pin in positions),
                "Invalid saved RSA text or pin")
        index = ranks.get((text, None if pin == "UNSPECIFIED" else pin))
        require(index is not None and index not in order, "Saved RSA text and pin pairs differ from the reviewed copy")
        order.append(index)
    return order


def reconcile_row(row, customer, group, reviewed):
    exact_fields(row, {"customer", "campaign", "adGroup", "adGroupAd"}, "Unexpected RSA Search row fields")
    owner = f"customers/{customer}"
    campaign = group["campaign_id"]
    group_id = group["ad_group_id"]
    check_entity(row["customer"], {"id"}, set(), owner)
    check_entity(row["campaign"], {"id", "status"}, set(), f"{owner}/campaigns/{campaign}")
    check_entity(row["adGroup"], {"id", "status"}, set(), f"{owner}/adGroups/{group_id}")
    require(identifier(row["customer"]) == customer and identifier(row["campaign"]) == campaign
            and identifier(row["adGroup"]) == group_id, "RSA row belongs to another account, parent or group")
    require(lifecycle(row["campaign"]) == lifecycle(row["adGroup"]) == "PAUSED",
            "RSA parent and group must remain explicitly Paused")
    link = row["adGroupAd"]
    require(isinstance(link, dict), "Expected the selected ad-group ad entity")
    ad = link.get("ad")
    ad_id = identifier(ad)
    resource = f"{owner}/adGroupAds/{group_id}~{ad_id}"
    check_entity(link, {"resourceName", "status", "ad"}, set(), resource)
    check_entity(ad, {"id", "type", "responsiveSearchAd"}, URL_OPTIONS | FINAL_URLS | {"finalAppUrls"},
                 f"{owner}/ads/{ad_id}")
    require(lifecycle(link) == "PAUSED" and ad["type"] == "RESPONSIVE_SEARCH_AD",
            "Expected one new explicitly Paused responsive search ad")
    url = reviewed["final_url"]
    destinations = destination_urls(ad)
    require(destinations["final_urls"] == [url] and destinations["final_mobile_urls"] in ([], [url])
            and not any(url_options(ad).values()) and ad.get("finalAppUrls", []) == [],
            "Saved RSA destination differs or has unsafe ad-level URL overrides")
    rsa = ad["responsiveSearchAd"]
    check_entity(rsa, set(PIN_POSITIONS), {"path1", "path2"})
    require(rsa.get("path1", "") == rsa.get("path2", "") == "", "Unexpected saved RSA display paths")
    return {"ad_id": ad_id, "ad_group_ad_resource_name": resource, "ad_group_id": group_id,
            "campaign_id": campaign, "locale": group["locale"], "final_url": url, "status": "PAUSED",
            "provider_order_in_review": {
                kind: provider_order(rsa[kind], reviewed[kind], kind) for kind in PIN_POSITIONS
            }}


def verify(scope, review, children, *, scope_sha256, review_sha256, child_pins, not_before,
           before=None, before_sha256=None, after=None, after_sha256=None, after_not_before=None, now=None):
    require(valid_digest(scope_sha256) and valid_digest(review_sha256), "Expected pinned group scope and RSA review")
    require((before is None) == (before_sha256 is None) and (before is None or valid_digest(before_sha256)),
            "Expected the original before capture and its SHA-256 together")
    require((after is None) == (after_sha256 is None) == (after_not_before is None)
            and (after is None or before is not None and valid_digest(after_sha256)),
            "After reconciliation requires original before and after captures, SHA-256 pins and an after window")
    now = datetime.now(timezone.utc) if now is None else now
    account, parents, _, protected, groups = paused_scope(scope, "ads")
    native = check_native_readbacks("ads", groups.values(), children, child_pins, not_before, now,
                                    account, parents, protected)
    reviewed = reviewed_ads_by_group(groups, review, account)
    customer = account.replace("-", "")
    request = prepare_request(customer, groups)
    result = {"account_id": account, "scope_sha256": scope_sha256.lower(), "rsa_review_sha256": review_sha256.lower(),
              "native_group_readback_sha256": native["native_readback_sha256"], "selected_groups": len(groups), **HELD}
    if before is None:
        return {**result, "status": "RSA_SEARCH_REQUEST_ONLY", "capture_schema": SCHEMA,
                "capture_source": SOURCE, "request": request}
    group_time = capture_time(native["latest_native_readback_utc"])
    old, before_end = read_capture(before, account, request, group_time, now)
    require(not old, "Chosen groups must have no pre-existing ad rows in any status")
    result.update({"before_sha256": before_sha256.lower(),
                   "latest_before_utc": before_end.strftime(CAPTURE_TIME_FORMAT), "preexisting_ad_count": 0})
    if after is None:
        return {**result, "status": "MATCHED_EMPTY_PAUSED_RSA_BASELINE"}
    after_start = capture_time(after_not_before)
    require(before_end < after_start <= now, "After window must start after the entire original before capture")
    current, after_end = read_capture(after, account, request, after_start, now)
    require(len(current) == len(groups), "Expected exactly one new ad per chosen group")
    matched = {}
    for row in current:
        group_id = identifier(row.get("adGroup"))
        require(group_id in groups and group_id not in matched, "Unexpected or duplicate saved RSA group")
        matched[group_id] = reconcile_row(row, customer, groups[group_id], reviewed[group_id][0])
    require(len({row["ad_id"] for row in matched.values()}) == len(groups), "Duplicate saved RSA ID across chosen groups")
    return {**result, "status": "MATCHED_PAUSED_RSA_CREATION_DELTA", "after_sha256": after_sha256.lower(),
            "latest_after_utc": after_end.strftime(CAPTURE_TIME_FORMAT), "ads": [matched[group] for group in groups]}


def read_pinned(args):
    path, digest = args
    require(valid_digest(digest), "Invalid capture or review SHA-256")
    return pinned_capture(Path(path), digest), digest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--rsa-review", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--children", action="append", nargs=3, metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--request", action="store_true", help="Print the exact read-only Search request without sending it")
    parser.add_argument("--before", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after-not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    try:
        require(args.request != (args.before is not None) and (not args.request or args.after is None),
                "Choose request preparation or supply the original before capture")
        scope, scope_pin = read_pinned(args.scope)
        review, review_pin = read_pinned(args.rsa_review)
        children, pins = {}, {}
        for market, path, pin in args.children:
            require(market not in children, "Duplicate native group readback market")
            children[market], pins[market] = read_pinned((path, pin))
        before, before_pin = read_pinned(args.before) if args.before is not None else (None, None)
        after, after_pin = read_pinned(args.after) if args.after is not None else (None, None)
        result = verify(scope, review, children, scope_sha256=scope_pin, review_sha256=review_pin, child_pins=pins,
                        not_before=args.not_before, before=before, before_sha256=before_pin, after=after,
                        after_sha256=after_pin, after_not_before=args.after_not_before)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **HELD}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
