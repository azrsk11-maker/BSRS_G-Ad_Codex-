"""Replay the original Ads Search captures and verify the selected funnel's asset routes."""

from hashlib import sha256
import json

from ads_search_pages import complete_rows
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_offplan_ad_destinations import capture_time
from official_ads_asset_associations import prepare as prepare_direct
from official_ads_asset_sets import prepare as prepare_sets
from release_review_ads import format_utc_milliseconds, pin
from release_review_keyword_state import observation_time


DOCUMENT = "ads_inherited_assets"
SERVING_DOCUMENT = "ads_serving_inherited_assets"
SCHEMA = "bsre.offplan.current-inherited-assets.v3"
AUTOMATED_ASSET_SOURCE = "AUTHENTICATED_GOOGLE_ADS_AUTOMATED_ASSET_SETTINGS"
AUTOMATED_CONTROLS = ("dynamic_sitelinks", "automated_locations", "automated_apps", "automated_promotions")
HOLD = "Incomplete or out-of-scope inherited asset Search evidence"
ROUTE_HOLD = "An enabled Ads asset can route outside the reviewed enquiry funnel"
CONTROL_HOLD = "Automated Ads route settings require complete authenticated Off readback"
PASSIVE_FIELDS = {
    "TEXT": {"HEADLINE", "LONG_HEADLINE", "DESCRIPTION", "BUSINESS_NAME"},
    "IMAGE": {"AD_IMAGE", "LOGO", "LANDSCAPE_LOGO", "BUSINESS_LOGO", "MARKETING_IMAGE",
              "SQUARE_MARKETING_IMAGE", "PORTRAIT_MARKETING_IMAGE"},
    "CALLOUT": {"CALLOUT"},
    "STRUCTURED_SNIPPET": {"STRUCTURED_SNIPPET"},
}
URL_OVERRIDES = {"trackingUrlTemplate": "", "finalUrlSuffix": "", "urlCustomParameters": []}


def check_direct_details(capture, prepared, association_time):
    expected = prepared["requests"]
    if not expected:
        require(capture is None, HOLD)
        return association_time, {}

    require(isinstance(capture, dict) and capture.keys() == {"observed_at_utc", "requests"}, HOLD)
    observed = capture_time(capture["observed_at_utc"])
    captured = capture["requests"]
    require(observed >= association_time and isinstance(captured, dict) and captured.keys() == expected.keys(), HOLD)
    details = {}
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
            details[name] = asset
        require(sorted(observed_names) == names, HOLD)
    return observed, details


def check_enabled_routes(relations, details):
    effective = {}
    for identity, relation in relations.items():
        resource_name = relation["asset"]
        asset = details[resource_name]
        asset_type, field_type = asset["type"], relation["field_type"]
        require(all(asset.get(key, empty) == empty for key, empty in URL_OVERRIDES.items()), ROUTE_HOLD)
        desktop = asset.get("finalUrls", [])
        mobile = asset.get("finalMobileUrls", [])
        if field_type == asset_type == "SITELINK":
            # A single recorded destination must be common to every reviewed ad that can inherit the link.
            allowed = relation["affected_reviewed_urls"]
            require(len(allowed) == 1 and desktop == allowed and mobile in ([], allowed), ROUTE_HOLD)
        else:
            require(field_type in PASSIVE_FIELDS.get(asset_type, ()) and desktop == mobile == [], ROUTE_HOLD)
        text, sitelink = asset.get("textAsset", {}), asset.get("sitelinkAsset", {})
        require(isinstance(text, dict) and isinstance(sitelink, dict), HOLD)
        observed_details = {"association_source": relation["source"], "asset_source": asset.get("source", ""),
                            "pinned_field": relation["pinned_field"],
                            "name": asset.get("name", ""), "text": text.get("text", ""),
                            "link_text": sitelink.get("linkText", ""),
                            "description1": sitelink.get("description1", ""),
                            "description2": sitelink.get("description2", "")}
        require(all(isinstance(value, str) for value in observed_details.values()), HOLD)
        if asset_type == "CALLOUT":
            callout = asset.get("calloutAsset")
            require(isinstance(callout, dict) and isinstance(callout.get("calloutText"), str)
                    and bool(callout["calloutText"].strip()), HOLD)
            observed_details["callout_text"] = callout["calloutText"]
        elif asset_type == "STRUCTURED_SNIPPET":
            snippet = asset.get("structuredSnippetAsset")
            require(isinstance(snippet, dict) and isinstance(snippet.get("header"), str)
                    and bool(snippet["header"].strip()), HOLD)
            values = snippet.get("values")
            require(isinstance(values, list) and 3 <= len(values) <= 10
                    and all(isinstance(value, str) and bool(value.strip()) for value in values), HOLD)
            observed_details["structured_snippet_header"] = snippet["header"]
            observed_details["structured_snippet_values"] = values
        effective[identity] = {"asset": resource_name, "type": asset_type, "field_type": field_type,
                               "desktop": desktop, "mobile": mobile, "observed_details": observed_details}
    return effective


