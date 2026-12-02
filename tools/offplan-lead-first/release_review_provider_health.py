"""Check a reviewed Ads action diagnostic without contacting Google Ads."""

from datetime import timedelta
from hashlib import sha256
import json
import re

from check_ads_settings_readback import read_plan, require
from check_hosted_native_routes import digest
from check_official_ads_readback import ACTION_FIELDS
from release_review_hosted import DESTINATION_SHA256, _bounds, _document, _fields, _observation, _selected_routes, _utc


PROVIDER_HEALTH_DOCUMENT = "provider_action_health"
SUMMARY_DOCUMENT = "provider_action_summary"
DETAIL_DOCUMENT = "provider_action_detail"
NATIVE_HEALTH_DOCUMENTS = (SUMMARY_DOCUMENT, DETAIL_DOCUMENT)
PROVIDER_HEALTH_SCHEMA = "bsre.offplan.provider-action-health.v1"
PROVIDER_HEALTH_PROVENANCE = "AUTHENTICATED_GOOGLE_ADS_ACTION_HEALTH_READBACK"
PROVIDER_HEALTH_SOURCES = {
    "summary": "Google Ads Conversions Summary",
    "action_detail": "Google Ads conversion action details",
}
HEALTH_FIELDS = {
    "schema", "account_id", "scope_sha256", "action_id", "destination_sha256", "configuration_sha256_by_route",
    "summary_tracking_status", "blocking_setup_issues", "readback_sources",
}
NATIVE_IDENTITY = {"schema", "source", "observed_at_utc", "account_id", "action_name", "tracking_status"}
SUMMARY_FIELDS = NATIVE_IDENTITY | {
    "range_shown", "source_label", "optimization_label", "all_conversions", "all_conversion_value",
    "exact_action_id_verified_in_this_view", "action_detail_verified_in_this_view",
    "configuration_changes", "test_conversion_requests",
}
DETAIL_FIELDS = NATIVE_IDENTITY | {
    "conversion_action_id", "blocking_issue", "provider_details", "settings_saved", "form_submissions",
    "conversion_requests",
}
BLOCKING_DETAIL_MESSAGES = (
    "conversion has never received data",
    "your conversion has never received a tag ping or attribution data",
)


