"""Prepare and check saved Google Ads v26 Search evidence for inherited asset sets."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_official_ads_readback import ACCOUNT, CUSTOMER
from check_offplan_ad_destinations import capture_time
from official_ads_asset_associations import ASSET_NAME, in_scope, native_name
from release_review_ads import planned_scope


SCHEMA = "bsre.offplan.inherited-asset-set-search.v1"
PHASES = {"links", "details"}
SET_NAME = re.compile(fr"customers/{CUSTOMER}/assetSets/[1-9][0-9]{{0,18}}")
STATUSES = {"ENABLED", "REMOVED"}
SCOPES = {
    "customer_asset_set": ("customerAssetSet", "customerAssetSets", None),
    "campaign_asset_set": ("campaignAssetSet", "campaignAssetSets", "campaign"),
    "ad_group_asset_set": ("adGroupAssetSet", "adGroupAssetSets", "adGroup"),
}


def initial_requests(scope):
    account, pools, selected, _ = planned_scope(scope)
    require(account == ACCOUNT, "Asset sets must be reviewed in the Real Estate account")
    groups = {native_name("adGroups", group): native_name("campaigns", pools[market]["id"])
              for market, group_ids in selected.items() for group in group_ids}
    parents = set(groups.values())
    fields = ("resource_name", "asset_set", "status")
    requests = {
        "customer_asset_set": search_request(CUSTOMER, "customer_asset_set", fields,
                                             f"customer.id = {CUSTOMER}", ("customer.id",)),
        "campaign_asset_set": search_request(CUSTOMER, "campaign_asset_set", (*fields, "campaign"),
                                             in_scope("campaign_asset_set.campaign", parents)),
        "ad_group_asset_set": search_request(CUSTOMER, "ad_group_asset_set", (*fields, "ad_group"),
                                             in_scope("ad_group_asset_set.ad_group", groups),
                                             ("ad_group.campaign",)),
    }
    return requests, parents, groups


def capture_requests(capture, scope_pin, phase, expected):
    require(phase in PHASES and isinstance(capture, dict) and capture.keys() == {
        "schema", "phase", "account_id", "scope_sha256", "observed_at_utc", "changes_made", "requests",
    } and capture["schema"] == SCHEMA and capture["phase"] == phase and capture["account_id"] == ACCOUNT
            and capture["scope_sha256"] == scope_pin and capture["changes_made"] is False
            and isinstance(capture["requests"], dict) and capture["requests"].keys() == expected.keys(),
            "Incomplete or mismatched asset-set evidence")
    return capture_time(capture["observed_at_utc"]), capture["requests"]


def check_links(requests, expected, parents, groups):
    enabled_sets, seen = set(), set()
    counts = {}
    for key, (kind, collection, owner_field) in SCOPES.items():
        rows = complete_rows(requests[key], expected[key], require_field_mask=True)
        enabled = 0
        for row in rows:
            link = row[kind]
            asset_set, state = link["assetSet"], link["status"]
            require(isinstance(asset_set, str) and SET_NAME.fullmatch(asset_set) and state in STATUSES,
                    "Asset set ownership or status needs resolution")
            owner = link[owner_field] if owner_field else None
            if owner_field == "campaign":
                require(owner in parents, "Asset set is outside the selected campaign")
            elif owner_field == "adGroup":
                require(owner in groups and row["adGroup"]["campaign"] == groups[owner],
                        "Asset set is outside the selected ad group or campaign")
            else:
                require(str(row["customer"]["id"]) == CUSTOMER, "Asset set belongs to a different Ads account")
            set_id = asset_set.rsplit("/", 1)[-1]
            name_id = f"{owner.rsplit('/', 1)[-1]}~{set_id}" if owner else set_id
            identity = link["resourceName"]
            require(identity == native_name(collection, name_id) and identity not in seen,
                    "Mismatched or repeated asset-set association")
            seen.add(identity)
            if state == "ENABLED":
                enabled_sets.add(asset_set)
                enabled += 1
        counts[key] = {"rows": len(rows), "enabled": enabled}
    return enabled_sets, counts


def detail_requests(sets):
    fields = ("resource_name", "id", "name", "type", "status", "location_group_parent_asset_set_id")
    member_fields = ("resource_name", "asset_set", "asset", "status")
    asset_fields = ("asset.resource_name", "asset.type", "asset.final_urls", "asset.final_mobile_urls",
                    "asset.tracking_url_template", "asset.final_url_suffix", "asset.url_custom_parameters",
                    "asset.page_feed_asset.page_url", "asset.location_asset.place_id",
                    "asset.location_asset.location_ownership_type")
    requests = {}
    values = sorted(sets)
    for offset in range(0, len(values), 100):
        chunk, number = values[offset:offset + 100], offset // 100 + 1
        requests[f"metadata_{number}"] = search_request(
            CUSTOMER, "asset_set", fields, in_scope("asset_set.resource_name", chunk))
        requests[f"members_{number}"] = search_request(
            CUSTOMER, "asset_set_asset", member_fields, in_scope("asset_set_asset.asset_set", chunk), asset_fields)
    return requests


def check_details(requests, expected, sets):
    observed_sets, seen_members, enabled_members = set(), set(), 0
    values = sorted(sets)
    for offset in range(0, len(values), 100):
        chunk, number = set(values[offset:offset + 100]), offset // 100 + 1
        metadata, members = f"metadata_{number}", f"members_{number}"
        rows = complete_rows(requests[metadata], expected[metadata], require_field_mask=True)
        for wrapper in rows:
            item = wrapper["assetSet"]
            name = item["resourceName"]
            require(name in chunk and name not in observed_sets and name == native_name("assetSets", item["id"])
                    and item["status"] == "ENABLED" and isinstance(item["type"], str)
                    and item["type"] not in {"", "UNKNOWN", "UNSPECIFIED"}, "Unresolved selected asset-set metadata")
            observed_sets.add(name)
        for wrapper in complete_rows(requests[members], expected[members], require_field_mask=True):
            link = wrapper["assetSetAsset"]
            asset, asset_set = link["asset"], link["assetSet"]
            require(asset_set in chunk and isinstance(asset, str) and ASSET_NAME.fullmatch(asset)
                    and link["status"] in STATUSES, "Asset-set member ownership or status needs resolution")
            identity = link["resourceName"]
            suffix = f"{asset_set.rsplit('/', 1)[-1]}~{asset.rsplit('/', 1)[-1]}"
            require(identity == native_name("assetSetAssets", suffix) and identity not in seen_members
                    and wrapper["asset"]["resourceName"] == asset, "Mismatched or repeated asset-set member")
            seen_members.add(identity)
            enabled_members += link["status"] == "ENABLED"
    require(observed_sets == sets, "Missing enabled asset-set metadata")
    return {"metadata_rows": len(observed_sets), "member_rows": len(seen_members), "enabled_members": enabled_members}


def prepare(scope, scope_pin, *, links=None, details=None):
    initial, parents, groups = initial_requests(scope)
    result = {"capture_schema": SCHEMA, "account_id": ACCOUNT, "scope_sha256": scope_pin, "requests": initial,
              "phase": "links", "automation_verified": False, "launch_authorized": False}
    require(details is None or links is not None, "Asset-set detail evidence needs pinned links")
    if links is None:
        return result

    link_time, link_rows = capture_requests(links, scope_pin, "links", initial)
    sets, counts = check_links(link_rows, initial, parents, groups)
    requested_details = detail_requests(sets)
    result.update(phase="details", requests=requested_details, link_counts=counts, enabled_asset_sets=len(sets),
                  links_observed_at_utc=links["observed_at_utc"])
    if not sets and details is None:
        result.update(phase="review", status="NO_ENABLED_ASSET_SET_LINKS_OBSERVED")
        return result
    if details is None:
        return result

    detail_time, detail_rows = capture_requests(details, scope_pin, "details", requested_details)
    require(detail_time >= link_time, "Asset-set details must follow the link observation")
    result.update(phase="review", requests={},
                  details_observed_at_utc=details["observed_at_utc"],
                  details=check_details(detail_rows, requested_details, sets),
                  status="ASSET_SET_DETAILS_COLLECTED_FOR_REVIEW")
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("scope", "links", "details"):
        parser.add_argument(f"--{key}", type=Path, required=key == "scope")
        parser.add_argument(f"--{key}-sha256", required=key == "scope")
    args = parser.parse_args()
    try:
        scope = pinned_capture(args.scope, args.scope_sha256)
        captures = {}
        for phase in PHASES:
            path, pin = getattr(args, phase), getattr(args, f"{phase}_sha256")
            require(bool(path) == bool(pin), "Each capture requires a path and digest")
            if path:
                captures[phase] = pinned_capture(path, pin, max_bytes=32 * 1024 * 1024)
        result = prepare(scope, args.scope_sha256, **captures)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, "Asset-set review held. Check the pinned scope and complete captured Search pages.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
