"""Check a reviewed Ads action diagnostic without contacting Google Ads."""

from check_ads_settings_readback import read_plan, require
from check_hosted_native_routes import digest
from release_review_hosted import DESTINATION_SHA256, _bounds, _document, _fields, _observation, _selected_routes, _utc


PROVIDER_HEALTH_DOCUMENT = "provider_action_health"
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


def verify_provider_health(documents, pins, ads, measurement, *, not_before, now):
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
    return {
        "status": "PROVIDER_ACTION_HEALTH_MATCHED",
        "observed_at_utc": health["observed_at_utc"],
        "summary_tracking_status": health["summary_tracking_status"],
    }
