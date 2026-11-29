"""Extract the network fields for one reviewed Ads grant from a private Chrome HAR."""

from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from check_ads_settings_readback import require
from check_current_offplan_release import digest, instant, read_pinned
from release_review_hosted import ADS_SCRIPT_ORIGIN, ADS_SCRIPT_PATHS, CANONICAL_PAGE_ID, INDIA, INDIA_PAGE_ID, SITE, UAE


SCHEMA = "bsre.offplan.granted-ads-har-review.v1"
MAX_HAR_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 2_000
REVIEW_FIELDS = {
    "schema", "scope", "landing_url", "page_id", "configuration_sha256",
    "gtm_public_id", "ads_tag_id", "grant_observed_at_utc", "observed_at_utc",
}
ENDPOINTS = {
    UAE: (CANONICAL_PAGE_ID, "/wp-json/bsre/v1/measurement/runtime"),
    INDIA: (INDIA_PAGE_ID, f"/wp-json/bsre/v1/offplan-country/{INDIA.strip('/')}/ad-runtime"),
}
LEAD_ROUTE = re.compile(r"(?:/wp-json)?/bsre/v1/(?:offplan-country/[^/]+/)?lead/?")
CONVERSION_PATH = re.compile(r"/pagead/(?:1p-conversion|conversion|viewthroughconversion)(?:/|$)")
CLICK_FIELDS = {"gclid", "gbraid", "wbraid", "dclid"}
PRIVATE_HEADERS = {"authorization", "cookie", "proxy-authorization", "set-cookie"}
REQUEST_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})")


def reviewed_route(review):
    require(isinstance(review, dict) and review.keys() == REVIEW_FIELDS
            and review["schema"] == SCHEMA and review["scope"] in ("business", "fixture"),
            "Expected one exact HAR review descriptor")
    landing = review["landing_url"]
    routes = {SITE + path: value for path, value in ENDPOINTS.items()}
    require(isinstance(landing, str) and landing in routes, "Expected a supported exact off-plan landing URL")
    page_id, runtime_path = routes[landing]
    require(type(review["page_id"]) is int and review["page_id"] == page_id
            and digest(review["configuration_sha256"]), "Expected the exact page and provider configuration pin")
    require(isinstance(review["gtm_public_id"], str) and re.fullmatch(r"GTM-[A-Z0-9]+", review["gtm_public_id"])
            and isinstance(review["ads_tag_id"], str) and re.fullmatch(r"AW-[0-9]+", review["ads_tag_id"]),
            "Expected reviewed GTM and Ads tag identities")
    return runtime_path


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


def inspect(har, review, har_sha256, review_sha256):
    runtime_path = reviewed_route(review)
    granted, observed = (instant(review[key]) for key in ("grant_observed_at_utc", "observed_at_utc"))
    require(granted < observed, "The grant must precede the observation")
    log = har["log"]
    entries = log["entries"]
    require(log["version"] == "1.2" and log["creator"]["name"] == "WebInspector"
            and isinstance(entries, list) and 0 < len(entries) <= MAX_ENTRIES, "Expected a bounded Chrome DevTools HAR")
    matches = {label: [] for label in ("landing", "runtime", *ADS_SCRIPT_PATHS)}
    tag_paths = {path: key for key, path in ADS_SCRIPT_PATHS.items()}
    ids = {"gtm_bootstrap": review["gtm_public_id"], "ads_tag": review["ads_tag_id"]}
    site_host = urlsplit(SITE).hostname
    tag_host = urlsplit(ADS_SCRIPT_ORIGIN).hostname
    landing = review["landing_url"]
    landing_path = urlsplit(landing).path
    for entry in entries:
        require_sanitized(entry)
        raw_url = entry["request"]["url"]
        url = urlsplit(raw_url)
        path = unquote(url.path)
        if url.hostname == site_host and entry["request"]["method"] == "POST":
            route = parse_qs(url.query).get("rest_route", [])
            require(not any(LEAD_ROUTE.fullmatch(value) for value in (path, *route)),
                    "The capture includes a form submission route")
        if url.hostname == site_host and path == landing_path:
            keys = {key.lower() for key in parse_qs(url.query)}
            require(not keys & CLICK_FIELDS, "A click identifier appears on the reviewed landing route")
        require(not CONVERSION_PATH.match(path), "The capture includes a known conversion request path")
        if raw_url == landing:
            matches["landing"].append(entry)
        elif url.hostname == site_host and path == runtime_path:
            require(raw_url == SITE + runtime_path + "?purpose=advertising&scope=off-plan",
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
        started = entry["startedDateTime"]
        require(isinstance(started, str) and REQUEST_TIME.fullmatch(started), "Invalid Chrome request timestamp")
        timestamps[label] = datetime.fromisoformat(started.replace("Z", "+00:00"))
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
    args = parser.parse_args()
    try:
        har = read_pinned(args.har, args.har_sha256, max_bytes=MAX_HAR_BYTES)
        review = read_pinned(args.review, args.review_sha256)
        result = inspect(har, review, args.har_sha256, args.review_sha256)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        parser.exit(1, "HAR evidence held. Check the pinned inputs, capture scope and Chrome network observations privately.\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
