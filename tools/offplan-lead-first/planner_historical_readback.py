"""Reconcile a saved Google Ads v26 historical-metrics response with one prepared locale."""

from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata

from check_ads_settings_readback import pinned_capture, require


ACCOUNT = "573-038-4686"
ENDPOINT = "https://googleads.googleapis.com/v26/customers/5730384686:generateKeywordHistoricalMetrics"
OPERATION = "KeywordPlanIdeaService.GenerateKeywordHistoricalMetrics"
PLAN_SCHEMA = "bsre.private.offplan-missing-historical-requests.v1"
CANDIDATE_PLAN_SCHEMA = "bsre.private.offplan-purchase-variant-historical-requests.v1"
CANDIDATE_SCOPE = "PURCHASE_VARIANT_RESEARCH"
CANDIDATE_LOCALES = frozenset({"en-AE", "en-DE", "en-FR", "en-IN"})
CANDIDATE_ROLES = frozenset({"purchase_candidate", "informational_candidate", "reviewed_anchor"})
CAPTURE_SCHEMA = "bsre.private.offplan-historical-metrics-capture.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_V26_HISTORICAL_METRICS"
MAX_CAPTURE_BYTES = 2 * 1024 * 1024
LOCALES = {
    "en-AE": ("United Arab Emirates", 2784, 1000),
    "de-DE": ("Germany", 2276, 1001),
    "en-DE": ("Germany", 2276, 1000),
    "en-FR": ("France", 2250, 1000),
    "fr-FR": ("France", 2250, 1002),
    "en-IN": ("India", 2356, 1000),
    "hi-IN": ("India", 2356, 1023),
    "en-TW": ("Taiwan", 2158, 1000),
    "zh-Hant-TW": ("Taiwan", 2158, 1018),
}
SPECIAL_SCOPES = {"en-AE": "EXISTING_SAVED_UAE", "hi-IN": "HINDI_RESEARCH_ONLY"}
MONTHS = (
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER",
    "NOVEMBER", "DECEMBER",
)
MONTH_KEYS = [(2025, month) for month in MONTHS[10:]] + [(2026, month) for month in MONTHS[:10]]
OPTIONS = {
    "includeAverageCpc": False,
    "yearMonthRange": {"start": {"year": "2025", "month": "NOVEMBER"},
                       "end": {"year": "2026", "month": "OCTOBER"}},
}
METRIC_FIELDS = {
    "avgMonthlySearches", "competition", "competitionIndex", "monthlySearchVolumes",
    "lowTopOfPageBidMicros", "highTopOfPageBidMicros", "averageCpcMicros",
}
STATES = ("RETURNED_DIRECT", "RETURNED_IN_VARIANT_GROUP", "OMITTED_BY_PROVIDER")


