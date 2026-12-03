"""Replay private v26 UAE Buyers URL settings from complete saved Search responses."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import pinned_capture, require
from check_official_ads_readback import ACCOUNT, CUSTOMER
from official_ads_automation_inventory import verify_capture_scope


SCHEMA = "bsre.offplan.uae-url-options-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_UAE_URL_OPTIONS_SEARCH"
OWNER = f"customers/{CUSTOMER}"
CAMPAIGN = "24372566774"
KNOWN_RSAS = {"204397706154": "828621612892", "204397706314": "828621612895"}
STATUSES = ("ENABLED", "PAUSED", "REMOVED")
STATUS_VALUES = ", ".join(f"'{status}'" for status in STATUSES)
URL_OPTION_FIELDS = ("tracking_url_template", "final_url_suffix", "url_custom_parameters")
FINAL_URL_FIELDS = ("final_urls", "final_mobile_urls")
URL_OPTIONS = {"trackingUrlTemplate", "finalUrlSuffix", "urlCustomParameters"}
FINAL_URLS = {"finalUrls", "finalMobileUrls"}
REVIEW_ONLY = {"staged_scope_verified": False, "effective_url_overrides_verified": False,
               "activation_authorized": False, "provider_requests_executed": 0}
MAX_CAPTURE_BYTES = 2_000_000


def prepare_requests():
    parent = f"campaign.id = {CAMPAIGN}"
    groups = f"{parent} AND ad_group.id IN ({', '.join(KNOWN_RSAS)})"
    identity = ("customer.id", "campaign.id", "ad_group.id")
    return {
        "customer": search_request(CUSTOMER, "customer",
            ("id", "auto_tagging_enabled", "tracking_url_template", "final_url_suffix"), f"customer.id = {CUSTOMER}"),
        "campaign": search_request(CUSTOMER, "campaign",
            ("id", "status", *URL_OPTION_FIELDS, "ai_max_setting.enable_ai_max"),
            f"{parent} AND campaign.status IN ({STATUS_VALUES})", identity[:1]),
        "ad_groups": search_request(CUSTOMER, "ad_group", ("id", "status", "type", *URL_OPTION_FIELDS),
            f"{groups} AND ad_group.status IN ({STATUS_VALUES})", identity[:2]),
        "ads": search_request(CUSTOMER, "ad_group_ad",
            ("ad.id", "status", "ad.type", *(f"ad.{field}" for field in (*FINAL_URL_FIELDS, *URL_OPTION_FIELDS))),
            f"{groups} AND ad_group_ad.status IN ({STATUS_VALUES})", identity),
        "positive_keywords": search_request(CUSTOMER, "ad_group_criterion",
            ("criterion_id", "status", "type", "negative", "keyword.text", "keyword.match_type",
             *FINAL_URL_FIELDS, *URL_OPTION_FIELDS),
            f"{groups} AND ad_group_criterion.type = 'KEYWORD' AND ad_group_criterion.negative = FALSE"
            f" AND ad_group_criterion.status IN ({STATUS_VALUES})", identity),
    }


def identifier(entity, field="id"):
    require(isinstance(entity, dict), "Expected the selected Ads entity")
    value = entity.get(field)
    if type(value) is int:
        value = str(value)
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) and int(value) < 2**63,
            "Expected a positive Ads int64 identity")
    return value


def check_entity(entity, required, optional, resource_name=None):
    allowed = required | optional
    if resource_name is not None:
        allowed |= {"resourceName"}
    require(isinstance(entity, dict) and required <= entity.keys() <= allowed, "Unexpected or missing Ads entity fields")
    if resource_name is not None:
        require(entity.get("resourceName", resource_name) == resource_name, "Ads resource name differs from its identity")


def enum_field(entity, field):
    value = entity.get(field)
    require(isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", value),
            "Expected an explicit Ads provider enum")
    return value


def lifecycle(entity):
    value = enum_field(entity, "status")
    require(value in STATUSES, "Ads row has an unexpected lifecycle status")
    return value


def optional_boolean(entity, field):
    if field not in entity:
        return None
    value = entity[field]
    require(type(value) is bool, "Expected a boolean Ads setting")
    return value


def url_scalar(entity, field):
    value = entity.get(field, "")
    require(isinstance(value, str), "Expected a literal Ads URL setting")
    return value


def url_array(entity, field):
    value = entity.get(field, [])
    require(isinstance(value, list) and all(isinstance(entry, str) for entry in value),
            "Expected an array of literal Ads URLs")
    return value


def url_options(entity):
    # Exact selected masks and presence of the entity are verified before applying ProtoJSON defaults.
    parameters = entity.get("urlCustomParameters", [])
    require(isinstance(parameters, list), "Expected an array of Ads custom parameters")
    seen = set()
    projected = []
    for parameter in parameters:
        check_entity(parameter, {"key"}, {"value"})
        key, value = parameter["key"], url_scalar(parameter, "value")
        require(isinstance(key, str) and key and key not in seen, "Missing or duplicate Ads custom parameter key")
        seen.add(key)
        projected.append({"key": key, "value": value})
    return {
        "tracking_url_template": url_scalar(entity, "trackingUrlTemplate"),
        "final_url_suffix": url_scalar(entity, "finalUrlSuffix"),
        "url_custom_parameters": projected,
    }


def destination_urls(entity):
    return {"final_urls": url_array(entity, "finalUrls"), "final_mobile_urls": url_array(entity, "finalMobileUrls")}


def scoped_row(row, name, *, group=False):
    required = {"customer", name}
    if name != "customer":
        required.add("campaign")
    if group:
        required.add("adGroup")
    require(row.keys() == required, "Unexpected Ads row scope")
    customer = row["customer"]
    require(identifier(customer) == CUSTOMER, "Ads row belongs to another customer")
    if name != "customer":
        check_entity(customer, {"id"}, set(), OWNER)
        campaign = row["campaign"]
        require(identifier(campaign) == CAMPAIGN, "Ads row belongs to another campaign")
        if name != "campaign":
            check_entity(campaign, {"id"}, set(), f"{OWNER}/campaigns/{CAMPAIGN}")
    if group or name == "adGroup":
        related = row["adGroup"]
        group_id = identifier(related)
        require(group_id in KNOWN_RSAS, "Ads row belongs to another ad group")
        if name != "adGroup":
            check_entity(related, {"id"}, set(), f"{OWNER}/adGroups/{group_id}")
        return group_id
    return None


def verify(capture, capture_sha256, not_before, *, now=None):
    verify_capture_scope(capture, capture_sha256, not_before, now, schema=SCHEMA, source=SOURCE, label="UAE URL options")
    requests = prepare_requests()
    require(isinstance(capture["pages"], dict) and capture["pages"].keys() == requests.keys(),
            "Expected all five exact UAE URL-option searches")
    rows = {name: complete_rows(capture["pages"][name], request, require_field_mask=True)
            for name, request in requests.items()}
    require(len(rows["customer"]) == len(rows["campaign"]) == 1, "Expected one UAE customer and exact campaign")

    customer_row, campaign_row = rows["customer"][0], rows["campaign"][0]
    scoped_row(customer_row, "customer")
    scoped_row(campaign_row, "campaign")
    customer, campaign = customer_row["customer"], campaign_row["campaign"]
    check_entity(customer, {"id"}, {"autoTaggingEnabled", "trackingUrlTemplate", "finalUrlSuffix"}, OWNER)
    check_entity(campaign, {"id", "status"}, URL_OPTIONS | {"aiMaxSetting"}, f"{OWNER}/campaigns/{CAMPAIGN}")
    ai_max = campaign.get("aiMaxSetting", {})
    check_entity(ai_max, set(), {"enableAiMax"})
    customer_options = {
        "customer_id": CUSTOMER, "auto_tagging_enabled": optional_boolean(customer, "autoTaggingEnabled"),
        "tracking_url_template": url_scalar(customer, "trackingUrlTemplate"),
        "final_url_suffix": url_scalar(customer, "finalUrlSuffix"),
    }
    campaign_options = {
        "campaign_id": CAMPAIGN, "status": lifecycle(campaign),
        "ai_max_enabled": optional_boolean(ai_max, "enableAiMax"), **url_options(campaign),
    }

    groups = {}
    for row in rows["ad_groups"]:
        group_id = scoped_row(row, "adGroup")
        group = row["adGroup"]
        check_entity(group, {"id", "status", "type"}, URL_OPTIONS, f"{OWNER}/adGroups/{group_id}")
        require(group_id not in groups, "Duplicate UAE ad-group row")
        groups[group_id] = {"ad_group_id": group_id, "campaign_id": CAMPAIGN,
                            "status": lifecycle(group), "type": enum_field(group, "type"), **url_options(group)}
    require(groups.keys() == KNOWN_RSAS.keys(), "Expected both exact UAE ad-group rows")

    ads = {}
    for row in rows["ads"]:
        group_id = scoped_row(row, "adGroupAd", group=True)
        link = row["adGroupAd"]
        require(isinstance(link, dict), "Expected the selected ad-group ad entity")
        ad = link.get("ad")
        ad_id = identifier(ad)
        check_entity(link, {"ad", "status"}, set(), f"{OWNER}/adGroupAds/{group_id}~{ad_id}")
        check_entity(ad, {"id", "type"}, URL_OPTIONS | FINAL_URLS, f"{OWNER}/ads/{ad_id}")
        key = (group_id, ad_id)
        require(key not in ads, "Duplicate UAE ad-group ad row")
        ads[key] = {"ad_id": ad_id, "campaign_id": CAMPAIGN, "ad_group_id": group_id,
                    "status": lifecycle(link), "type": enum_field(ad, "type"), **destination_urls(ad), **url_options(ad)}

    keywords = {}
    for row in rows["positive_keywords"]:
        group_id = scoped_row(row, "adGroupCriterion", group=True)
        criterion = row["adGroupCriterion"]
        criterion_id = identifier(criterion, "criterionId")
        check_entity(criterion, {"criterionId", "status", "type", "keyword"}, URL_OPTIONS | FINAL_URLS | {"negative"},
                     f"{OWNER}/adGroupCriteria/{group_id}~{criterion_id}")
        negative = optional_boolean(criterion, "negative")
        require(criterion["type"] == "KEYWORD" and negative is not True, "Unexpected non-positive keyword row")
        keyword = criterion["keyword"]
        check_entity(keyword, {"text", "matchType"}, set())
        require(isinstance(keyword["text"], str) and bool(keyword["text"]), "Expected literal Ads keyword text")
        key = (group_id, criterion_id)
        require(key not in keywords, "Duplicate UAE positive keyword row")
        keywords[key] = {"criterion_id": criterion_id, "campaign_id": CAMPAIGN, "ad_group_id": group_id,
                         "status": lifecycle(criterion), "type": criterion["type"], "negative": negative,
                         "text": keyword["text"], "match_type": enum_field(keyword, "matchType"),
                         **destination_urls(criterion), **url_options(criterion)}

    return {
        "status": "UAE_URL_OPTIONS_SOURCE_REVIEW", "account_id": ACCOUNT, "capture_sha256": capture_sha256,
        "observed_at_utc": capture["observed_at_utc"], "row_counts": {name: len(value) for name, value in rows.items()},
        "customer": customer_options, "campaign": campaign_options, "ad_groups": list(groups.values()),
        "ads": list(ads.values()), "positive_keywords": list(keywords.values()),
        "known_rsa_statuses": {ad_id: ads.get((group_id, ad_id), {}).get("status")
                               for group_id, ad_id in KNOWN_RSAS.items()},
        **REVIEW_ONLY,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="?")
    parser.add_argument("sha256", nargs="?")
    parser.add_argument("--not-before")
    parser.add_argument("--request", action="store_true", help="Print the five read-only requests without sending them")
    args = parser.parse_args()
    if args.request and not any((args.capture, args.sha256, args.not_before)):
        print(json.dumps(prepare_requests(), indent=2))
        return 0
    if args.request or not all((args.capture, args.sha256, args.not_before)):
        parser.error("Provide a capture, SHA-256 and --not-before, or use --request")
    try:
        capture = pinned_capture(args.capture, args.sha256, max_bytes=MAX_CAPTURE_BYTES)
        result = verify(capture, args.sha256.lower(), args.not_before)
    except (OSError, KeyError, TypeError, AttributeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **REVIEW_ONLY}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
