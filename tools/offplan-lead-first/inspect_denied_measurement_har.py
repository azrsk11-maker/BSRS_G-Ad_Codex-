"""Screen a private whole-tab denied-consent HAR without contacting the site."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from check_ads_settings_readback import require
from check_current_offplan_release import exact_fields, instant, read_pinned
from check_hosted_native_routes import LOCALES, SITE
from inspect_granted_ads_har import (
    CANONICAL_RUNTIME, CONVERSION_PATH, COUNTRY_ENDPOINT, MAX_HAR_BYTES, har_entries,
    network_response, request_time, require_sanitized,
)


SCHEMA = "bsre.offplan.denied-measurement-har-review.v1"
PHASES = {"default", "after_refusal_reload", "after_withdrawal_reload"}
FIELDS = {"schema", "scope", "landing_url", "phase", "capture_started_at_utc",
          "observed_at_utc", "whole_tab_unfiltered"}
PROVIDER_HOST = re.compile(
    r"(?:^|\.)(?:googletagmanager\.com|google-analytics\.com|googleadservices\.com|"
    r"doubleclick\.net|googlesyndication\.com|facebook\.net|clarity\.ms|hotjar\.com)$"
)
SITE_HOST = urlsplit(SITE).hostname


def inspect(har, review, har_sha256, review_sha256):
    require(exact_fields(review, FIELDS) and review["schema"] == SCHEMA
            and review["scope"] in ("business", "fixture") and review["phase"] in PHASES
            and review["whole_tab_unfiltered"] is True, "Expected a reviewed unfiltered denial capture")
    landing = review["landing_url"]
    require(landing in {SITE + path for path in LOCALES}, "Expected the exact owned landing URL")
    started = instant(review["capture_started_at_utc"])
    observed = instant(review["observed_at_utc"])
    require(started < observed, "Expected a positive observation window")

    documents = []
    signals = dict.fromkeys(("own_optional_runtime", "known_provider", "conversion_path",
                            "unclassified_cross_origin", "outside_get_head"), 0)
    entries = har_entries(har)
    for entry in entries:
        require_sanitized(entry)
        require(started <= request_time(entry) <= observed, "A request is outside the reviewed window")
        request = entry["request"]
        url = urlsplit(request["url"])
        require(url.scheme in ("http", "https") and url.hostname is not None
                and url.username is None and url.password is None, "Expected an absolute network URL")
        path = unquote(url.path).lower()
        if request["url"] == landing and entry.get("_resourceType") == "document":
            documents.append(entry)
        if request["method"] not in ("GET", "HEAD") or request.get("postData"):
            signals["outside_get_head"] += 1
        if CONVERSION_PATH.search(path):
            signals["conversion_path"] += 1
        if url.hostname != SITE_HOST or url.scheme != "https" or url.port not in (None, 443):
            kind = "known_provider" if PROVIDER_HOST.search(url.hostname.rstrip(".")) else "unclassified_cross_origin"
            signals[kind] += 1
            continue
        routes = [path, *parse_qs(url.query, max_num_fields=128).get("rest_route", ())]
        for route in routes:
            route = route.lower()
            country = COUNTRY_ENDPOINT.fullmatch(route)
            if CANONICAL_RUNTIME.fullmatch(route) or (country and country[2] == "ad-runtime"):
                signals["own_optional_runtime"] += 1
                break

    require(len(documents) == 1, "Expected one exact landing page document for this capture")
    network_response(documents[0], "document")
    if any(signals.values()):
        status = "NETWORK_REVIEW_REQUIRED"
    elif review["scope"] == "fixture":
        status = "SYNTHETIC_FIXTURE_ONLY"
    else:
        status = "NO_KNOWN_OPTIONAL_REQUESTS_FOUND"
    return {
        "status": status,
        "har_sha256": har_sha256,
        "review_sha256": review_sha256,
        "landing_url": landing, "phase": review["phase"],
        "observed_at_utc": review["observed_at_utc"], "request_count": len(entries), "signals": signals,
        "independent_browser_review_required": True,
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
        parser.exit(1, "HAR evidence held. Check the exact window, landing identity and sanitized inputs privately.\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 3 if result["status"] == "NETWORK_REVIEW_REQUIRED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
