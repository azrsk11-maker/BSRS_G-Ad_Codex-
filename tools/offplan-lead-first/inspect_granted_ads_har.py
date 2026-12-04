"""Extract the network fields for one reviewed Ads grant from a private Chrome HAR."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from check_ads_settings_readback import require
from check_current_offplan_release import PHONE_PROFILE, WITHDRAWAL_PROFILE, digest, exact_fields, instant, read_pinned
from release_review_common import (
    JOINED_RETRY_PROFILE, JOINED_RETRY_RELEASE, MAX_HAR_BYTES, PHONE_RELEASE, WITHDRAWAL_REVIEW_RELEASE,
    regional_advertising_policy,
)
from release_review_hosted import (
    ADS_SCRIPT_ORIGIN, ADS_SCRIPT_PATHS, CANONICAL_PAGE_ID, CONFIG_SCHEMA, DESTINATION_SHA256, GTM_PUBLIC_ID, INDIA,
    INDIA_PAGE_ID, LOCALES, PROTECTED_PAGE_IDS, PROVIDER_RECEIPT_FIELDS, ROUTE_RECEIPT_ADS_BINDINGS, SITE, UAE,
    _observation,
)


SCHEMA = "bsre.offplan.granted-ads-har-review.v1"
REGIONAL_SCHEMA = "bsre.offplan.granted-ads-har-review.v2"
MAX_ENTRIES = 2_000
REVIEW_FIELDS = {
    "schema", "scope", "landing_url", "page_id", "configuration_sha256",
    "gtm_public_id", "ads_tag_id", "grant_observed_at_utc", "observed_at_utc",
}
REGIONAL_REVIEW_FIELDS = REVIEW_FIELDS | {"profile", "configuration_receipt_sha256"}
REGIONAL_RECEIPT_PINS = ROUTE_RECEIPT_ADS_BINDINGS.keys() | {"hosted_route_receipt_sha256"}
REGIONAL_RECEIPT_FIELDS = PROVIDER_RECEIPT_FIELDS | REGIONAL_RECEIPT_PINS | {"route_path"}
# SHA-256 of the AW tag prefix from the reviewed Ads action and WordPress destination.
ADS_TAG_ID_SHA256 = "32c30bc862be65cbbf29294cd1d6e86040c2dff70bfd4cff46eee8556f4ee6f7"
ENDPOINTS = {
    UAE: (CANONICAL_PAGE_ID, "/wp-json/bsre/v1/measurement/runtime"),
    INDIA: (INDIA_PAGE_ID, f"/wp-json/bsre/v1/offplan-country/{INDIA.strip('/')}/ad-runtime"),
}
REGIONAL_PROFILES = {
    PHONE_PROFILE: PHONE_RELEASE, WITHDRAWAL_PROFILE: WITHDRAWAL_REVIEW_RELEASE, JOINED_RETRY_PROFILE: JOINED_RETRY_RELEASE,
}
LEAD_ROUTE = re.compile(r"(?:/wp-json)?/bsre/v1/(?:offplan-country/[^/]+/)?lead/?")
COUNTRY_ENDPOINT = re.compile(r"(?:/wp-json)?/bsre/v1/offplan-country/([^/]+)/([^/]+)/?")
CANONICAL_RUNTIME = re.compile(r"(?:/wp-json)?/bsre/v1/measurement/runtime/?")
CONVERSION_PATH = re.compile(r"/pagead/(?:1p-conversion|conversion|viewthroughconversion)(?:/|$)")
CLICK_FIELDS = {"gclid", "gbraid", "wbraid", "dclid"}
PRIVATE_HEADERS = {"authorization", "cookie", "proxy-authorization", "set-cookie"}
REQUEST_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})")


def reviewed_route(review):
    require(isinstance(review, dict), "Expected one exact HAR review descriptor")
    regional = review.get("schema") == REGIONAL_SCHEMA
    fields = REGIONAL_REVIEW_FIELDS if regional else REVIEW_FIELDS
    require(exact_fields(review, fields) and review["schema"] in (SCHEMA, REGIONAL_SCHEMA)
            and review["scope"] in ("business", "fixture"), "Expected one exact HAR review descriptor")
    landing = review["landing_url"]
    page_id = review["page_id"]
    require(isinstance(landing, str) and type(page_id) is int and digest(review["configuration_sha256"]),
            "Expected the exact page and provider configuration pin")
    if regional:
        profile = review["profile"]
        release = REGIONAL_PROFILES.get(profile) if isinstance(profile, str) else None
        path = landing.removeprefix(SITE)
        require(release is not None and landing == SITE + path and regional_advertising_policy(path, release) is not None
                and digest(review["configuration_receipt_sha256"])
                and page_id > 0 and page_id not in PROTECTED_PAGE_IDS,
                "Expected a reviewed regional route, forward profile and provider receipt pin")
        runtime_path = f"/wp-json/bsre/v1/offplan-country/{path.strip('/')}/ad-runtime"
    else:
        routes = {SITE + path: value for path, value in ENDPOINTS.items()}
        require(landing in routes and page_id == routes[landing][0],
                "Expected a supported exact off-plan landing URL and page")
        _, runtime_path = routes[landing]
    require(isinstance(review["gtm_public_id"], str) and re.fullmatch(r"GTM-[A-Z0-9]+", review["gtm_public_id"])
            and isinstance(review["ads_tag_id"], str) and re.fullmatch(r"AW-[0-9]+", review["ads_tag_id"]),
            "Expected reviewed GTM and Ads tag identities")
    if regional or review["scope"] == "business":
        identity_scope = "regional" if regional else "business"
        require(review["gtm_public_id"] == GTM_PUBLIC_ID
                and sha256(review["ads_tag_id"].encode("ascii")).hexdigest() == ADS_TAG_ID_SHA256,
                f"Expected the exact {identity_scope} GTM and Ads tag identities")
    return runtime_path


def verify_regional_configuration(review, configuration, receipt, granted):
    path = urlsplit(review["landing_url"]).path
    release = REGIONAL_PROFILES[review["profile"]]
    policy = regional_advertising_policy(path, release)
    require(exact_fields(receipt, REGIONAL_RECEIPT_FIELDS) and receipt["route_path"] == path
            and receipt["configuration_sha256"] == review["configuration_sha256"]
            and all(digest(receipt[key]) for key in REGIONAL_RECEIPT_PINS)
            and receipt["status"] == "HOLD" and receipt["configuration_evidence_matched"] is True
            and receipt["reason"] == "Genuine paid receipt evidence is unavailable"
            and all(receipt[key] is False for key in ("paid_attribution_evidence_matched",
                    "provider_independently_checked", "launch_ready", "activation_authorized")),
            "Expected the reviewed regional provider configuration receipt")
    require(exact_fields(configuration, {"schema", "wordpress", "ads", "gtm"})
            and configuration["schema"] == CONFIG_SCHEMA, "Expected the pinned regional provider configuration")
    require(isinstance(configuration["ads"], dict) and configuration["ads"].get("destination_sha256") == DESTINATION_SHA256,
            "Regional provider configuration must bind the reviewed Ads destination")
    wordpress = configuration["wordpress"]
    _observation(
        wordpress, {"url", "page_id", "archive_sha256", "advertising_enabled", "country_notice_version"},
        "AUTHENTICATED_HOST_AND_WORDPRESS_READBACK", datetime.min.replace(tzinfo=timezone.utc), granted,
    )
    require(policy is not None and wordpress["url"] == review["landing_url"] and type(wordpress["page_id"]) is int
            and wordpress["page_id"] == review["page_id"] and wordpress["archive_sha256"] == release.forward_sha256
            and wordpress["advertising_enabled"] is True
            and wordpress["country_notice_version"] == policy[1],
            "Regional configuration differs from the reviewed page, archive or advertising policy")


def require_regional_route(raw_url, path, rest_paths, landing, landing_path, runtime_url):
    normalized = path.lower().rstrip("/") + "/"
    if normalized in LOCALES or normalized.startswith("/off-plan-dubai-"):
        require(raw_url == landing, "A regional capture must use only the exact reviewed off-plan landing")
    for rest_path in rest_paths:
        rest_path = rest_path.lower()
        require(not CANONICAL_RUNTIME.fullmatch(rest_path), "A regional capture includes another measurement route")
        country = COUNTRY_ENDPOINT.fullmatch(rest_path)
        if country:
            require(country[1] == landing_path.strip("/"), "A regional capture includes another country route")
            require(country[2] != "ad-runtime" or raw_url == runtime_url,
                    "Expected the exact regional Ads-only runtime request")


def network_response(entry, resource_type):
    request, response = entry["request"], entry["response"]
    transferred = response.get("_transferSize")
    require(request["method"] == "GET" and entry.get("_resourceType") == resource_type
            and type(response["status"]) is int and response["status"] == 200
            and type(transferred) is int and transferred > 0
            and not entry.get("_fromCache") and not response.get("_fetchedViaServiceWorker")
            and not response.get("_error") and response["redirectURL"] == "",
            "Expected a direct successful Chrome network response")
    return response


def policy_sha256(response):
    policies = [header["value"] for header in response["headers"]
                if header["name"].lower() == "content-security-policy"]
    require(len(policies) == 1 and isinstance(policies[0], str),
            "Expected the enforced measurement frame Content Security Policy")
    sandbox = [directive.split() for directive in policies[0].split(";")
               if directive.strip().lower().split(" ", 1)[0] == "sandbox"]
    require(sandbox == [["sandbox", "allow-scripts"]], "Expected the exact opaque frame sandbox policy")
    return sha256(policies[0].encode("utf-8")).hexdigest()


def require_sanitized(entry):
    for message in (entry["request"], entry["response"]):
        require(not message.get("cookies") and not any(
            header["name"].lower() in PRIVATE_HEADERS for header in message.get("headers", [])
        ), "The HAR contains private cookie or authorization fields")


def har_entries(har):
    log = har["log"]
    entries = log["entries"]
    require(log["version"] == "1.2" and log["creator"]["name"] == "WebInspector"
            and isinstance(entries, list) and 0 < len(entries) <= MAX_ENTRIES, "Expected a bounded Chrome DevTools HAR")
    return entries


def request_time(entry):
    started = entry["startedDateTime"]
    require(isinstance(started, str) and REQUEST_TIME.fullmatch(started), "Invalid Chrome request timestamp")
    return datetime.fromisoformat(started.replace("Z", "+00:00"))


def inspect(har, review, har_sha256, review_sha256, *, configuration=None, configuration_receipt=None):
    runtime_path = reviewed_route(review)
    granted, observed = (instant(review[key]) for key in ("grant_observed_at_utc", "observed_at_utc"))
    require(granted < observed, "The grant must precede the observation")
    regional = review["schema"] == REGIONAL_SCHEMA
    if regional:
        verify_regional_configuration(review, configuration, configuration_receipt, granted)
    else:
        require(configuration is None and configuration_receipt is None,
                "Regional provider documents require the regional review descriptor")
    matches = {label: [] for label in ("landing", "runtime", *ADS_SCRIPT_PATHS)}
    tag_paths = {path: key for key, path in ADS_SCRIPT_PATHS.items()}
    ids = {"gtm_bootstrap": review["gtm_public_id"], "ads_tag": review["ads_tag_id"]}
    site_host = urlsplit(SITE).hostname
    tag_host = urlsplit(ADS_SCRIPT_ORIGIN).hostname
    landing = review["landing_url"]
    landing_path = urlsplit(landing).path
    runtime_url = SITE + runtime_path + "?purpose=advertising&scope=off-plan"
    for entry in har_entries(har):
        require_sanitized(entry)
        raw_url = entry["request"]["url"]
        url = urlsplit(raw_url)
        path = unquote(url.path)
        if url.hostname == site_host:
            query = parse_qs(url.query, keep_blank_values=True)
            rest_paths = (path, *query.get("rest_route", []))
            if entry["request"]["method"] == "POST":
                require(not any(LEAD_ROUTE.fullmatch(value) for value in rest_paths),
                        "The capture includes a form submission route")
            if path == landing_path:
                require(not {key.lower() for key in query} & CLICK_FIELDS,
                        "A click identifier appears on the reviewed landing route")
            if regional:
                require_regional_route(raw_url, path, rest_paths, landing, landing_path, runtime_url)
        require(not CONVERSION_PATH.match(path), "The capture includes a known conversion request path")
        if raw_url == landing:
            matches["landing"].append(entry)
        elif url.hostname == site_host and path == runtime_path:
            require(raw_url == runtime_url,
                    "Expected the exact Ads-only runtime request without click identifiers")
            matches["runtime"].append(entry)
        elif url.hostname == tag_host and path in tag_paths:
            label = tag_paths[path]
            require(raw_url == ADS_SCRIPT_ORIGIN + path + "?id=" + ids[label],
                    "An observed Google script differs from the reviewed route or tag identity")
            matches[label].append(entry)

    require(all(len(found) == 1 for found in matches.values()), "Expected one document, runtime and each reviewed script")
    timestamps = {}
    responses = {}
    for label, (entry,) in matches.items():
        timestamps[label] = request_time(entry)
        responses[label] = network_response(entry, "script" if label in ADS_SCRIPT_PATHS else "document")
    require(timestamps["landing"] <= granted <= timestamps["runtime"] <= timestamps["gtm_bootstrap"]
            <= timestamps["ads_tag"] <= observed, "The requests do not match the reviewed grant window or order")
    return {
        "status": "ADS_HAR_NETWORK_FIELDS_EXTRACTED" if review["scope"] == "business" else "SYNTHETIC_FIXTURE_ONLY",
        "har_sha256": har_sha256, "review_sha256": review_sha256,
        "network_fields": {
            **{key: review[key] for key in ("landing_url", "page_id", "configuration_sha256", "observed_at_utc")},
            "runtime_csp_sha256": policy_sha256(responses["runtime"]),
            "scripts": {label: {"origin": ADS_SCRIPT_ORIGIN, "path": path, "http_status": 200,
                                "response_source": "NETWORK"} for label, path in ADS_SCRIPT_PATHS.items()},
        },
        "independent_browser_review_required": True,
        "conversion_absence_verified": False,
        "provider_health_verified": False,
        "launch_authorized": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("har", type=Path)
    parser.add_argument("har_sha256")
    parser.add_argument("review", type=Path)
    parser.add_argument("review_sha256")
    parser.add_argument("--provider-configuration", type=Path)
    parser.add_argument("--provider-configuration-receipt", type=Path)
    args = parser.parse_args()
    try:
        har = read_pinned(args.har, args.har_sha256, max_bytes=MAX_HAR_BYTES)
        review = read_pinned(args.review, args.review_sha256)
        regional = isinstance(review, dict) and review.get("schema") == REGIONAL_SCHEMA
        require(all((path is not None) == regional for path in
                    (args.provider_configuration, args.provider_configuration_receipt)),
                "The regional descriptor requires both pinned provider files")
        configuration = receipt = None
        if regional:
            configuration = read_pinned(args.provider_configuration, review["configuration_sha256"])
            receipt = read_pinned(args.provider_configuration_receipt, review["configuration_receipt_sha256"])
        result = inspect(har, review, args.har_sha256, args.review_sha256,
                         configuration=configuration, configuration_receipt=receipt)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        parser.exit(1, "HAR evidence held. Check the pinned inputs, capture scope and Chrome network observations privately.\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