def fields(value, required, optional, label):
    require(isinstance(value, dict) and required <= value.keys() <= required | optional, f"Invalid {label} fields")


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def json_value(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def literal(value):
    require(isinstance(value, str) and 0 < len(value) <= 512, "Invalid keyword text")
    require(not any(unicodedata.category(char) in {"Cc", "Cs"} for char in value), "Invalid keyword text")
    normalized = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    require(bool(normalized), "Empty keyword text")
    return normalized


def validate_plan_identity(plan, schema):
    require((plan["schema"], plan["account_id"], plan["operation"], plan["execution"])
            == (schema, ACCOUNT, OPERATION, "PREPARED_ONLY"), "Unexpected prepared plan identity")
    for field in ("provider_calls", "keyword_admissions", "ads_uploads"):
        require(type(plan[field]) is int and plan[field] == 0, "Expected an unused read-only request plan")
    references = plan["reference_sha256"]
    require(isinstance(references, dict) and references and all(digest(value) for value in references.values()),
            "Missing prepared-plan reference pins")


def validate_plan(plan):
    fields(plan, {"schema", "account_id", "operation", "execution", "reference_sha256", "unobserved_placements",
                  "requests", "provider_calls", "keyword_admissions", "ads_uploads"}, set(), "prepared plan")
    validate_plan_identity(plan, PLAN_SCHEMA)
    requests = plan["requests"]
    require(isinstance(requests, dict) and requests and requests.keys() <= LOCALES.keys(), "Unknown prepared locale")
    count = sum(validate_request(locale, request) for locale, request in requests.items())
    require(type(plan["unobserved_placements"]) is int and plan["unobserved_placements"] == count,
            "Prepared placement total mismatch")


def historical_request_body(locale, seeds):
    _, geo, language = LOCALES[locale]
    return {"geoTargetConstants": [f"geoTargetConstants/{geo}"], "language": f"languageConstants/{language}",
            "includeAdultKeywords": False, "keywordPlanNetwork": "GOOGLE_SEARCH",
            "historicalMetricsOptions": deepcopy(OPTIONS), "keywords": list(seeds)}


def validate_candidate_plan(plan):
    fields(plan, {"schema", "account_id", "operation", "execution", "reference_sha256", "candidate_terms",
                  "requests", "provider_calls", "keyword_admissions", "ads_uploads"}, set(), "prepared candidate plan")
    validate_plan_identity(plan, CANDIDATE_PLAN_SCHEMA)
    total = plan["candidate_terms"]
    require(type(total) is int and 0 < total < 10000, "Invalid candidate term count")
    requests = plan["requests"]
    require(isinstance(requests, dict) and requests.keys() == CANDIDATE_LOCALES, "Unexpected candidate locales")
    shared = None
    for locale, request in requests.items():
        fields(request, {"scope", "country_or_region", "body", "terms"}, set(), "prepared candidate request")
        require(request["country_or_region"] == LOCALES[locale][0] and request["scope"] == CANDIDATE_SCOPE,
                "Prepared candidate request scope mismatch")
        terms = request["terms"]
        require(isinstance(terms, list) and total < len(terms) <= 10000, "Expected candidates and reviewed anchors")
        texts, candidates = [], {}
        for row in terms:
            fields(row, {"seed", "role"}, set(), "candidate term")
            seed, role = row["seed"], row["role"]
            normalized = literal(seed)
            require(isinstance(role, str) and role in CANDIDATE_ROLES, "Invalid candidate term role")
            if role != "reviewed_anchor":
                candidates[normalized] = (seed, role)
            texts.append(seed)
        require(len(set(map(literal, texts))) == len(texts) and len(candidates) == total,
                "Candidate or anchor roster has a duplicate or inconsistent count")
        require(shared is None or shared == candidates, "Candidate literals or roles differ across markets")
        shared = candidates
        require(json_value(request["body"]) == json_value(historical_request_body(locale, texts)),
                "Prepared candidate request targeting or keywords differ")


def validate_request(locale, request):
    fields(request, {"scope", "country_or_region", "body", "placements"}, set(), "prepared locale")
    country, geo, language = LOCALES[locale]
    require(request["country_or_region"] == country
            and request["scope"] == SPECIAL_SCOPES.get(locale, "HELD_FIRST_RELEASE_RESEARCH"),
            "Prepared locale scope mismatch")
    body = request["body"]
    fields(body, {"geoTargetConstants", "language", "includeAdultKeywords", "keywordPlanNetwork",
                  "historicalMetricsOptions", "keywords"}, set(), "request body")
    require(body["geoTargetConstants"] == [f"geoTargetConstants/{geo}"]
            and body["language"] == f"languageConstants/{language}"
            and body["includeAdultKeywords"] is False and body["keywordPlanNetwork"] == "GOOGLE_SEARCH"
            and json_value(body["historicalMetricsOptions"]) == json_value(OPTIONS), "Prepared request targeting mismatch")
    seeds, rows = body["keywords"], request["placements"]
    require(isinstance(seeds, list) and 0 < len(seeds) <= 10000 and isinstance(rows, list) and len(rows) == len(seeds),
            "Prepared keyword and placement counts differ")
    require(len({literal(seed) for seed in seeds}) == len(seeds), "Duplicate prepared keyword")
    lines = set()
    for seed, row in zip(seeds, rows):
        fields(row, {"seed", "source_lines"}, set(), "placement")
        locators = row["source_lines"]
        require(row["seed"] == seed and isinstance(locators, list) and len(locators) == 2
                and all(valid_placement_source(locale, value) for value in locators), "Invalid prepared keyword placement")
        for line in locators:
            require(line not in lines, "Duplicate prepared source line")
            lines.add(line)
    return len(lines)


def valid_placement_source(locale, value):
    if locale == "en-AE":
        return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) is not None
    return type(value) is int and value > 0


