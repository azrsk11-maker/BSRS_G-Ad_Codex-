"""Review action-time account automation evidence for the paused Ads scope."""

from pathlib import Path
import re
import sys

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_offplan_ad_destinations import DUBAI
from check_uae_activation_scope import timestamp
from official_ads_automation_inventory import verify as verify_subscriptions, verify_manager_links

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release-control"))
try:
    from release_packet import AUTOMATION_SAFE_STATE
finally:
    sys.path.pop(0)


DOCUMENT = "ads_automation"
SUBSCRIPTION_SEARCH = "ads_recommendation_subscription_search"
MANAGER_LINK_SEARCH = "ads_direct_manager_link_search"
SCHEMA = "bsre.offplan.ads-automation-review.v1"
DIGEST = re.compile(r"[a-f0-9]{64}")


def verify_automation(documents, pins, ads, *, not_before, now):
    review = documents[DOCUMENT]
    require(isinstance(review, dict) and review.keys() == {
        "schema", "method", "account", "scope_sha256", "settings_capture_sha256", "source_evidence_sha256",
        "observed_at_utc", "valid_until_utc", "production_synthetic_conversions", "automation",
        "reviewed_direct_manager_ids",
    }, "Complete shared account, manager and external-writer review required")
    scope = review["scope_sha256"]
    settings = review["settings_capture_sha256"]
    original = review["source_evidence_sha256"]
    require(review["schema"] == SCHEMA and review["method"] == "AUTHENTICATED_CONFIGURATION_READBACK"
            and review["account"] == ads["account_id"] and scope == ads["scope_sha256"]
            and settings == ads["settings_capture_sha256"] and isinstance(original, str)
            and DIGEST.fullmatch(original) and original not in (scope, settings), "Automation evidence scope differs")
    observed = timestamp(review["observed_at_utc"])
    expiry = timestamp(review["valid_until_utc"])
    require(not_before <= observed <= now < expiry and observed.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Automation evidence is outside the current or frozen action window")
    counts = review["automation"]
    test_conversions = review["production_synthetic_conversions"]
    require(type(test_conversions) is int and test_conversions == 0 and isinstance(counts, dict)
            and all(type(value) is int for value in counts.values()) and counts == AUTOMATION_SAFE_STATE,
            "Enabled auto-apply, launch-capable automation or incomplete control review")
    managers = review["reviewed_direct_manager_ids"]
    require(isinstance(managers, list) and all(isinstance(value, str) and re.fullmatch(r"[0-9]{10}", value)
            and value != review["account"].replace("-", "") for value in managers)
            and len(managers) == len(set(managers)), "Exact distinct reviewed direct manager identities required")
    start = not_before.strftime(CAPTURE_TIME_FORMAT)
    result = {"reviewed_automation_summary_matched": True, "observed_at_utc": review["observed_at_utc"],
              "review_sha256": pins[DOCUMENT]}
    if SUBSCRIPTION_SEARCH in pins:
        subscriptions = verify_subscriptions(documents[SUBSCRIPTION_SEARCH], pins[SUBSCRIPTION_SEARCH], start, now=now)
        require(subscriptions["status"] == "NO_ENABLED_API_SUBSCRIPTIONS", "Enabled Google Ads recommendation subscription")
        result["subscription_search_matched"] = True
    if MANAGER_LINK_SEARCH in pins:
        links = verify_manager_links(documents[MANAGER_LINK_SEARCH], pins[MANAGER_LINK_SEARCH], start, now=now)
        require(links["active_direct_manager_ids"] == sorted(managers), "Direct manager scope differs from the review")
        result["direct_manager_links_observed"] = links["links_observed"]
    return result
