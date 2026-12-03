"""Replay the original Ads Search captures for the selected inherited-asset scope."""

from ads_search_pages import complete_rows
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_offplan_ad_destinations import capture_time
from official_ads_asset_associations import prepare as prepare_direct
from official_ads_asset_sets import prepare as prepare_sets
from release_review_ads import pin


DOCUMENT = "ads_inherited_assets"
SCHEMA = "bsre.offplan.current-inherited-assets.v1"
HOLD = "Incomplete or out-of-scope inherited asset Search evidence"


def check_direct_details(capture, prepared, association_time):
    expected = prepared["requests"]
    if not expected:
        require(capture is None, HOLD)
        return association_time

    require(isinstance(capture, dict) and capture.keys() == {"observed_at_utc", "requests"}, HOLD)
    observed = capture_time(capture["observed_at_utc"])
    captured = capture["requests"]
    require(observed >= association_time and isinstance(captured, dict) and captured.keys() == expected.keys(), HOLD)
    for key, request in expected.items():
        names = prepared["asset_resource_names_by_request"][key]
        rows = complete_rows(captured[key], request, require_field_mask=True)
        observed_names = []
        for row in rows:
            require(row.keys() == {"asset"} and isinstance(row["asset"], dict), HOLD)
            asset = row["asset"]
            name, asset_type = asset.get("resourceName"), asset.get("type")
            require(isinstance(name, str) and name in names
                    and isinstance(asset_type, str) and asset_type not in {"", "UNKNOWN", "UNSPECIFIED"}, HOLD)
            observed_names.append(name)
        require(sorted(observed_names) == names, HOLD)
    return observed


def verify_inherited_assets(documents, pins, *, not_before, now):
    captured = documents[DOCUMENT]
    require(all(pin(pins.get(name)) for name in (DOCUMENT, "ads_scope", "ads_destination_review"))
            and isinstance(captured, dict)
            and captured.keys() == {
                "schema", "direct_associations", "direct_details", "asset_set_links", "asset_set_details",
            } and captured["schema"] == SCHEMA, HOLD)
    scope, scope_pin = documents["ads_scope"], pins["ads_scope"]
    direct, links = captured["direct_associations"], captured["asset_set_links"]
    require(isinstance(direct, dict) and isinstance(links, dict), HOLD)
    prepared = prepare_direct(scope, scope_pin, documents["ads_destination_review"],
                              pins["ads_destination_review"], capture=direct)
    association_time = capture_time(direct["observed_at_utc"])
    direct_time = check_direct_details(captured["direct_details"], prepared, association_time)

    set_details = captured["asset_set_details"]
    sets = prepare_sets(scope, scope_pin, links=links, details=set_details)
    links_time = capture_time(links["observed_at_utc"])
    require((set_details is not None) == bool(sets["enabled_asset_sets"]), HOLD)
    set_time = capture_time(sets.get("details_observed_at_utc", links["observed_at_utc"]))
    latest = max(direct_time, set_time)
    require(not_before <= min(association_time, links_time) <= latest <= now, HOLD)
    return {
        "inherited_assets_sha256": pins[DOCUMENT],
        "latest_readback_utc": latest.strftime(CAPTURE_TIME_FORMAT),
        "direct_association_counts": prepared["association_counts"],
        "distinct_direct_assets": prepared["distinct_account_owned_assets"],
        "asset_set_link_counts": sets["link_counts"],
        "enabled_asset_sets": sets["enabled_asset_sets"],
        "asset_set_details": sets.get("details"),
        "automation_verified": False,
        "launch_authorized": False,
    }
