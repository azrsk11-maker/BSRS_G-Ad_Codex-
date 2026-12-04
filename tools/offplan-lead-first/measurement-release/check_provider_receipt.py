"""Join pinned, independently reviewed off-plan provider evidence offline."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from check_gtm_exports import VerificationError, read_json, require
from check_gtm_publication import GTM_CAPTURE_SHA256, verify_publication
from compose_country_review import LOCALIZED_FORWARD_SHA256


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from check_hosted_native_routes import LOCALES
    from release_review_common import (
        GERMAN_ADVERTISING_ROUTE, JOINED_RETRY_PROFILE, JOINED_RETRY_RELEASE,
        REGIONAL_ADVERTISING_POLICIES, STRICT_RELEASES,
        WITHDRAWAL_REVIEW_RELEASE, regional_advertising_policy,
    )
finally:
    sys.path.pop(0)


CONFIG_SCHEMA = "bsre.offplan.provider-configuration.v1"
PAID_SCHEMA = "bsre.offplan.genuine-paid-receipt.v1"
AGGREGATE_SCHEMA = "bsre.offplan.ads-action-aggregate.v1"
AGGREGATE_PROVENANCE = "AUTHENTICATED_GOOGLE_ADS_AGGREGATE_ACTION_REPORT"
AGGREGATE_HOLD = "Ads aggregate action reporting cannot establish transaction-level attribution or deduplication"
LAUNCH = Path(__file__).resolve().parents[1] / "launch.json"
FORWARD_SHA256 = "d48af0e98eaed162500cdf90ed498daa7751c6b75af4470b63facb2ab192c384"
REGIONAL_FORWARD_RELEASES = {pair.forward_version: pair for pair in STRICT_RELEASES if pair != JOINED_RETRY_RELEASE}
FORWARD_PACKAGES = {
    "0.2.26": FORWARD_SHA256,
    "0.2.29": LOCALIZED_FORWARD_SHA256,
    **{version: pair.forward_sha256 for version, pair in REGIONAL_FORWARD_RELEASES.items()},
}
DESTINATION_SHA256 = "41a6bcda74817721ca274095fec574e7a588d0a9e4ba983d2c03f00ecf6a04c0"
TEST_CAPTURE_SHA256 = "20666277a989f2632a4f3278319b857becb29b460a40ed86d781c1b056ac9aa5"
PAGE_ID = 26751
INDIA_PAGE_ID = 26865
INDIA_PATH = "/off-plan-dubai-en-in/"
INDIA_ROUTE = "india-en"
CANONICAL_ROUTE = "uae"
OBSERVATION = {"provenance", "observed_at_utc", "source_evidence_sha256"}


def fields(row, expected, label):
    require(isinstance(row, dict) and row.keys() == expected, f"Unexpected {label} fields")


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def pinned(path, expected, label):
    data, actual = read_json(path)
    require(digest(expected) and actual == expected, f"{label} SHA-256 mismatch")
    return data


def utc(value, now):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value),
            "Expected an exact UTC timestamp")
    timestamp = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    require(timestamp <= now, "Evidence timestamp is in the future")
    return timestamp


def observe(row, extra, provenance, now):
    fields(row, OBSERVATION | extra, provenance)
    require(row["provenance"] == provenance and digest(row["source_evidence_sha256"]),
            "Required source provenance and evidence digest are missing")
    return utc(row["observed_at_utc"], now)


def distinct_sources(*rows):
    require(len({row["source_evidence_sha256"] for row in rows}) == len(rows),
            "Distinct observations must identify distinct source evidence")


def reviewed_scope():
    launch, _ = read_json(LAUNCH)
    policy = launch["accepted_conversion_policy"]
    uae, = [market for market in launch["markets"] if market["country_code"] == "AE"]
    return {
        "account": launch["account_id"], "action_id": policy["action_id"],
        "optimization": policy["optimization"], "count": policy["count"],
        "fallback_aed": policy["fallback_value_aed"], "duplicate_ga4_import": policy["duplicate_ga4_import"],
        "url": launch["site_origin"] + launch["english_funnel_path"],
        "campaign_id": uae["campaign_id"], "ad_group_id": uae["offplan_ad_group_id"], "ad_id": uae["ad_id"],
    }


def reviewed_route_scope(release_review, approved_sha256, now, *, path, forward_version, postlaunch, joined=False):
    """Verify a separately approved paused Ads packet for the exact regional or India English route."""
    forward_release = JOINED_RETRY_RELEASE if joined else REGIONAL_FORWARD_RELEASES.get(forward_version)
    region_policy = regional_advertising_policy(path, forward_release)
    regional = region_policy is not None
    require(release_review is not None and digest(approved_sha256),
            "Regional evidence requires a separately reviewed Ads and hosted manifest and SHA-256" if regional else
            "India English requires a separately reviewed private Ads manifest and SHA-256")
    # This command also runs directly from the nested measurement directory.
    sys.path.insert(0, str(LAUNCH.parent))
    try:
        import check_current_offplan_release as release
        from release_review_ads import ADS_DOCUMENTS, verify_ads_evidence
        from release_review_hosted import _check_existing_route_receipt
    finally:
        sys.path.pop(0)

    try:
        manifest, not_before = release.read_manifest(release_review, approved_sha256, now)
        pins = manifest["documents"]
        expected_schema = release.PHONE_REVIEW_SCHEMA if regional else release.REVIEW_SCHEMA
        if forward_release == JOINED_RETRY_RELEASE:
            expected_schema = release.JOINED_RETRY_REVIEW_SCHEMA
        elif forward_release == WITHDRAWAL_REVIEW_RELEASE:
            expected_schema = release.WITHDRAWAL_REVIEW_SCHEMA
        expected_documents = set(ADS_DOCUMENTS) | ({"hosted_route_receipt"} if regional else set())
        require(manifest["schema"] == expected_schema and manifest["scope"] == "business"
                and pins.keys() == expected_documents,
                "Regional evidence requires a business-scope manifest with exact Ads and hosted evidence" if regional else
                "India English requires a business-scope Ads-only review manifest")
        documents, failures = release.read_documents(release_review.parent, pins)
        require(not failures, "India Ads review documents are missing or have changed")
        verify_ads = release.verify_archived_stage if postlaunch else verify_ads_evidence
        ads = verify_ads(documents, pins, not_before=not_before, now=now)
        if regional:
            public, _, _ = _check_existing_route_receipt(documents["hosted_route_receipt"], ads["routes"],
                                                        not_before, now, forward_release)
    except VerificationError:
        raise
    except (OSError, *release.INVALID):
        raise VerificationError("Staged Ads or hosted review did not match the pinned route evidence") from None

    scope = reviewed_scope()
    country, notice_version = region_policy if regional else ("IN", None)
    locale = LOCALES[path]
    require(ads["account_id"] == scope["account"] and country in ads["selected_markets"]
            and ads["routes"].get(path) == {"country": country, "locale": locale},
            f"The reviewed Ads packet must select {country if regional else 'India'} and include its exact {locale} route")
    url = release.SITE + path
    parent = documents["ads_scope"]["markets"][country]["campaign_id"]
    approved_ads = frozenset((row["campaign_id"], row["ad_group_id"], row["ad_id"])
                             for row in documents["ads_destination_review"]["ads"]
                             if row["country"] == country and row["locale"] == locale
                             and row["final_url"] == url and row["campaign_id"] == parent)
    require(approved_ads, "No reviewed ad matches the applied parent and exact locale and route")
    binding = {
        "route_path": path, "scope_sha256": pins["ads_scope"], "ads_staged_sha256": pins["ads_staged"],
        "ads_destination_review_sha256": pins["ads_destination_review"], "ads_destinations_sha256": pins["ads_destinations"],
    }
    if regional:
        binding["hosted_route_receipt_sha256"] = pins["hosted_route_receipt"]
        scope["country_notice_version"] = notice_version
    for key in ("campaign_id", "ad_group_id", "ad_id"):
        del scope[key]
    return scope | {
        "url": url, "page_id": public[path] if regional else INDIA_PAGE_ID, "approved_ads": approved_ads,
        "configuration_not_before": not_before, "ads_observed_at": release.instant(ads["latest_readback_utc"]),
    }, binding


def verify_configuration(data, scope, now, gtm_export, gtm_observation, gtm_capture, *, forward_sha256):
    fields(data, {"schema", "wordpress", "ads", "gtm"}, "configuration")
    wordpress, ads, gtm = (data[key] for key in ("wordpress", "ads", "gtm"))
    wp_fields = {"url", "page_id", "archive_sha256", "advertising_enabled"}
    if "country_notice_version" in scope:
        wp_fields.add("country_notice_version")
    wp_time = observe(wordpress, wp_fields, "AUTHENTICATED_HOST_AND_WORDPRESS_READBACK", now)
    ads_keys = {"account", "action_id", "optimization", "count", "fallback_aed", "duplicate_ga4_import"}
    ads_time = observe(ads, ads_keys | {"destination_sha256", "auto_tagging", "website_source", "account_level_goal"},
                       "AUTHENTICATED_GOOGLE_ADS_CONFIGURATION", now)
    gtm_time = observe(gtm, set(), "AUTHENTICATED_GTM_VERSIONS_READBACK", now)
    distinct_sources(wordpress, ads, gtm)
    require(wordpress["url"] == scope["url"] and wordpress["page_id"] == scope.get("page_id", PAGE_ID)
            and wordpress["archive_sha256"] == forward_sha256 and wordpress["advertising_enabled"] is True,
            "Exact deployed canonical page, forward package or advertising setting was not established")
    if "country_notice_version" in scope:
        require(wordpress["country_notice_version"] == scope["country_notice_version"],
                "The regional advertising policy differs from the exact forward archive")
    if "configuration_not_before" in scope:
        require(type(wordpress["page_id"]) is int and scope["configuration_not_before"] <= min(wp_time, ads_time, gtm_time),
                "Provider observations must cover the exact page within the reviewed window")
    require(all(ads[key] == scope[key] for key in ads_keys)
            and type(ads["fallback_aed"]) is int and ads["duplicate_ga4_import"] is False
            and ads["destination_sha256"] == DESTINATION_SHA256 and ads["website_source"] is True
            and ads["account_level_goal"] is False and ads["auto_tagging"] is True,
            "Ads account, approved native action or configuration differs")
    publication = verify_publication(gtm_export, gtm_observation, gtm["source_evidence_sha256"],
                                     gtm_capture, GTM_CAPTURE_SHA256)
    require(gtm["observed_at_utc"] == publication["observed_at_utc"], "GTM observation times differ")
    return max(wp_time, ads_time, gtm_time), publication["live_version_id"]


def excluded_transaction(capture):
    test = pinned(capture, TEST_CAPTURE_SHA256, "Excluded TEST capture")
    event_id = test["event_id"]
    require(test["status"] == "ACCEPTED" and test["optional_purposes_denied"] is True
            and test["measurement_eligible"] is False and test["browser_conversion_code_executed"] is False
            and isinstance(event_id, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", event_id),
            "Excluded delivery TEST receipt was not established")
    return sha256(event_id.encode("utf-8")).hexdigest()


def verify_paid(data, configuration_sha256, scope, configured_at, live_version, excluded, now, *, forward_sha256,
                binding=None):
    extras = {} if binding is None else binding
    fields(data, {"schema", "configuration_sha256", "paid_click", "receipt", "provider"} | extras.keys(), "paid evidence")
    require(data["schema"] == PAID_SCHEMA and data["configuration_sha256"] == configuration_sha256,
            "Paid evidence does not bind the reviewed configuration")
    require(all(data[key] == value for key, value in extras.items()), "India paid evidence differs from the reviewed Ads binding")
    click, receipt, provider = (data[key] for key in ("paid_click", "receipt", "provider"))
    require(not isinstance(provider, dict) or provider.get("provenance") != AGGREGATE_PROVENANCE, AGGREGATE_HOLD)
    click_keys = {"account", "campaign_id", "ad_group_id", "ad_id", "url"}
    click_link = {"click_id_kind", "click_id_sha256"}
    click_observed = observe(click, click_keys | click_link | {"clicked_at_utc"},
                             "AUTHENTICATED_GOOGLE_ADS_PAID_CLICK_READBACK", now)
    receipt_observed = observe(receipt, click_link | {"url", "page_id", "archive_sha256",
                                         "transaction_id_sha256", "accepted_at_utc", "record_kind",
                                         "measurement_eligible", "replayed"}, "VERIFIED_SIGNED_INTAKE_RECEIPT", now)
    provider_observed = observe(provider, click_link | {"account", "action_id", "destination_sha256", "live_gtm_version",
                                           "transaction_id_sha256", "producer", "conversion_at_utc",
                                           "attributed_count", "duplicate_count"},
                                "AUTHENTICATED_GOOGLE_ADS_ATTRIBUTION_AND_DEDUPLICATION", now)
    distinct_sources(click, receipt)
    distinct_sources(provider, receipt)
    if binding is None:
        require(all(click[key] == scope[key] for key in click_keys), "Paid click is outside the canonical UAE child scope")
    else:
        identity = tuple(click[key] for key in ("campaign_id", "ad_group_id", "ad_id"))
        require(click["account"] == scope["account"] and click["url"] == scope["url"]
                and all(isinstance(value, str) for value in identity) and identity in scope["approved_ads"],
                "Paid click is outside the independently reviewed India English ad scope")
    require(receipt["record_kind"] == "GENUINE_ENQUIRY" and receipt["measurement_eligible"] is True
            and receipt["replayed"] is False and receipt["url"] == scope["url"]
            and receipt["page_id"] == scope.get("page_id", PAGE_ID) and receipt["archive_sha256"] == forward_sha256
            and (binding is None or type(receipt["page_id"]) is int),
            "Receipt is ineligible, a TEST or replay, or outside the reviewed route")
    require(provider["account"] == scope["account"] and provider["action_id"] == scope["action_id"]
            and provider["destination_sha256"] == DESTINATION_SHA256 and provider["live_gtm_version"] == live_version
            and provider["producer"] == "NATIVE_WEBSITE_ACTION"
            and type(provider["attributed_count"]) is int and provider["attributed_count"] == 1
            and type(provider["duplicate_count"]) is int and provider["duplicate_count"] == 0,
            "Approved native action or single attributed conversion and deduplication evidence differs")
    require(digest(click["click_id_sha256"]) and digest(receipt["transaction_id_sha256"])
            and click["click_id_kind"] in ("gclid", "gbraid", "wbraid")
            and all(click[key] == receipt[key] == provider[key] for key in click_link)
            and receipt["transaction_id_sha256"] == provider["transaction_id_sha256"],
            "Provider, paid click and signed receipt identifiers do not reconcile")
    require(receipt["transaction_id_sha256"] != excluded, "The approved delivery TEST is excluded")
    clicked = utc(click["clicked_at_utc"], now)
    accepted = utc(receipt["accepted_at_utc"], now)
    converted = utc(provider["conversion_at_utc"], now)
    require(configured_at <= clicked <= accepted <= converted
            and clicked <= click_observed and accepted <= receipt_observed and converted <= provider_observed,
            "Deployment, paid click, accepted receipt and provider evidence timestamps do not reconcile")


def review(configuration, configuration_sha256, *, gtm_export=None, gtm_observation=None, gtm_capture=None,
           paid_receipt=None, paid_sha256=None, excluded_test_capture=None, forward_version=None,
           route=CANONICAL_ROUTE, release_review=None, release_review_sha256=None, release_profile=None):
    result = {"status": "HOLD", "configuration_evidence_matched": False, "paid_attribution_evidence_matched": False,
              "provider_independently_checked": False, "launch_ready": False, "activation_authorized": False}
    try:
        require(release_profile in (None, JOINED_RETRY_PROFILE), "Select a supported provider review profile")
        joined = release_profile == JOINED_RETRY_PROFILE
        if forward_version is None:
            forward_version = JOINED_RETRY_RELEASE.forward_version if joined else "0.2.26"
        require(not joined or forward_version == JOINED_RETRY_RELEASE.forward_version,
                "The joined retry profile requires forward version 0.2.35")
        require(forward_version in FORWARD_PACKAGES, "Select an exact reviewed forward package version")
        forward_release = JOINED_RETRY_RELEASE if joined else REGIONAL_FORWARD_RELEASES.get(forward_version)
        regional = regional_advertising_policy(route, forward_release) is not None
        require(route in (CANONICAL_ROUTE, INDIA_ROUTE) or regional, "Select a supported provider evidence route")
        require(route != INDIA_ROUTE or forward_version == "0.2.29" or forward_release is not None,
                "India English requires exact forward version 0.2.29, 0.2.31 or 0.2.35")
        require(route != CANONICAL_ROUTE or (release_review is None and release_review_sha256 is None),
                "The private Ads review is only used for the separately bound regional and India English routes")
        require(route != INDIA_ROUTE or (paid_receipt is None) == (paid_sha256 is None),
                "India paid receipt evidence and its SHA-256 must be supplied together")
        require(not regional or (forward_release is not None and paid_receipt is None
                                 and paid_sha256 is None),
                "Regional routes require a reviewed forward profile and prelaunch configuration only")
        forward_sha256 = forward_release.forward_sha256 if forward_release else FORWARD_PACKAGES[forward_version]
        now = datetime.now(timezone.utc)
        config = pinned(configuration, configuration_sha256, "Configuration")
        require(config.get("schema") == CONFIG_SCHEMA, "No authenticated provider configuration bundle")
        require(all(path is not None for path in (gtm_export, gtm_observation, gtm_capture)),
                "Current GTM export, live observation and original capture are required")
        binding = None
        if route == INDIA_ROUTE or regional:
            path = route if regional else INDIA_PATH
            scope, binding = reviewed_route_scope(release_review, release_review_sha256, now, path=path,
                                                  forward_version=forward_version, postlaunch=paid_receipt is not None,
                                                  joined=joined)
        else:
            scope = reviewed_scope()
        configured_at, live_version = verify_configuration(config, scope, now, gtm_export, gtm_observation, gtm_capture,
                                                            forward_sha256=forward_sha256)
        if binding is not None:
            result.update(binding)
            configured_at = max(configured_at, scope["ads_observed_at"])
        result.update(configuration_evidence_matched=True, configuration_sha256=configuration_sha256)
        require(paid_receipt is not None and paid_sha256 is not None, "Genuine paid receipt evidence is unavailable")
        paid = pinned(paid_receipt, paid_sha256, "Paid evidence")
        if paid.get("schema") == AGGREGATE_SCHEMA:
            require(binding is None, AGGREGATE_HOLD)
            fields(paid, {"schema", "configuration_sha256", "aggregate"}, "aggregate action report")
            aggregate = paid["aggregate"]
            observe(aggregate, {"account", "action_id"}, AGGREGATE_PROVENANCE, now)
            require(paid["configuration_sha256"] == configuration_sha256
                    and all(aggregate[key] == scope[key] for key in ("account", "action_id")),
                    "Aggregate report is outside the reviewed Ads account, action or configuration")
            result.update(aggregate_report_projection_sha256=paid_sha256, reason=AGGREGATE_HOLD)
            return result
        require(excluded_test_capture is not None, "The pinned delivery TEST capture is required for exclusion")
        excluded = excluded_transaction(excluded_test_capture)
        verify_paid(paid, configuration_sha256, scope, configured_at, live_version, excluded, now,
                    forward_sha256=forward_sha256, binding=binding)
    except (OSError, KeyError, TypeError, ValueError) as error:
        result["reason"] = str(error) if isinstance(error, VerificationError) else "Invalid evidence or timestamp"
        return result
    result.update(status="MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE", paid_attribution_evidence_matched=True,
                  paid_sha256=paid_sha256)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("configuration", type=Path)
    parser.add_argument("configuration_sha256")
    parser.add_argument("--gtm-export", type=Path)
    parser.add_argument("--gtm-observation", type=Path)
    parser.add_argument("--gtm-capture", type=Path)
    parser.add_argument("--paid-receipt", type=Path)
    parser.add_argument("--paid-sha256")
    parser.add_argument("--excluded-test-capture", type=Path)
    parser.add_argument("--forward-version", choices=FORWARD_PACKAGES,
                        help="Reviewed forward version (default: 0.2.26, or 0.2.35 for joined-retry)")
    parser.add_argument("--release-profile", choices=(JOINED_RETRY_PROFILE,),
                        help="Select the exact joined archive for version 0.2.35")
    parser.add_argument("--route", choices=(CANONICAL_ROUTE, INDIA_ROUTE, *REGIONAL_ADVERTISING_POLICIES,
                                            GERMAN_ADVERTISING_ROUTE),
                        default=CANONICAL_ROUTE)
    parser.add_argument("--release-review", type=Path)
    parser.add_argument("--release-review-sha256")
    result = review(**vars(parser.parse_args()))
    print(json.dumps(result))
    return 3 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
