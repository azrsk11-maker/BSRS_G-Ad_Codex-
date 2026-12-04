"""Validate a pinned private projection of the off-plan authority evidence."""

from datetime import datetime, timedelta, timezone
import re

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_staffed_schedules import DAYS, SHIFT, ZONE
from release_review_ads import read_time as read_ads_time
from release_review_common import R7_RELEASE
from release_review_keyword_state import observation_time


AUTHORITY_DOCUMENTS = ("authority", "staffing_capacity")
AUTHORITY_SCHEMA = "bsre.offplan.current-release-authority.v4"
CAPACITY_SCHEMA = "bsre.offplan.staffing-capacity-evidence.v1"
DAILY_ENQUIRY_TARGET = 345
FIRST_CONTACT_MINUTES = 30
MATCHED = "MATCHED_CURRENT_OFFPLAN_AUTHORITY_EVIDENCE"
TIMESTAMP_FORMATS = (CAPTURE_TIME_FORMAT, "%Y-%m-%dT%H:%M:%SZ")
HASH = re.compile(r"[0-9a-f]{64}")
REFERENCE = re.compile(r"[!-~]{1,300}")
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00")

AUTHORITY_HOLD = "Trusted current off-plan authority evidence is incomplete"
SCOPE_HOLD = "Authority evidence does not match the reviewed off-plan scope"
TIME_HOLD = "Authority evidence is outside the action-time review window"
OWNER_HOLD = "Exact conditional owner launch decision is unverified"
INDEPENDENT_HOLD = "Independent release approval is unverified"
STAFFING_HOLD = "Named coverage, rehearsal or workload evidence is unverified"
CAPACITY_HOLD = "Current staff and receiver capacity evidence is unverified"
MARKET_HOLD = "Market factual, regulatory or disclosure approval is unverified"
ISSUER_HOLD = "UAE issuer permit applicability or required format is unverified"
ADS_HOLD = "Effective inherited assets, negatives or URL review is unverified"


def fields(document, required, hold):
    require(isinstance(document, dict) and document.keys() == required, hold)
    return document


def reference(value):
    return isinstance(value, str) and REFERENCE.fullmatch(value) is not None


