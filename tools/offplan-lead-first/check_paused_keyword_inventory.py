"""Prepare and replay read-only v26 Search for reviewed paused purchase keywords."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, require
from check_native_draft_readback import exact_fields
from check_native_paused_children import check_native_readbacks, paused_scope
from check_offplan_ad_destinations import capture_time, valid_digest
from official_ads_url_inventory import (
    FINAL_URL_FIELDS, FINAL_URLS, STATUS_VALUES, URL_OPTION_FIELDS, URL_OPTIONS, check_entity,
    destination_urls, identifier, lifecycle, optional_boolean, url_options,
)
from purchase_keyword_review import MATCH_TYPES, reviewed_keyword_identities


SCHEMA = "bsre.offplan.paused-keyword-search-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_KEYWORD_SEARCH"
FIELDS = (
    "resource_name", "criterion_id", "status", "type", "negative", "keyword.text", "keyword.match_type",
    *FINAL_URL_FIELDS, *URL_OPTION_FIELDS,
)
ATTRIBUTED = ("customer.id", "campaign.id", "campaign.status", "ad_group.id", "ad_group.status")
HELD = {"provider_requests_executed": 0, "apply_authorized": False, "activation_authorized": False}
PHASE_FIELDS = {"schema", "source", "account_id", "changes_made", "started_at_utc", "completed_at_utc", "pages"}


def prepare_request(customer, groups):
    campaign_ids = ", ".join(sorted({group["campaign_id"] for group in groups.values()}))
    group_ids = ", ".join(sorted(groups))
    return search_request(customer, "ad_group_criterion", FIELDS,
                          f"campaign.id IN ({campaign_ids}) AND ad_group.id IN ({group_ids})"
                          " AND ad_group_criterion.type = 'KEYWORD' AND ad_group_criterion.negative = FALSE"
                          f" AND ad_group_criterion.status IN ({STATUS_VALUES})", ATTRIBUTED)


def read_capture(capture, account, request, earliest, now):
    exact_fields(capture, PHASE_FIELDS, "Expected complete original paused keyword Search captures")
    require(capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == account and capture["changes_made"] is False,
            "Expected read-only keyword Search captures for the Real Estate account")
    start = capture_time(capture["started_at_utc"])
    end = capture_time(capture["completed_at_utc"])
    require(earliest <= start <= end <= now, "Keyword Search capture is outside its action window")
    return complete_rows(capture["pages"], request, require_field_mask=True), end


def reconcile_row(row, customer, groups):
    exact_fields(row, {"customer", "campaign", "adGroup", "adGroupCriterion"}, "Unexpected keyword Search row fields")
    group_id = identifier(row["adGroup"])
    require(group_id in groups, "Unexpected saved keyword group")
    group = groups[group_id]
    owner = f"customers/{customer}"
    campaign_id = group["campaign_id"]
    check_entity(row["customer"], {"id"}, set(), owner)
    check_entity(row["campaign"], {"id", "status"}, set(), f"{owner}/campaigns/{campaign_id}")
    check_entity(row["adGroup"], {"id", "status"}, set(), f"{owner}/adGroups/{group_id}")
    require(identifier(row["customer"]) == customer and identifier(row["campaign"]) == campaign_id,
            "Keyword row belongs to another account or campaign")
    require(lifecycle(row["campaign"]) == lifecycle(row["adGroup"]) == "PAUSED",
            "Keyword parent and group must remain explicitly Paused")

    criterion = row["adGroupCriterion"]
    criterion_id = identifier(criterion, "criterionId")
    resource = f"{owner}/adGroupCriteria/{group_id}~{criterion_id}"
    check_entity(criterion, {"resourceName", "criterionId", "status", "type", "keyword"},
                 FINAL_URLS | URL_OPTIONS | {"negative"}, resource)
    require(criterion["type"] == "KEYWORD" and optional_boolean(criterion, "negative") is not True
            and lifecycle(criterion) == "PAUSED", "Expected an explicitly Paused positive keyword criterion")
    require(not any(destination_urls(criterion).values()) and not any(url_options(criterion).values()),
            "Saved keyword has an unreviewed criterion-level URL override")
    keyword = criterion["keyword"]
    check_entity(keyword, {"text", "matchType"}, set())
    text, match = keyword["text"], keyword["matchType"]
    require(isinstance(text, str) and isinstance(match, str) and match in MATCH_TYPES,
            "Expected a literal Exact or Phrase keyword")
    return {"criterion_id": criterion_id, "criterion_resource_name": resource, "campaign_id": campaign_id,
            "ad_group_id": group_id, "locale": group["locale"], "keyword": text, "match_type": match,
            "status": "PAUSED"}


def verify(scope, review, children, *, scope_sha256, review_sha256, child_pins, not_before,
           before=None, before_sha256=None, after=None, after_sha256=None, after_not_before=None, now=None):
    require(valid_digest(scope_sha256) and valid_digest(review_sha256), "Expected pinned keyword scope and review")
    require((before is None) == (before_sha256 is None) and (before is None or valid_digest(before_sha256)),
            "Expected the original before capture and its SHA-256 together")
    require((after is None) == (after_sha256 is None) == (after_not_before is None)
            and (after is None or before is not None and valid_digest(after_sha256)),
            "After reconciliation requires original before and after captures, SHA-256 pins and an after window")
    now = datetime.now(timezone.utc) if now is None else now
    account, parents, _, protected, groups = paused_scope(scope, "keywords")
    expected = reviewed_keyword_identities(groups, review, review_sha256)
    native = check_native_readbacks("keywords", groups.values(), children, child_pins, not_before, now,
                                    account, parents, protected)
    customer = account.replace("-", "")
    request = prepare_request(customer, groups)
    result = {"account_id": account, "scope_sha256": scope_sha256.lower(), "keyword_review_sha256": review_sha256.lower(),
              "native_group_readback_sha256": native["native_readback_sha256"], "selected_groups": len(groups),
              "reviewed_keyword_placements": len(expected), **HELD}
    if before is None:
        return {**result, "status": "KEYWORD_SEARCH_REQUEST_ONLY", "capture_schema": SCHEMA,
                "capture_source": SOURCE, "request": request}
    group_time = capture_time(native["latest_native_readback_utc"])
    original, before_end = read_capture(before, account, request, group_time, now)
    require(not original, "Chosen groups must have no pre-existing positive keyword rows in any status")
    result.update({"before_sha256": before_sha256.lower(), "latest_before_utc": before_end.strftime(CAPTURE_TIME_FORMAT),
                   "preexisting_keyword_count": 0})
    if after is None:
        return {**result, "status": "MATCHED_EMPTY_PAUSED_KEYWORD_BASELINE"}
    after_start = capture_time(after_not_before)
    require(before_end < after_start <= now, "After window must start after the entire original before capture")
    current, after_end = read_capture(after, account, request, after_start, now)
    require(len(current) == len(expected), "Saved keyword result count differs from the complete reviewed set")
    matched, resources = {}, set()
    for row in current:
        keyword = reconcile_row(row, customer, groups)
        identity = (keyword["ad_group_id"], keyword["keyword"], keyword["match_type"])
        resource = keyword["criterion_resource_name"]
        require(identity in expected and identity not in matched and resource not in resources,
                "Saved keyword or criterion identity differs from the unique reviewed placements")
        matched[identity] = keyword
        resources.add(resource)
    return {**result, "status": "MATCHED_PAUSED_KEYWORD_CREATION_DELTA", "after_sha256": after_sha256.lower(),
            "latest_after_utc": after_end.strftime(CAPTURE_TIME_FORMAT), "keywords": [matched[key] for key in sorted(matched)]}


def read_pinned(args):
    path, digest = args
    require(valid_digest(digest), "Invalid capture or review SHA-256")
    return pinned_capture(Path(path), digest), digest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scope", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--purchase-review", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--children", action="append", nargs=3, metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--request", action="store_true", help="Print the read-only Search request without sending it")
    parser.add_argument("--before", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after-not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    try:
        require(args.request != (args.before is not None) and (not args.request or args.after is None),
                "Choose request preparation or supply the original before capture")
        scope, scope_pin = read_pinned(args.scope)
        review, review_pin = read_pinned(args.purchase_review)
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
