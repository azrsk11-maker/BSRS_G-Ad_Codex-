"""Prepare read-only v26 Search requests for the reviewed off-plan asset scope."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_official_ads_readback import ACCOUNT, CUSTOMER
from check_offplan_ad_destinations import capture_time, check_review
from release_review_ads import planned_scope


ASSOCIATION_FIELDS = ("resource_name", "asset", "field_type", "status", "primary_status",
                      "primary_status_reasons", "source")
RSA_FIELDS = ("resource_name", "ad_group_ad", "asset", "field_type", "enabled", "pinned_field", "source")
ASSET_FIELDS = (
    "resource_name", "type", "source", "name", "text_asset.text", "final_urls", "final_mobile_urls",
    "tracking_url_template", "final_url_suffix", "url_custom_parameters", "sitelink_asset.link_text",
    "sitelink_asset.description1", "sitelink_asset.description2", "call_asset.country_code", "call_asset.phone_number",
    "callout_asset.callout_text", "structured_snippet_asset.header", "structured_snippet_asset.values",
    "business_message_asset.message_provider", "business_message_asset.whatsapp_info.country_code",
    "business_message_asset.whatsapp_info.phone_number", "lead_form_asset.privacy_policy_url",
)
ASSET_NAME = re.compile(fr"customers/{CUSTOMER}/assets/[1-9][0-9]{{0,18}}")
LINK_STATUSES = {"ENABLED", "PAUSED", "REMOVED"}
CAPTURE_SCHEMA = "bsre.offplan.ads-asset-association-search.v1"


def native_name(collection, identifier):
    return f"customers/{CUSTOMER}/{collection}/{identifier}"


def in_scope(field, values):
    return field + " IN (" + ", ".join(f"'{value}'" for value in sorted(values)) + ")"


def prepare(scope, scope_pin, review, review_pin, capture=None):
    account, pools, selected, _ = planned_scope(scope)
    require(account == ACCOUNT, "Check asset scope in the selected Real Estate account")
    groups = {group: (market, pools[market]["id"]) for market, group_ids in selected.items() for group in group_ids}
    reviewed = check_review(review, ACCOUNT, scope_pin, groups)
    parents = {native_name("campaigns", parent) for _, parent in groups.values()}
    ad_groups = {native_name("adGroups", group) for group in groups}
    ads = {native_name("adGroupAds", f"{row['ad_group_id']}~{ad}") for ad, row in reviewed.items()}
    initial = {
        "account_assets": search_request(CUSTOMER, "customer_asset", ASSOCIATION_FIELDS,
                                         f"customer.id = {CUSTOMER}", ("customer.id",)),
        "campaign_assets": search_request(CUSTOMER, "campaign_asset", (*ASSOCIATION_FIELDS, "campaign"),
                                          in_scope("campaign_asset.campaign", parents)),
        "group_assets": search_request(CUSTOMER, "ad_group_asset", (*ASSOCIATION_FIELDS, "ad_group"),
                                       in_scope("ad_group_asset.ad_group", ad_groups), ("ad_group.campaign",)),
        "rsa_assets": search_request(CUSTOMER, "ad_group_ad_asset_view", RSA_FIELDS,
                                     in_scope("ad_group_ad_asset_view.ad_group_ad", ads)),
    }
    result = {"account_id": ACCOUNT, "scope_sha256": scope_pin, "ad_review_sha256": review_pin,
              "capture_schema": CAPTURE_SCHEMA, "requests": initial, "launch_authorized": False,
              "automation_or_asset_sets_verified": False}
    if capture is None:
        return result

    require(capture.keys() == {"schema", "account_id", "scope_sha256", "ad_review_sha256", "observed_at_utc",
                               "changes_made", "requests"}
            and capture["schema"] == CAPTURE_SCHEMA and capture["account_id"] == ACCOUNT
            and capture["scope_sha256"] == scope_pin and capture["ad_review_sha256"] == review_pin
            and capture["changes_made"] is False
            and isinstance(capture["requests"], dict) and capture["requests"].keys() == initial.keys(),
            "Incomplete or mismatched direct asset association capture")
    capture_time(capture["observed_at_utc"])
    parent_for_group = {native_name("adGroups", group): native_name("campaigns", parent)
                        for group, (_, parent) in groups.items()}
    route_scopes = {key: {} for key in initial}
    route_scopes["account_assets"][CUSTOMER] = set()
    for ad, row in reviewed.items():
        url = row["final_url"]
        campaign = native_name("campaigns", row["campaign_id"])
        group = native_name("adGroups", row["ad_group_id"])
        route_scopes["account_assets"][CUSTOMER].add(url)
        route_scopes["campaign_assets"].setdefault(campaign, set()).add(url)
        route_scopes["group_assets"].setdefault(group, set()).add(url)
        route_scopes["rsa_assets"][native_name("adGroupAds", f"{row['ad_group_id']}~{ad}")] = {url}
    assets, counts, enabled = linked_assets(capture["requests"], initial, parents, parent_for_group, ads, route_scopes)
    values = sorted(assets)
    asset_batches = {
        f"asset_details_{offset // 100 + 1}": values[offset:offset + 100]
        for offset in range(0, len(values), 100)
    }
    result["requests"] = {
        key: search_request(CUSTOMER, "asset", ASSET_FIELDS, in_scope("asset.resource_name", batch))
        for key, batch in asset_batches.items()
    }
    result["asset_resource_names_by_request"] = asset_batches
    result["association_counts"] = counts
    result["distinct_account_owned_assets"] = len(assets)
    result["association_observed_at_utc"] = capture["observed_at_utc"]
    result["enabled_direct_relations"] = enabled
    return result


def linked_assets(captured, initial, parents, parent_for_group, ads, route_scopes):
    resources = {"account_assets": ("customerAsset", "customerAssets"),
                 "campaign_assets": ("campaignAsset", "campaignAssets"),
                 "group_assets": ("adGroupAsset", "adGroupAssets"),
                 "rsa_assets": ("adGroupAdAssetView", "adGroupAdAssetViews")}
    assets, counts, enabled = set(), {}, {}
    seen = set()
    for key, request in initial.items():
        kind, collection = resources[key]
        rows = complete_rows(captured[key], request, require_field_mask=True)
        counts[key] = len(rows)
        for wrapper in rows:
            relation = wrapper[kind]
            asset, identity = relation["asset"], relation["resourceName"]
            field_type = relation["fieldType"]
            require(isinstance(asset, str) and ASSET_NAME.fullmatch(asset) and isinstance(field_type, str)
                    and re.fullmatch(r"[A-Z][A-Z0-9_]*", field_type), "Unresolved external asset or unknown field type")
            # ProtoJSON can omit the default false value on the RSA view.
            if key == "rsa_assets":
                active = relation.get("enabled", False)
                require(type(active) is bool, "Unresolved RSA asset link status")
            else:
                require(relation.get("status") in LINK_STATUSES, "Unresolved asset link status")
                active = relation["status"] == "ENABLED"
            owner_prefix = ""
            if key == "account_assets":
                owner = str(wrapper["customer"]["id"])
                require(owner == CUSTOMER, "Asset association belongs to another account")
            elif key == "campaign_assets":
                owner = relation["campaign"]
                require(owner in parents, "Asset association is outside the selected campaigns")
                owner_prefix = owner.rsplit("/", 1)[-1] + "~"
            elif key == "group_assets":
                owner = relation["adGroup"]
                require(owner in parent_for_group and wrapper["adGroup"]["campaign"] == parent_for_group[owner],
                        "Asset association has a different campaign or ad group")
                owner_prefix = owner.rsplit("/", 1)[-1] + "~"
            else:
                owner = relation["adGroupAd"]
                require(owner in ads, "Asset association is outside the reviewed ads")
                owner_prefix = owner.rsplit("/", 1)[-1] + "~"
            expected = native_name(collection, f"{owner_prefix}{asset.rsplit('/', 1)[-1]}~{field_type}")
            require(identity == expected and identity not in seen, "Unrecognized or duplicate asset association")
            seen.add(identity)
            assets.add(asset)
            if active:
                enabled[identity] = {"asset": asset, "field_type": field_type,
                                     "source": relation.get("source", ""),
                                     "pinned_field": relation.get("pinnedField", "") if key == "rsa_assets" else "",
                                     "affected_reviewed_urls": sorted(route_scopes[key][owner])}
    return assets, counts, enabled


def main():
    parser = ArgumentParser(description=__doc__)
    for field in ("scope", "ad-review", "capture"):
        required = field != "capture"
        parser.add_argument(f"--{field}", type=Path, required=required)
        parser.add_argument(f"--{field}-sha256", required=required)
    args = parser.parse_args()
    try:
        require(bool(args.capture) == bool(args.capture_sha256), "A capture path and hash are required together")
        capture = (pinned_capture(args.capture, args.capture_sha256, max_bytes=32 * 1024 * 1024)
                   if args.capture else None)
        result = prepare(pinned_capture(args.scope, args.scope_sha256), args.scope_sha256,
                         pinned_capture(args.ad_review, args.ad_review_sha256), args.ad_review_sha256, capture)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.exit(1, "Direct asset association preparation held. Check the pinned scope and captured Search pages.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