def digest(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def utc_instant(value):
    require(isinstance(value, str), TIME_HOLD)
    for form in TIMESTAMP_FORMATS:
        try:
            parsed = datetime.strptime(value, form)
        except ValueError:
            continue
        if parsed.strftime(form) == value:
            return parsed.replace(tzinfo=timezone.utc)
    raise ValueError(TIME_HOLD)


def check_time(authority, not_before, now):
    require(all(isinstance(value, datetime) and value.utcoffset() == timedelta(0)
                for value in (not_before, now)), TIME_HOLD)
    observed = utc_instant(authority["observed_at_utc"])
    expiry = utc_instant(authority["valid_until_utc"])
    require(not_before <= observed <= now < expiry, TIME_HOLD)
    return observed


def check_scope(authority, ads, release):
    for key in ("account_id", "scope_sha256", "selected_markets", "routes",
                "selected_average_daily_budget_aed"):
        require(key in ads and authority[key] == ads[key], SCOPE_HOLD)
    require(digest(authority["scope_sha256"])
            and type(authority["selected_average_daily_budget_aed"]) is int
            and authority["selected_average_daily_budget_aed"] > 0
            and authority["forward_sha256"] == release.forward_sha256
            and authority["recovery_sha256"] == release.recovery_sha256, SCOPE_HOLD)
    markets, routes = authority["selected_markets"], authority["routes"]
    require(isinstance(markets, list) and markets
            and all(isinstance(market, str) for market in markets)
            and len(markets) == len(set(markets))
            and isinstance(routes, dict) and routes, SCOPE_HOLD)
    covered = set()
    for path, route in routes.items():
        fields(route, {"country", "locale"}, SCOPE_HOLD)
        require(isinstance(path, str) and path.startswith("/") and path.endswith("/")
                and route["country"] in markets and reference(route["locale"]), SCOPE_HOLD)
        covered.add(route["country"])
    require(covered == set(markets), SCOPE_HOLD)
    return markets, routes


def check_decisions(owner, independent):
    fields(owner, {"decision_ref", "identity_ref", "decision"}, OWNER_HOLD)
    require(owner["decision"] == "CONDITIONAL_OFFPLAN_LAUNCH"
            and all(reference(owner[key]) for key in ("decision_ref", "identity_ref")), OWNER_HOLD)
    fields(independent, {"review_ref", "reviewer_ref", "decision", "independence_verified"}, INDEPENDENT_HOLD)
    require(independent["decision"] == "APPROVED" and independent["independence_verified"] is True
            and all(reference(independent[key]) for key in ("review_ref", "reviewer_ref"))
            and independent["reviewer_ref"] != owner["identity_ref"]
            and independent["review_ref"] != owner["decision_ref"], INDEPENDENT_HOLD)


def covers_shift(shifts):
    require(isinstance(shifts, list) and shifts, STAFFING_HOLD)
    intervals = []
    for shift in shifts:
        fields(shift, {"start", "end", "responder_ref", "coverage_ref"}, STAFFING_HOLD)
        start, end = shift["start"], shift["end"]
        require(all(isinstance(value, str) and CLOCK.fullmatch(value) for value in (start, end))
                and start < end
                and all(reference(shift[key]) for key in ("responder_ref", "coverage_ref")),
                STAFFING_HOLD)
        intervals.append((start, end))

    covered_until = SHIFT[0]
    for start, end in sorted(intervals):
        if start > covered_until:
            break
        covered_until = max(covered_until, end)
    return covered_until >= SHIFT[1]


def check_staffing(staffing, routes, schedule_sha256):
    fields(staffing, {"coverage_by_route", "rehearsal_ref", "rehearsal_passed",
                      "capacity_review_ref", "launch_coverage_verified",
                      "time_zone", "schedule_receipt_sha256"}, STAFFING_HOLD)
    require(digest(schedule_sha256) and staffing["schedule_receipt_sha256"] == schedule_sha256
            and staffing["time_zone"] == ZONE
            and staffing["rehearsal_passed"] is True and staffing["launch_coverage_verified"] is True
            and all(reference(staffing[key]) for key in ("rehearsal_ref", "capacity_review_ref")), STAFFING_HOLD)
    assignments = fields(staffing["coverage_by_route"], routes.keys(), STAFFING_HOLD)
    for path, assignment in assignments.items():
        fields(assignment, {"locale", "weekly_coverage"}, STAFFING_HOLD)
        require(assignment["locale"] == routes[path]["locale"], STAFFING_HOLD)
        week = fields(assignment["weekly_coverage"], set(DAYS), STAFFING_HOLD)
        require(all(covers_shift(week[day]) for day in DAYS), STAFFING_HOLD)


def check_capacity(capacity, authority, pins, *, not_before, now):
    """Check the trusted reviewer's separate projection for staff and receiver capacity."""
    staffing = authority["staffing"]
    bindings = {
        "authority_sha256": pins["authority"],
        "account_id": authority["account_id"],
        "scope_sha256": authority["scope_sha256"],
        "schedule_receipt_sha256": staffing["schedule_receipt_sha256"],
        "selected_average_daily_budget_aed": authority["selected_average_daily_budget_aed"],
        "review_ref": staffing["capacity_review_ref"],
    }
    fields(capacity, bindings.keys() | {
        "schema", "daily_enquiry_target", "first_contact_target_minutes",
        "observed_at_utc", "valid_until_utc", "staff", "receiver",
    }, CAPACITY_HOLD)
    require(digest(pins.get("staffing_capacity"))
            and capacity["schema"] == CAPACITY_SCHEMA
            and all(capacity[key] == value for key, value in bindings.items())
            and type(capacity["selected_average_daily_budget_aed"]) is int
            and type(capacity["daily_enquiry_target"]) is int
            and capacity["daily_enquiry_target"] == DAILY_ENQUIRY_TARGET
            and type(capacity["first_contact_target_minutes"]) is int
            and capacity["first_contact_target_minutes"] == FIRST_CONTACT_MINUTES, CAPACITY_HOLD)
    check_time(capacity, not_before, now)

    sources = {
        "staff": ("OBSERVED_REAL_STAFF_WORKLOAD", "OBSERVED_STAFF_REHEARSAL"),
        "receiver": ("AUTHENTICATED_MARKETING_RECEIVER",),
    }
    supported = []
    for area, allowed in sources.items():
        evidence = fields(capacity[area], {"source", "evidence_ref", "supported_daily_enquiries"}, CAPACITY_HOLD)
        daily = evidence["supported_daily_enquiries"]
        require(evidence["source"] in allowed and reference(evidence["evidence_ref"])
                and type(daily) is int and daily >= DAILY_ENQUIRY_TARGET, CAPACITY_HOLD)
        supported.append(daily)
    require(capacity["staff"]["evidence_ref"] != capacity["receiver"]["evidence_ref"], CAPACITY_HOLD)
    return min(supported)


def check_market_reviews(reviews, markets):
    fields(reviews, set(markets), MARKET_HOLD)
    references = {"factual_review_ref", "regulatory_review_ref", "disclosure_review_ref"}
    for market, review in reviews.items():
        market_fields = references | {"approved"}
        if market == "AE":
            market_fields |= {"issuer"}
        fields(review, market_fields, MARKET_HOLD)
        require(review["approved"] is True and all(reference(review[key]) for key in references), MARKET_HOLD)
        if market == "AE":
            issuer = fields(review["issuer"], {"basis", "evidence_ref", "rsa_and_destination_format_verified"},
                            ISSUER_HOLD)
            require(issuer["basis"] in ("ISSUED_PERMIT", "WRITTEN_APPLICABILITY")
                    and reference(issuer["evidence_ref"])
                    and issuer["rsa_and_destination_format_verified"] is True, ISSUER_HOLD)


def check_ads_review(review, documents, pins, *, asset_evidence=None):
    evidence_refs = {"inherited_assets_review_ref", "negative_scope_review_ref", "url_override_review_ref"}
    staged = documents.get("ads_staged")
    require(isinstance(staged, dict), ADS_HOLD)
    bound_pins = {
        "staged_receipt_sha256": pins.get("ads_staged"),
        "settings_capture_sha256": staged.get("settings_capture_sha256"),
        "destination_receipt_sha256": pins.get("ads_destinations"),
        "campaign_details_sha256": pins.get("ads_campaign_details"),
        "keyword_enablement_sha256": pins.get("ads_keyword_enablement"),
        "keyword_review_sha256": pins.get("ads_keyword_review"),
        "staged_keyword_state_sha256": pins.get("ads_staged_keywords"),
    }
    if asset_evidence is not None:
        bound_pins["inherited_assets_sha256"] = asset_evidence["inherited_assets_sha256"]
    fields(review, bound_pins.keys() | evidence_refs | {"effective_scope_verified"}, ADS_HOLD)
    require(all(digest(pin) and review[key] == pin for key, pin in bound_pins.items())
            and review["effective_scope_verified"] is True
            and all(reference(review[key]) for key in evidence_refs), ADS_HOLD)


def verify_authority_evidence(documents, pins, ads, *, not_before, now, release=R7_RELEASE, asset_evidence=None):
    """Check the trusted review projections against the already verified Ads receipts."""
    require(isinstance(documents, dict) and isinstance(pins, dict) and isinstance(ads, dict)
            and digest(pins.get("authority")), AUTHORITY_HOLD)
    authority = fields(documents.get("authority"), {
        "schema", "account_id", "scope_sha256", "selected_markets", "routes",
        "selected_average_daily_budget_aed", "forward_sha256", "recovery_sha256",
        "observed_at_utc", "valid_until_utc", "owner", "independent_review",
        "staffing", "market_reviews", "ads_review",
    }, AUTHORITY_HOLD)
    require(authority["schema"] == AUTHORITY_SCHEMA, AUTHORITY_HOLD)
    markets, routes = check_scope(authority, ads, release)
    observed = check_time(authority, not_before, now)
    check_decisions(authority["owner"], authority["independent_review"])
    check_staffing(authority["staffing"], routes, ads.get("schedule_receipt_sha256"))
    check_market_reviews(authority["market_reviews"], markets)
    check_ads_review(authority["ads_review"], documents, pins, asset_evidence=asset_evidence)
    require(ads.get("campaign_details_sha256") == authority["ads_review"]["campaign_details_sha256"], ADS_HOLD)
    try:
        details_observed = read_ads_time(ads.get("campaign_details_observed_at_utc"), allow_milliseconds=True)
        keywords_observed = observation_time(documents["ads_staged_keywords"].get("captured_at_utc"))
        assets_observed = observation_time(asset_evidence["latest_readback_utc"]) if asset_evidence is not None else observed
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError(TIME_HOLD) from None
    reviewed_receipt_times = (
        documents["ads_staged"]["latest_readback_utc"],
        documents["ads_destinations"]["latest_ad_readback_utc"],
        documents["ads_schedule"]["weekly_detail_evidence"]["captured_at_utc"],
    )
    if "schedule_search_observed_at_utc" in ads:
        reviewed_receipt_times += (ads["schedule_search_observed_at_utc"],)
    require(max(details_observed, keywords_observed, assets_observed) <= observed
            and all(utc_instant(value) <= observed for value in reviewed_receipt_times), TIME_HOLD)
    supported = check_capacity(documents.get("staffing_capacity"), authority, pins, not_before=not_before, now=now)
    return {
        "status": MATCHED,
        "authority_sha256": pins["authority"],
        "capacity_evidence_sha256": pins["staffing_capacity"],
        "supported_daily_enquiries": supported,
        "reviewed_markets": len(markets),
        "covered_routes": len(routes),
        "independently_authenticated_here": False,
        "activation_authorized": False,
    }