def check_automated_controls(controls, account_id):
    require(isinstance(controls, dict)
            and controls.keys() == {"account_id", "source", "captured_at_utc", *AUTOMATED_CONTROLS}
            and controls["account_id"] == account_id and controls["source"] == AUTOMATED_ASSET_SOURCE
            and all(controls[key] == "Off" for key in AUTOMATED_CONTROLS), CONTROL_HOLD)
    return observation_time(controls["captured_at_utc"])


def verify_inherited_assets(documents, pins, *, not_before, now, document_name=DOCUMENT):
    require(document_name in (DOCUMENT, SERVING_DOCUMENT), HOLD)
    captured = documents[document_name]
    require(all(pin(pins.get(name)) for name in (document_name, "ads_scope", "ads_destination_review"))
            and isinstance(captured, dict)
            and captured.keys() == {
                "schema", "direct_associations", "direct_details", "asset_set_links", "asset_set_details",
                "automated_asset_controls",
            } and captured["schema"] == SCHEMA, HOLD)
    scope, scope_pin = documents["ads_scope"], pins["ads_scope"]
    direct, links = captured["direct_associations"], captured["asset_set_links"]
    require(isinstance(direct, dict) and isinstance(links, dict), HOLD)
    prepared = prepare_direct(scope, scope_pin, documents["ads_destination_review"],
                              pins["ads_destination_review"], capture=direct)
    association_time = capture_time(direct["observed_at_utc"])
    direct_time, details = check_direct_details(captured["direct_details"], prepared, association_time)

    set_details = captured["asset_set_details"]
    sets = prepare_sets(scope, scope_pin, links=links, details=set_details)
    links_time = capture_time(links["observed_at_utc"])
    require((set_details is not None) == bool(sets["enabled_asset_sets"]), HOLD)
    set_time = capture_time(sets.get("details_observed_at_utc", links["observed_at_utc"]))
    require(sets["enabled_asset_sets"] == 0, ROUTE_HOLD)
    routes = check_enabled_routes(prepared["enabled_direct_relations"], details)
    controls_at = check_automated_controls(captured["automated_asset_controls"], prepared["account_id"])
    latest = max(direct_time, set_time, controls_at)
    require(not_before <= min(association_time, links_time, controls_at) <= latest <= now, HOLD)
    route_scope = {"scope_sha256": scope_pin, "ad_review_sha256": pins["ads_destination_review"],
                   "enabled_routes": routes, "automated_controls": dict.fromkeys(AUTOMATED_CONTROLS, "Off")}
    route_bytes = json.dumps(route_scope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "inherited_assets_sha256": pins[document_name],
        "effective_route_scope_sha256": sha256(route_bytes).hexdigest(),
        "latest_readback_utc": (format_utc_milliseconds(latest) if latest.microsecond
                                else latest.strftime(CAPTURE_TIME_FORMAT)),
        "direct_association_counts": prepared["association_counts"],
        "distinct_direct_assets": prepared["distinct_account_owned_assets"],
        "asset_set_link_counts": sets["link_counts"],
        "enabled_asset_sets": sets["enabled_asset_sets"],
        "asset_set_details": sets.get("details"),
        "automated_asset_controls_verified": True,
        "automation_verified": False,
        "launch_authorized": False,
    }