def unsigned_int64(value, label):
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,18})", value):
        value = int(value)
    require(type(value) is int and 0 <= value < 2**63, f"Invalid {label}")
    return value


def monthly_volumes(rows):
    require(isinstance(rows, list) and len(rows) <= len(MONTH_KEYS), "Invalid monthlySearchVolumes")
    volumes = {}
    for row in rows:
        fields(row, {"year", "month"}, {"monthlySearches"}, "monthly volume")
        month = (unsigned_int64(row["year"], "year"), row["month"])
        require(month in MONTH_KEYS and month not in volumes, "Duplicate or out-of-window month")
        volumes[month] = unsigned_int64(row.get("monthlySearches"), "monthlySearches")
    return [{"year": year, "month": month, "monthly_searches": volumes[(year, month)]}
            for year, month in MONTH_KEYS if (year, month) in volumes]


def metrics_readback(value):
    value = {} if value is None else value
    fields(value, set(), METRIC_FIELDS, "keywordMetrics")
    require(value.get("averageCpcMicros") is None, "Request disabled average CPC")
    competition = value.get("competition")
    require(competition in (None, "UNSPECIFIED", "UNKNOWN", "LOW", "MEDIUM", "HIGH"), "Invalid competition level")
    index = unsigned_int64(value.get("competitionIndex"), "competitionIndex")
    low_bid = unsigned_int64(value.get("lowTopOfPageBidMicros"), "lowTopOfPageBidMicros")
    high_bid = unsigned_int64(value.get("highTopOfPageBidMicros"), "highTopOfPageBidMicros")
    require(index is None or index <= 100, "Competition index exceeds 100")
    require(low_bid is None or high_bid is None or low_bid <= high_bid, "Top of page bid range is reversed")
    return {
        "avg_monthly_searches": unsigned_int64(value.get("avgMonthlySearches"), "avgMonthlySearches"),
        "competition": competition,
        "competition_index": index,
        "low_top_of_page_bid_micros": low_bid,
        "high_top_of_page_bid_micros": high_bid,
        "monthly_search_volumes": monthly_volumes(value.get("monthlySearchVolumes", [])),
    }


def reconcile_response(response, placements):
    fields(response, set(), {"results", "aggregateMetricResults"}, "REST response")
    require(response.get("aggregateMetricResults") in (None, {}), "Request did not ask for aggregate metrics")
    seeds = {literal(row["seed"]) for row in placements}
    results = response.get("results", [])
    require(isinstance(results, list) and len(results) <= len(seeds), "Invalid historical result list")
    groups, requested_groups, provider_literals = [], {}, set()
    for group_id, row in enumerate(results, start=1):
        fields(row, {"text"}, {"closeVariants", "keywordMetrics"}, "result")
        variants = row.get("closeVariants", [])
        require(isinstance(variants, list), "Invalid closeVariants list")
        canonical = literal(row["text"])
        members = {canonical, *(literal(variant) for variant in variants)}
        matched = seeds & members
        require(bool(matched), "Historical result has no literal requested keyword")
        require(not (members & provider_literals), "Provider keyword belongs to multiple historical results")
        provider_literals.update(members)
        for seed in matched:
            requested_groups[seed] = (group_id, "RETURNED_IN_VARIANT_GROUP" if variants else "RETURNED_DIRECT")
        groups.append({"group_id": group_id, "text": row["text"], "close_variants": variants,
                       "metrics": metrics_readback(row.get("keywordMetrics"))})
    requested = []
    for row in placements:
        group_id, state = requested_groups.get(literal(row["seed"]), (None, "OMITTED_BY_PROVIDER"))
        requested.append({**row, "state": state, "group_id": group_id})
    return groups, requested