def native_pair_digest(pins):
    bound = {name: pins[name] for name in NATIVE_HEALTH_DOCUMENTS}
    require(all(digest(pin) for pin in bound.values()), "Invalid native Ads action pair hashes")
    return sha256(json.dumps(bound, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def native_time(value):
    if isinstance(value, str) and (match := re.fullmatch(r"(.{19})\.([0-9]{3})Z", value)):
        return _utc(match.group(1) + "Z") + timedelta(milliseconds=int(match.group(2)))
    return _utc(value)


def zero_count(value):
    return type(value) is int and value == 0


def verify_native_pair(documents, pins, health, *, earliest, latest):
    summary = _fields(_document(documents, pins, SUMMARY_DOCUMENT), SUMMARY_FIELDS, "native action Summary")
    detail = _fields(_document(documents, pins, DETAIL_DOCUMENT), DETAIL_FIELDS, "native action Details")
    require(health["source_evidence_sha256"] == native_pair_digest(pins),
            "The Ads action health receipt is detached from the pinned native pair")
    require(summary["schema"] == "bsre.private.ads-action-summary.v1"
            and summary["source"] == "AUTHENTICATED_GOOGLE_ADS_CONVERSIONS_SUMMARY"
            and detail["schema"] == "bsre.private.ads-action-detail-diagnostic.v1"
            and detail["source"] == "AUTHENTICATED_GOOGLE_ADS_EXACT_ACTION_DETAILS",
            "Expected native Ads action Summary and Details captures")
    require(summary["account_id"] == detail["account_id"] == health["account_id"]
            and summary["action_name"] == detail["action_name"] == ACTION_FIELDS["conversion_action.name"]
            and detail["conversion_action_id"] == health["action_id"]
            and summary["source_label"] == "Website" and summary["optimization_label"] == "Secondary"
            and summary["exact_action_id_verified_in_this_view"] is False
            and summary["action_detail_verified_in_this_view"] is False,
            "Native Ads action pair does not match the approved account, name and exact action")
    summary_at, detail_at = (native_time(capture["observed_at_utc"]) for capture in (summary, detail))
    require(earliest <= summary_at <= detail_at <= latest
            and detail_at.replace(microsecond=0) == _utc(health["observed_at_utc"]),
            "Native Ads action pair observations are unordered or outside the current review window")
    require(summary["tracking_status"] == detail["tracking_status"] == health["summary_tracking_status"],
            "Native Ads action pair statuses do not match the health receipt")
    details = detail["provider_details"]
    require(details is None or isinstance(details, str), "Native Ads action provider details must be text or null")
    details_text = " ".join((details or "").casefold().split())
    require(detail["blocking_issue"] is None and not any(message in details_text for message in BLOCKING_DETAIL_MESSAGES),
            "Native Ads action Details must show no blocking setup issue")
    require(detail["settings_saved"] is False
            and all(zero_count(value) for value in (
                summary["configuration_changes"], summary["test_conversion_requests"],
                detail["form_submissions"], detail["conversion_requests"],
            )), "Native Ads action proof must be read-only with zero submissions or conversion requests")


def verify_provider_health(documents, pins, ads, measurement, *, not_before, now, require_native=False):
    """Bind the current action diagnostic to the assessed Ads scope and route configurations."""
    earliest, latest = _bounds(not_before, now)
    selected = _selected_routes(ads)
    require(isinstance(measurement, dict) and measurement.get("status") == "PRELAUNCH_CONFIGURATION_MATCHED",
            "Matched provider configuration is required before checking action health")
    earliest = max(earliest, _utc(measurement.get("hosted_checks_observed_at_utc")))
    configured = _fields(measurement.get("configured_routes"), selected.keys(), "configured action routes")
    route_pins = {}
    for route, configuration in configured.items():
        require(isinstance(configuration, dict) and digest(configuration.get("configuration_sha256")),
                "A matched provider configuration digest is required for every selected route")
        route_pins[route] = configuration["configuration_sha256"]
        earliest = max(earliest, _utc(configuration.get("observed_at_utc")))

    health = _document(documents, pins, PROVIDER_HEALTH_DOCUMENT)
    _observation(health, HEALTH_FIELDS, PROVIDER_HEALTH_PROVENANCE, earliest, latest)
    plan, _ = read_plan()
    require(health["schema"] == PROVIDER_HEALTH_SCHEMA and health["readback_sources"] == PROVIDER_HEALTH_SOURCES,
            "Expected Google Ads Conversions Summary and exact action detail readback")
    require(health["account_id"] == ads.get("account_id") == plan["account_id"]
            and health["scope_sha256"] == ads["scope_sha256"] == pins.get("ads_scope")
            and health["action_id"] == plan["accepted_conversion_policy"]["action_id"]
            and health["destination_sha256"] == DESTINATION_SHA256
            and health["configuration_sha256_by_route"] == route_pins,
            "Action health does not match the reviewed account, Ads scope, action, destination or route configurations")
    require(health["summary_tracking_status"] in ("Active", "Awaiting conversions"),
            "Google Ads action health must be Active or Awaiting conversions")
    require(type(health["blocking_setup_issues"]) is list and not health["blocking_setup_issues"],
            "Action detail must explicitly show no blocking setup issues")
    if require_native or any(name in pins for name in NATIVE_HEALTH_DOCUMENTS):
        verify_native_pair(documents, pins, health, earliest=earliest, latest=latest)
    return {
        "status": "PROVIDER_ACTION_HEALTH_MATCHED",
        "observed_at_utc": health["observed_at_utc"],
        "summary_tracking_status": health["summary_tracking_status"],
    }