def verify_readback(plan, plan_sha256, capture):
    """Validate a supplied capture, without authenticating its provenance or calling the provider."""
    require(digest(plan_sha256), "Invalid prepared plan SHA-256")
    is_candidate = isinstance(plan, dict) and plan.get("schema") == CANDIDATE_PLAN_SCHEMA
    (validate_candidate_plan if is_candidate else validate_plan)(plan)
    fields(capture, {"schema", "source", "plan_sha256", "locale", "observed_at_utc", "request", "http_status",
                     "response", "changes_made"}, set(), "capture")
    require((capture["schema"], capture["source"], capture["plan_sha256"]) == (CAPTURE_SCHEMA, SOURCE, plan_sha256)
            and capture["changes_made"] is False, "Capture source or plan pin mismatch")
    require(type(capture["http_status"]) is int and capture["http_status"] == 200, "Historical request did not succeed")
    observed = capture["observed_at_utc"]
    require(isinstance(observed, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", observed),
            "Expected capture time in UTC")
    require(datetime.strptime(observed, "%Y-%m-%dT%H:%M:%SZ") >= datetime(2026, 11, 1),
            "Capture predates the full requested window")
    locale = capture["locale"]
    require(isinstance(locale, str) and locale in plan["requests"], "Capture locale is not in the plan")
    planned = plan["requests"][locale]
    request = capture["request"]
    fields(request, {"method", "url", "body"}, set(), "captured request")
    require(request["method"] == "POST" and request["url"] == ENDPOINT
            and json_value(request["body"]) == json_value(planned["body"]), "Captured request differs from prepared request")
    groups, requested = reconcile_response(capture["response"], planned["terms" if is_candidate else "placements"])
    counts = Counter(row["state"] for row in requested)
    settings = {key: value for key, value in planned["body"].items() if key != "keywords"}
    report = {
        "status": "OFFLINE_HISTORICAL_METRIC_CAPTURE_REPLAYED",
        "account_id": ACCOUNT,
        "locale": locale,
        "scope": planned["scope"],
        "observed_at_utc": observed,
        "plan_sha256": plan_sha256,
        "settings": settings,
        "historical_groups": groups,
        "requested": requested,
        "requested_counts": {state: counts[state] for state in STATES},
        "provider_verified_here": False,
        "provider_calls": 0,
        "keyword_admissions": 0,
        "ads_uploads": 0,
        "launch_authorized": False,
    }
    if is_candidate:
        anchors = {row["group_id"] for row in requested if row["role"] == "reviewed_anchor" and row["group_id"] is not None}
        memberships = dict.fromkeys(("joined_to_reviewed_anchor", "without_reviewed_anchor", "omitted_by_provider"), 0)
        for row in requested:
            if row["role"] == "reviewed_anchor":
                continue
            if row["group_id"] is None:
                bucket = "omitted_by_provider"
            elif row["group_id"] in anchors:
                bucket = "joined_to_reviewed_anchor"
            else:
                bucket = "without_reviewed_anchor"
            memberships[bucket] += 1
        report.update(candidate_membership_counts=memberships, volume_aggregation_authorized=False)
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("plan_sha256")
    parser.add_argument("capture", type=Path)
    parser.add_argument("capture_sha256")
    arguments = parser.parse_args()
    try:
        plan = pinned_capture(arguments.plan, arguments.plan_sha256, max_bytes=MAX_CAPTURE_BYTES)
        capture = pinned_capture(arguments.capture, arguments.capture_sha256, max_bytes=MAX_CAPTURE_BYTES)
        report = verify_readback(plan, arguments.plan_sha256.lower(), capture)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    report["capture_sha256"] = arguments.capture_sha256.lower()
    print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
