"""Check pinned hosted and prelaunch measurement evidence without contacting a provider.

The packet reader authenticates evidence provenance and the input-document
digests. These leaves reconcile observed scope, times and reviewed identities.
"""

from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from check_ads_settings_readback import read_plan, require
import check_hosted_native_routes as hosted_routes
from check_hosted_native_routes import LOCALES, OTHER_GATES, SITE, UAE, INDIA, VIEW, digest
from check_native_draft_readback import COUNTRY_SLUGS
from check_uae_activation_scope import timestamp as hosted_timestamp
from localized_privacy_evidence import LOCALIZED_PRIVACY_ROUTES, verify_localized_privacy
from privacy_evidence_markup import verify_form_link, verify_notice
from release_review_common import (
    GERMAN_ADVERTISING_ROUTE, R7_RELEASE, REGIONAL_ADVERTISING_POLICIES, STRICT_RELEASES,
    WITHDRAWAL_REVIEW_RELEASE, regional_advertising_policy,
)
from release_review_granted_transport import verify_original_grant

sys.path.insert(0, str(Path(__file__).with_name("measurement-release")))
try:
    from check_gtm_exports import MAX_JSON_BYTES as MAX_GTM_JSON_BYTES, PUBLIC_ID as GTM_PUBLIC_ID
    from check_gtm_publication import GTM_CAPTURE_SHA256, verify_publication_documents
finally:
    sys.path.pop(0)


HOSTED_DOCUMENTS = ("hosted_route_receipt", "hosted_cutover", "candidate_delivery", "approved_privacy", "published_privacy")
HOSTED_ROUTE_ORIGINAL_DOCUMENTS = (
    "hosted_native_inventory", "hosted_anonymous_capture", "hosted_route_review", "hosted_route_forward",
)
HOSTED_ROUTE_DRAFT_DOCUMENTS = ("hosted_native_draft_batch", "hosted_native_draft_scope")
WEBSITE_ONLY_DOCUMENT = "hosted_website_only"
WEBSITE_ONLY_SCHEMA = "bsre.offplan.hosted-website-only-evidence.v1"
WEBSITE_ONLY_PROVENANCE = "AUTHENTICATED_WORDPRESS_COUNTRY_BINDING_READBACK"
WEBSITE_ONLY_PATHS = {f"/{slug}/" for slug in COUNTRY_SLUGS}
HOSTED_DIAGNOSTIC_STATUS = "HOSTED_ROUTE_AND_PRIVACY_MATCHED_DIAGNOSTIC_ONLY"
MEASUREMENT_DOCUMENTS = ("hosted_measurement_checks", "provider_configuration", "provider_configuration_receipt")
INDIA_MEASUREMENT_DOCUMENTS = ("india_provider_configuration", "india_provider_configuration_receipt")
GTM_PUBLICATION_DOCUMENTS = ("gtm_live_export", "gtm_live_observation", "gtm_original_capture")
REGIONAL_MEASUREMENT_DOCUMENTS = {
    path: (f"{country.lower()}_provider_configuration", f"{country.lower()}_provider_configuration_receipt")
    for path, (country, _) in REGIONAL_ADVERTISING_POLICIES.items()
}
GERMAN_MEASUREMENT_DOCUMENTS = ("de_de_provider_configuration", "de_de_provider_configuration_receipt")


def regional_measurement_documents(release):
    if release == WITHDRAWAL_REVIEW_RELEASE:
        return {**REGIONAL_MEASUREMENT_DOCUMENTS, GERMAN_ADVERTISING_ROUTE: GERMAN_MEASUREMENT_DOCUMENTS}
    return REGIONAL_MEASUREMENT_DOCUMENTS



CUTOVER_SCHEMA = "bsre.offplan.hosted-cutover-evidence.v3"
PREIMAGE_VERSION = "0.2.12"
PREIMAGE_SHA256 = "fe7c6d2fd8d6e23d78f77f6a3b08dd12b648fe7731931d42c323019e20b1ab79"
PREIMAGE_MEMBER_COUNT = 30
PREIMAGE_PLUGIN_PATH = "public_html/wp-content/plugins/bsre-enquiries"
PREIMAGE_PROVENANCE = "AUTHENTICATED_SITE_SCOPED_FILE_MANAGER_SELECTED_FOLDER_DOWNLOAD_ZIP"
DELIVERY_SCHEMA = "bsre.offplan.candidate-delivery-evidence.v1"
PHONE_DELIVERY_SCHEMA = "bsre.offplan.candidate-delivery-evidence.v2"
DELIVERY_SOURCES = {
    "private_lead_sheet": "AUTHENTICATED_PRIVATE_LEAD_SHEET_READBACK",
    "marketing_inbox": "AUTHENTICATED_MARKETING_INBOX_READBACK",
}
APPROVED_PRIVACY_SCHEMA = "bsre.offplan.approved-privacy-review.v1"
PRIVACY_SCHEMA = "bsre.offplan.published-privacy-evidence.v2"
WITHDRAWAL_PRIVACY_APPROVAL = "bsre.offplan.approved-privacy-review.v2"
WITHDRAWAL_PRIVACY_SCHEMA = "bsre.offplan.published-privacy-evidence.v3"
MEASUREMENT_SCHEMA = "bsre.offplan.hosted-measurement-checks.v2"
CONFIG_SCHEMA = "bsre.offplan.provider-configuration.v1"
CANONICAL_PAGE_ID = 26751
INDIA_PAGE_ID = 26865
PROTECTED_PAGE_IDS = {26750, CANONICAL_PAGE_ID, INDIA_PAGE_ID}
ADS_CANONICAL_LOCALE = "en-AE"
CANONICAL_PRIVACY_URL = SITE + "/property-enquiry-privacy-notice/"
DESTINATION_SHA256 = "41a6bcda74817721ca274095fec574e7a588d0a9e4ba983d2c03f00ecf6a04c0"
EXCLUDED_TEST_SHA256 = "20666277a989f2632a4f3278319b857becb29b460a40ed86d781c1b056ac9aa5"
# SHA-256 of the event ID in the exact approved delivery TEST capture above.
EXCLUDED_TEST_TRANSACTION_SHA256 = "4484f4eebf0aee1563df3bcf1784e03a3a05442cda2ef7d9e0eab3864fa46a32"
DELIVERY_HOLD = "Candidate delivery reconciliation requires an existing genuine receipt and one match per destination"
OBSERVATION = {"provenance", "observed_at_utc", "source_evidence_sha256"}
PROVIDER_RECEIPT_FIELDS = {
    "status", "configuration_evidence_matched", "paid_attribution_evidence_matched",
    "provider_independently_checked", "launch_ready", "activation_authorized", "configuration_sha256", "reason",
}
ROUTE_RECEIPT_ADS_BINDINGS = {
    "scope_sha256": ("scope_sha256", "ads_scope"),
    "ads_staged_sha256": ("staged_sha256", "ads_staged"),
    "ads_destination_review_sha256": ("destination_review_sha256", "ads_destination_review"),
    "ads_destinations_sha256": ("destination_receipt_sha256", "ads_destinations"),
}
APPROVED_PRIVACY_DISCLOSURES = {"separate_optional_choices_disclosed", "personalization_denial_disclosed",
                                "choice_retention_disclosed", "closed_enquiry_retention_disclosed"}
ROUTE_PRIVACY_FIELDS = ({"page_id", "locale", "privacy_url", "fragment_locale", "fragment_sha256",
                         "preference_validity_days"} | APPROVED_PRIVACY_DISCLOSURES)
NO_EVENT_COUNTERS = {
    "default_optional_requests", "withdrawn_optional_requests", "default_conversion_commands",
    "withdrawn_conversion_commands", "forms_submitted", "synthetic_conversions_sent",
}
BROWSER_CHECKS = {
    "default_denial_observed", "withdrawal_retired_runtime", "published_disclosure_link_verified",
    "personalization_denied", "private_payload_excluded", "checked_without_click_id",
}
WEBSITE_ONLY_COUNTERS = {"optional_choice_controls", "optional_runtime_frames", "optional_provider_requests"}
GRANTED_ADS_PROVENANCE = "INDEPENDENT_HOSTED_BROWSER_ADS_TRANSPORT_READBACK"
ADS_ONLY_CONSENT = {
    "ad_storage": "granted", "ad_user_data": "granted",
    "analytics_storage": "denied", "ad_personalization": "denied",
}
ADS_SCRIPT_ORIGIN = "https://www.googletagmanager.com"
ADS_SCRIPT_PATHS = {"gtm_bootstrap": "/gtm.js", "ads_tag": "/gtag/js"}
GRANTED_ADS_COUNTERS = {"csp_violations", "failed_provider_requests", "conversion_commands", "conversion_requests"}
GRANTED_ADS_FIELDS = {
    "landing_url", "page_id", "configuration_sha256", "consent", "sandbox", "runtime_active",
    "network_overrides_disabled", "browser_cache_bypassed", "reviewed_tag_ids_matched", "runtime_csp_sha256", "scripts",
} | GRANTED_ADS_COUNTERS


def _fields(row, fields, label):
    require(isinstance(row, dict) and row.keys() == fields, f"Unexpected {label} fields")
    return row


def _document(documents, pins, name, *, value_type=dict):
    require(isinstance(documents, dict) and isinstance(pins, dict)
            and isinstance(documents.get(name), value_type) and digest(pins.get(name)),
            f"Pinned {name} evidence is required")
    return documents[name]


def _utc(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value),
            "Evidence must use an exact UTC timestamp")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError("Evidence must use a valid UTC timestamp") from None


def _bounds(not_before, now):
    earliest = _utc(not_before) if isinstance(not_before, str) else not_before
    latest = _utc(now) if isinstance(now, str) else now
    require(all(isinstance(value, datetime) and value.utcoffset() is not None for value in (earliest, latest))
            and earliest <= latest, "Evidence review window is invalid")
    return earliest, latest


def _observation(row, fields, provenance, earliest, latest):
    _fields(row, OBSERVATION | fields, "observation")
    require(row["provenance"] == provenance and digest(row["source_evidence_sha256"]),
            "Expected authenticated or independently reviewed source evidence")
    observed = _utc(row["observed_at_utc"])
    require(earliest <= observed <= latest, "Observation is outside the current review window")
    return observed


def _native_readback_time(value):
    require(isinstance(value, str), "Native and web capture times are required")
    try:
        return hosted_timestamp(value)
    except ValueError:
        raise ValueError("Native or web capture timestamp is invalid") from None


def _selected_routes(ads):
    require(isinstance(ads, dict) and digest(ads.get("scope_sha256")) and isinstance(ads.get("routes"), dict)
            and bool(ads["routes"]) and isinstance(ads.get("selected_markets"), list),
            "Reviewed Ads scope and exact landing routes are required")
    routes = ads["routes"]
    require(routes.keys() <= LOCALES.keys(), "Ads scope has an unknown hosted route")
    for path, route in routes.items():
        _fields(route, {"country", "locale"}, "Ads route")
        locale = ADS_CANONICAL_LOCALE if path == UAE else LOCALES[path]
        country = "AE" if path == UAE else locale.rsplit("-", 1)[-1]
        require(route == {"country": country, "locale": locale}, "Ads route country or locale differs")
    markets = ads["selected_markets"]
    require(all(isinstance(country, str) for country in markets)
            and sorted(markets) == sorted({route["country"] for route in routes.values()}),
            "Ads routes do not cover the exact selected markets")
    return routes


def _same_ids(actual, expected):
    return isinstance(actual, dict) and actual == expected and all(type(page_id) is int for page_id in actual.values())


def _check_existing_route_receipt(receipt, selected, earliest, latest, release, *, allow_website_only=False):
    phone_fields = {"phone_pattern_verified"} if release in STRICT_RELEASES else set()
    _fields(receipt, {"status", "scope", "forward_archive_sha256", "version", "native_capture_utc",
                      "web_capture_utc", "public_routes", "held_routes"} | OTHER_GATES.keys() | phone_fields,
            "hosted route reconciliation")
    require(receipt["status"] == "HOSTED_ROUTE_IDENTITY_RECONCILED"
            and receipt["scope"] == "HOSTED_ROUTE_IDENTITY_ONLY"
            and receipt["forward_archive_sha256"] == release.forward_sha256
            and receipt["version"] == release.forward_version
            and all(receipt[key] is False for key in OTHER_GATES),
            "Reconcile actual hosted routes against the exact forward archive")
    require(all(receipt[key] is True for key in phone_fields),
            "Verify the exact phone pattern on each public route")
    public = receipt["public_routes"]
    paid_and_canonical = selected.keys() | {UAE}
    allow_extra = WEBSITE_ONLY_PATHS if allow_website_only and release == WITHDRAWAL_REVIEW_RELEASE else set()
    require(isinstance(public, dict) and paid_and_canonical <= public.keys() <= paid_and_canonical | allow_extra
            and all(type(value) is int and value > 0 for value in public.values())
            and len(set(public.values())) == len(public) and public[UAE] == CANONICAL_PAGE_ID
            and (INDIA not in public or public[INDIA] == INDIA_PAGE_ID)
            and all(public[path] not in PROTECTED_PAGE_IDS for path in public.keys() - {UAE, INDIA})
            and receipt["held_routes"] == sorted(LOCALES.keys() - public.keys()),
            "Hosted public and held routes do not match the selected native scope")
    native_observed = _native_readback_time(receipt["native_capture_utc"])
    web_observed = _native_readback_time(receipt["web_capture_utc"])
    require(earliest <= native_observed <= web_observed <= latest,
            "Hosted native and public observations are outside the review window or out of sequence")
    return public, native_observed, web_observed


def _replay_route_receipt(documents, pins, receipt, web_observed, release):
    inventory_name, capture_name, review_name, archive_name = HOSTED_ROUTE_ORIGINAL_DOCUMENTS
    inventory, capture, review = (_document(documents, pins, name)
                                  for name in (inventory_name, capture_name, review_name))
    archive = _document(documents, pins, archive_name, value_type=bytes)
    draft_inputs = {name: _document(documents, pins, name) for name in HOSTED_ROUTE_DRAFT_DOCUMENTS
                    if name in documents or name in pins}
    names = (*HOSTED_ROUTE_ORIGINAL_DOCUMENTS, *draft_inputs)
    require(len({pins[name] for name in names}) == len(names), "Hosted route sources must be distinct")
    version, assets = hosted_routes.read_release_assets(archive, release.forward_sha256)
    require(version == release.forward_version, "Hosted route archive version must match the forward release")

    batch_name, scope_name = HOSTED_ROUTE_DRAFT_DOCUMENTS
    replayed = hosted_routes.verify(
        inventory, draft_inputs.get(batch_name), capture, review, version, assets, release.forward_sha256,
        draft_scope=draft_inputs.get(scope_name), draft_scope_sha256=pins.get(scope_name), now=web_observed,
    )
    require(replayed == receipt, "Hosted route receipt differs from the verified original evidence")


def _website_only_evidence(documents, pins, website_only, public, selected, scope, release, earliest, latest):
    data = _document(documents, pins, WEBSITE_ONLY_DOCUMENT)
    _, _, review_name, _ = HOSTED_ROUTE_ORIGINAL_DOCUMENTS
    _observation(data, {
        "schema", "site_origin", "scope_sha256", "forward_archive_sha256", "hosted_route_receipt_sha256",
        "hosted_route_review_sha256", "routes", "country_advertising_bindings",
    }, WEBSITE_ONLY_PROVENANCE, earliest, latest)
    require(data["schema"] == WEBSITE_ONLY_SCHEMA and data["site_origin"] == SITE
            and data["scope_sha256"] == scope and data["forward_archive_sha256"] == release.forward_sha256
            and data["hosted_route_receipt_sha256"] == pins["hosted_route_receipt"]
            and data["hosted_route_review_sha256"] == pins[review_name]
            and _same_ids(data["routes"], website_only),
            "Website-only readback must identify the exact reviewed and published country pages")
    # These aliases get their own Ads binding and cannot enable Analytics in this archive.
    bindings = {path: public[path] for path in selected.keys() & regional_measurement_documents(release).keys()}
    require(_same_ids(data["country_advertising_bindings"], bindings),
            "Native country advertising bindings must match the selected paid aliases exactly")
    return data["observed_at_utc"]


def _delivery(delivery, selected, public, *, release, scope_sha256, route_receipt_sha256, cutover_at,
              cutover_observed, latest):
    phone = release in STRICT_RELEASES
    schema = PHONE_DELIVERY_SCHEMA if phone else DELIVERY_SCHEMA
    checked_at = _observation(delivery, {
        "schema", "scope_sha256", "hosted_route_receipt_sha256", "mode", "destination_before_sha256",
        "destination_after_sha256", "additional_submissions", "additional_conversions", "receipt", "destinations",
    }, "AUTHENTICATED_CANDIDATE_DELIVERY_READBACK", cutover_observed, latest)
    require(delivery["schema"] == schema and delivery["scope_sha256"] == scope_sha256
            and delivery["hosted_route_receipt_sha256"] == route_receipt_sha256
            and delivery["mode"] == "EXISTING_GENUINE_RECEIPT"
            and delivery["source_evidence_sha256"] != EXCLUDED_TEST_SHA256
            and digest(delivery["destination_before_sha256"])
            and delivery["destination_before_sha256"] == delivery["destination_after_sha256"]
            and all(type(delivery[key]) is int and delivery[key] == 0
                    for key in ("additional_submissions", "additional_conversions")), DELIVERY_HOLD)

    receipt = delivery["receipt"]
    receipt_observed = _observation(receipt, {
        "route_path", "page_id", "archive_sha256", "accepted_at_utc", "record_kind", "replayed",
        "lead_id_sha256", "transaction_id_sha256",
    }, "VERIFIED_SIGNED_INTAKE_RECEIPT", cutover_at, checked_at)
    accepted_at = _utc(receipt["accepted_at_utc"])
    path = receipt["route_path"]
    require(cutover_at < accepted_at <= receipt_observed and accepted_at < checked_at
            and isinstance(path, str) and path in selected and type(receipt["page_id"]) is int
            and receipt["page_id"] == public[path] and receipt["archive_sha256"] == release.forward_sha256
            and receipt["record_kind"] == "GENUINE_ENQUIRY" and receipt["replayed"] is False
            and digest(receipt["lead_id_sha256"]) and digest(receipt["transaction_id_sha256"])
            and receipt["source_evidence_sha256"] != EXCLUDED_TEST_SHA256
            and receipt["transaction_id_sha256"] != EXCLUDED_TEST_TRANSACTION_SHA256, DELIVERY_HOLD)

    destinations = _fields(delivery["destinations"], DELIVERY_SOURCES.keys(), "candidate delivery destinations")
    identity_fields = {"lead_id_sha256"}
    if phone:
        identity_fields.add("transaction_id_sha256")
    sources = {receipt["source_evidence_sha256"]}
    for name, provenance in DELIVERY_SOURCES.items():
        observation = destinations[name]
        _observation(observation, {"matches"}, provenance, accepted_at, checked_at)
        matches = observation["matches"]
        require(type(matches) is list and len(matches) == 1, DELIVERY_HOLD)
        match = _fields(matches[0], identity_fields | {"target_record_sha256"}, "delivery record")
        require(all(match[key] == receipt[key] for key in identity_fields) and digest(match["target_record_sha256"])
                and observation["source_evidence_sha256"] not in sources, DELIVERY_HOLD)
        sources.add(observation["source_evidence_sha256"])
    return checked_at


def _privacy_url(value):
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    try:
        parts = urlsplit(value)
        return bool(re.fullmatch(r"/(?:[a-z0-9][a-z0-9-]*/)+", parts.path)) and value == SITE + parts.path
    except ValueError:
        return False


def _published_privacy(documents, pins, public, scope, earliest, latest, release):
    approval = _document(documents, pins, "approved_privacy")
    data = _document(documents, pins, "published_privacy")
    common_fields = {"schema", "site_origin", "scope_sha256", "forward_archive_sha256"}
    successor = release == WITHDRAWAL_REVIEW_RELEASE
    native_fields = {"native_notice_readbacks"} if successor else set()
    approval_schema = WITHDRAWAL_PRIVACY_APPROVAL if successor else APPROVED_PRIVACY_SCHEMA
    public_schema = WITHDRAWAL_PRIVACY_SCHEMA if successor else PRIVACY_SCHEMA
    _fields(approval, common_fields | {"routes"}, "approved privacy review")
    checked_at = _observation(data, common_fields | {"hosted_route_receipt_sha256", "approved_privacy_sha256",
                                                    "view", "form_responses", "notice_responses"} | native_fields,
                              "AUTHENTICATED_WORDPRESS_AND_PUBLIC_DISCLOSURE_READBACK", earliest, latest)
    require(approval["schema"] == approval_schema and data["schema"] == public_schema
            and data["approved_privacy_sha256"] == pins["approved_privacy"]
            and data["hosted_route_receipt_sha256"] == pins["hosted_route_receipt"]
            and all(row["site_origin"] == SITE and row["scope_sha256"] == scope
                    and row["forward_archive_sha256"] == release.forward_sha256 for row in (approval, data)),
            "Published privacy evidence must match its separately reviewed approval and hosted scope")
    require(data["view"] == VIEW and all(type(data["view"][key]) is type(value) for key, value in VIEW.items()),
            "Direct anonymous GET observations without form submissions or vendor requests are required")
    approved_routes = _fields(approval["routes"], public.keys(), "approved privacy route scope")
    forms = _fields(data["form_responses"], public.keys(), "public form response scope")
    notices = set()
    localized_urls = {}
    notice_ids = set(public.values()) | PROTECTED_PAGE_IDS | {26761}
    for path, route in approved_routes.items():
        if successor and path in LOCALIZED_PRIVACY_ROUTES:
            require(isinstance(route, dict) and type(route.get("page_id")) is int and route["page_id"] == public[path]
                    and _privacy_url(route.get("privacy_url")) and type(route.get("notice_page_id")) is int
                    and route["notice_page_id"] > 0 and route["notice_page_id"] not in notice_ids,
                    "Expected a distinct approved localized notice ID and the exact form page")
            notice_ids.add(route["notice_page_id"])
            localized_urls[path] = route["privacy_url"]
            continue
        _fields(route, ROUTE_PRIVACY_FIELDS, "approved privacy route")
        require(type(route["page_id"]) is int and route["page_id"] == public[path]
                and route["locale"] == LOCALES[path] and _privacy_url(route["privacy_url"])
                and (path != UAE and not successor or route["privacy_url"] == CANONICAL_PRIVACY_URL)
                and (not successor or route["fragment_locale"] == "en")
                and isinstance(route["fragment_locale"], str) and digest(route["fragment_sha256"])
                and type(route["preference_validity_days"]) is int and route["preference_validity_days"] == 180
                and all(route[key] is True for key in APPROVED_PRIVACY_DISCLOSURES),
                "Approved privacy wording and notice identity are required for each exact hosted route")
        notices.add((route["privacy_url"], route["fragment_locale"], route["fragment_sha256"]))
        verify_form_link(forms[path], SITE + path, route["locale"], route["privacy_url"])
    responses = _fields(data["notice_responses"], {url for url, _, _ in notices} | set(localized_urls.values()),
                        "public notice response scope")
    if successor:
        native_notices = _fields(data["native_notice_readbacks"], set(localized_urls.values()), "native notice readback scope")
        for path, url in localized_urls.items():
            verify_localized_privacy(path, approved_routes[path], forms[path], responses[url], native_notices[url])
    for url, locale, fragment_sha256 in sorted(notices):
        verify_notice(responses[url], url, locale, fragment_sha256)
    return checked_at


def _installed_preimage(cutover, earliest, cutover_at):
    preimage = cutover["installed_preimage"]
    observed = _observation(preimage, {
        "site_origin", "plugin_path", "active_version", "export_sha256", "matching_receipt",
    }, PREIMAGE_PROVENANCE, earliest, cutover_at)
    receipt = _fields(preimage["matching_receipt"], {
        "status", "export_sha256", "rollback_sha256", "matched_members",
        "authenticated_host_origin_verified_here", "production_change_authorized",
    }, "installed preimage comparison")
    require(observed < cutover_at and preimage["site_origin"] == SITE
            and preimage["plugin_path"] == PREIMAGE_PLUGIN_PATH and preimage["active_version"] == PREIMAGE_VERSION
            and digest(preimage["export_sha256"]) and receipt["export_sha256"] == preimage["export_sha256"]
            and preimage["source_evidence_sha256"] not in {preimage["export_sha256"], cutover["source_evidence_sha256"]}
            and receipt["status"] == "MATCHED_RETAINED_ROLLBACK_MEMBERS"
            and receipt["rollback_sha256"] == PREIMAGE_SHA256
            and type(receipt["matched_members"]) is int and receipt["matched_members"] == PREIMAGE_MEMBER_COUNT
            and receipt["authenticated_host_origin_verified_here"] is False
            and receipt["production_change_authorized"] is False,
            "A fresh authenticated installed preimage must match the exact retained predecessor before cutover")
    return preimage["observed_at_utc"]


def verify_hosted_evidence(documents, pins, ads, *, not_before, now, release=R7_RELEASE, require_original=False,
                           diagnostics_only=False):
    """Bind authenticated cutover, current delivery and public disclosures to reconciled routes."""
    earliest, latest = _bounds(not_before, now)
    selected = _selected_routes(ads)
    receipt = _document(documents, pins, "hosted_route_receipt")
    cutover = _document(documents, pins, "hosted_cutover")
    if not diagnostics_only:
        delivery = _document(documents, pins, "candidate_delivery")
    receipt_sha256 = pins["hosted_route_receipt"]
    public, native_observed, web_observed = _check_existing_route_receipt(
        receipt, selected, earliest, latest, release, allow_website_only=True,
    )
    website_only = {path: public[path] for path in public.keys() - selected.keys() - {UAE}}
    require(website_only or (WEBSITE_ONLY_DOCUMENT not in documents and WEBSITE_ONLY_DOCUMENT not in pins),
            "Website-only evidence is outside the current published scope")
    if require_original or website_only:
        _replay_route_receipt(documents, pins, receipt, web_observed, release)
    cutover_observed = _observation(cutover, {
        "schema", "site_origin", "scope_sha256", "hosted_route_receipt_sha256", "installed_version",
        "installed_archive_sha256", "cutover_at_utc", "cache_opcache_verified", "receipt_lock_verified", "rollback",
        "candidate_delivery_sha256", "installed_preimage",
    }, "AUTHENTICATED_HOST_AND_WORDPRESS_CUTOVER", earliest, native_observed)
    cutover_at = _utc(cutover["cutover_at_utc"])
    require(cutover["schema"] == CUTOVER_SCHEMA and cutover["site_origin"] == SITE
            and cutover["scope_sha256"] == ads["scope_sha256"]
            and cutover["hosted_route_receipt_sha256"] == receipt_sha256
            and (diagnostics_only or cutover["candidate_delivery_sha256"] == pins["candidate_delivery"])
            and earliest <= cutover_at <= cutover_observed
            and cutover["installed_version"] == release.forward_version
            and cutover["installed_archive_sha256"] == release.forward_sha256
            and cutover["cache_opcache_verified"] is True and cutover["receipt_lock_verified"] is True,
            "Authenticated cutover, current cache and receipt lock must match the exact installed forward archive")
    preimage_observed = _installed_preimage(cutover, earliest, cutover_at)
    rollback = _fields(cutover["rollback"], {"version", "archive_sha256", "public_routes"}, "rollback scope")
    require(rollback["version"] == release.recovery_version and rollback["archive_sha256"] == release.recovery_sha256
            and _same_ids(rollback["public_routes"], public), "Direct recovery archive or native rollback scope differs")
    if diagnostics_only:
        pin = cutover["candidate_delivery_sha256"]
        require(pin is None or digest(pin), "An optional candidate delivery reference must be a SHA-256")
    else:
        delivery_observed = _delivery(
            delivery, selected, public, release=release, scope_sha256=ads["scope_sha256"], route_receipt_sha256=receipt_sha256,
            cutover_at=cutover_at, cutover_observed=cutover_observed, latest=latest,
        )
    privacy_observed = _published_privacy(documents, pins, public, ads["scope_sha256"], web_observed, latest, release)
    result = {
        "status": HOSTED_DIAGNOSTIC_STATUS,
        "public_routes": dict(public),
        "forward_archive_sha256": release.forward_sha256,
        "recovery_archive_sha256": release.recovery_sha256,
        "installed_preimage_version": PREIMAGE_VERSION,
        "installed_preimage_observed_at_utc": preimage_observed,
        "route_observed_at_utc": web_observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cutover_observed_at_utc": cutover["observed_at_utc"],
        "privacy_observed_at_utc": privacy_observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if website_only:
        result["website_only_routes"] = website_only
        result["website_only_observed_at_utc"] = _website_only_evidence(
            documents, pins, website_only, public, selected, ads["scope_sha256"], release, privacy_observed, latest,
        )
        result["website_only_evidence_sha256"] = pins[WEBSITE_ONLY_DOCUMENT]
    if diagnostics_only:
        return result
    return {**result, "status": "HOSTED_EVIDENCE_MATCHED",
            "delivery_observed_at_utc": delivery_observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "delivery_mode": delivery["mode"]}


def _gtm_publication(documents, pins, earliest, latest):
    export_name, observation_name, capture_name = GTM_PUBLICATION_DOCUMENTS
    export, observation, capture = (_document(documents, pins, name) for name in GTM_PUBLICATION_DOCUMENTS)
    require(pins[capture_name] == GTM_CAPTURE_SHA256, "The original owned GTM capture is required")
    result = verify_publication_documents(export, pins[export_name], observation, capture)
    require(earliest <= _utc(result["observed_at_utc"]) <= latest,
            "Live GTM Versions readback is outside the hosted cutover window")
    return {
        "live_version_id": result["live_version_id"],
        "observed_at_utc": result["observed_at_utc"],
        "live_export_sha256": result["live_export_sha256"],
        "live_observation_sha256": pins[observation_name],
        "original_capture_sha256": pins[capture_name],
    }


def _provider_configuration(documents, pins, ads, hosted, path, earliest, latest, release, gtm_publication):
    page_id = hosted["public_routes"][path]
    wp_fields = {"url", "page_id", "archive_sha256", "advertising_enabled"}
    policy_version = None
    if path == INDIA:
        names = INDIA_MEASUREMENT_DOCUMENTS
        subject, market = "India English", "India English"
    elif path in (regional_documents := regional_measurement_documents(release)):
        _, policy_version = regional_advertising_policy(path, release)
        names = regional_documents[path]
        subject = market = LOCALES[path]
        wp_fields.add("country_notice_version")
    else:
        names = MEASUREMENT_DOCUMENTS[1:]
        subject, market = "Canonical", "UAE"
    extra = {}
    if path != UAE:
        extra["route_path"] = path
        for field, (ads_field, name) in ROUTE_RECEIPT_ADS_BINDINGS.items():
            require(digest(pins.get(name)) and ads.get(ads_field) == pins[name],
                    f"Expected the pinned {subject} Ads scope and destination readback")
            extra[field] = pins[name]
    if policy_version is not None:
        extra["hosted_route_receipt_sha256"] = pins["hosted_route_receipt"]
    configuration_name, receipt_name = names
    configuration = _document(documents, pins, configuration_name)
    result = _document(documents, pins, receipt_name)
    _fields(result, PROVIDER_RECEIPT_FIELDS | extra.keys(), f"{subject.lower()} provider-configuration receipt")
    require(result["status"] == "HOLD" and result["configuration_evidence_matched"] is True
            and result["configuration_sha256"] == pins[configuration_name]
            and result["reason"] == "Genuine paid receipt evidence is unavailable"
            and all(result[key] is False for key in ("paid_attribution_evidence_matched",
                    "provider_independently_checked", "launch_ready", "activation_authorized")),
            "Expected the existing matched configuration receipt without postlaunch paid evidence")
    require(all(result[key] == value for key, value in extra.items()),
            f"{subject} provider configuration receipt differs from the exact Ads scope or destination readback")
    _fields(configuration, {"schema", "wordpress", "ads", "gtm"}, f"{subject.lower()} provider configuration")
    require(configuration["schema"] == CONFIG_SCHEMA, f"{subject} provider configuration schema differs")
    wp, ads_config, gtm = (configuration[key] for key in ("wordpress", "ads", "gtm"))
    wp_at = _observation(wp, wp_fields, "AUTHENTICATED_HOST_AND_WORDPRESS_READBACK", earliest, latest)
    ads_fields = {"account", "action_id", "optimization", "count", "fallback_aed", "duplicate_ga4_import",
                  "destination_sha256", "auto_tagging", "website_source", "account_level_goal"}
    ads_at = _observation(ads_config, ads_fields, "AUTHENTICATED_GOOGLE_ADS_CONFIGURATION", earliest, latest)
    gtm_at = _observation(gtm, set(), "AUTHENTICATED_GTM_VERSIONS_READBACK", earliest, latest)
    if gtm_publication is not None:
        require(gtm["source_evidence_sha256"] == gtm_publication["live_observation_sha256"]
                and gtm["observed_at_utc"] == gtm_publication["observed_at_utc"],
                f"{subject} provider configuration must use the same verified live GTM observation")
    require(len({row["source_evidence_sha256"] for row in (wp, ads_config, gtm)}) == 3,
            f"{subject} provider sources must identify distinct evidence")
    require(wp["url"] == SITE + path and type(wp["page_id"]) is int and wp["page_id"] == page_id
            and wp["archive_sha256"] == release.forward_sha256 and wp["advertising_enabled"] is True,
            f"{subject} provider configuration differs from the exact hosted {market} page or archive")
    if policy_version is not None:
        require(wp["country_notice_version"] == policy_version,
                f"{subject} WordPress advertising policy differs from the exact forward archive")
    plan, _ = read_plan()
    policy = plan["accepted_conversion_policy"]
    require(ads_config["account"] == ads.get("account_id") == plan["account_id"]
            and ads_config["action_id"] == policy["action_id"] and ads_config["optimization"] == policy["optimization"]
            and ads_config["count"] == policy["count"] and type(ads_config["fallback_aed"]) is int
            and ads_config["fallback_aed"] == policy["fallback_value_aed"]
            and ads_config["duplicate_ga4_import"] is False and ads_config["account_level_goal"] is False
            and ads_config["auto_tagging"] is True and ads_config["website_source"] is True
            and ads_config["destination_sha256"] == DESTINATION_SHA256,
            f"{subject} native Ads action, configuration or destination differs")
    return {
        "configuration_sha256": pins[configuration_name],
        "configuration_receipt_sha256": pins[receipt_name],
        "observed_at_utc": max(wp_at, ads_at, gtm_at).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _verify_granted_ads_transport(row, path, page_id, configuration, earliest, latest):
    _observation(row, GRANTED_ADS_FIELDS, GRANTED_ADS_PROVENANCE, earliest, latest)
    require(row["landing_url"] == SITE + path and type(row["page_id"]) is int and row["page_id"] == page_id
            and row["configuration_sha256"] == configuration.get("configuration_sha256"),
            "Granted Google Ads transport must match the reviewed page and its provider configuration")
    require(row["consent"] == ADS_ONLY_CONSENT and row["sandbox"] == "allow-scripts"
            and row["network_overrides_disabled"] is True and row["browser_cache_bypassed"] is True
            and row["reviewed_tag_ids_matched"] is True and row["runtime_active"] is True
            and digest(row["runtime_csp_sha256"])
            and all(type(row[key]) is int and row[key] == 0 for key in GRANTED_ADS_COUNTERS),
            "Expected a clean consented Ads transport observation without overrides or conversions")
    scripts = _fields(row["scripts"], ADS_SCRIPT_PATHS.keys(), "granted Google scripts")
    for label, path in ADS_SCRIPT_PATHS.items():
        script = scripts[label]
        require(script == {"origin": ADS_SCRIPT_ORIGIN, "path": path, "http_status": 200,
                           "response_source": "NETWORK"} and type(script["http_status"]) is int,
                "The exact GTM bootstrap and Ads tag must both load over the network")
    return row["source_evidence_sha256"]


def verify_measurement_evidence(documents, pins, ads, hosted, *, not_before, now, release=R7_RELEASE, fixture=False,
                                require_native_gtm=False, diagnostics_only=False, require_original_transport=False):
    """Check deployed privacy without sending conversions and match supported prelaunch configuration."""
    earliest, latest = _bounds(not_before, now)
    selected = _selected_routes(ads)
    hosted_status = HOSTED_DIAGNOSTIC_STATUS if diagnostics_only else "HOSTED_EVIDENCE_MATCHED"
    require(isinstance(hosted, dict) and hosted.get("status") == hosted_status
            and hosted.get("forward_archive_sha256") == release.forward_sha256
            and hosted.get("recovery_archive_sha256") == release.recovery_sha256
            and isinstance(hosted.get("public_routes"), dict),
            "Current matched hosted evidence is required before checking provider configuration")
    public = hosted["public_routes"]
    website_only = hosted.get("website_only_routes", {})
    require(isinstance(website_only, dict) and not website_only.keys() & selected.keys()
            and (not website_only or (release == WITHDRAWAL_REVIEW_RELEASE and website_only.keys() <= WEBSITE_ONLY_PATHS))
            and public.keys() == selected.keys() | website_only.keys() | {UAE}
            and all(public[path] == page_id for path, page_id in website_only.items()),
            "Current matched hosted evidence is required before checking provider configuration")
    _document(documents, pins, "hosted_route_receipt")
    _document(documents, pins, "published_privacy")
    checks = _document(documents, pins, "hosted_measurement_checks")
    if UAE in selected:
        _document(documents, pins, "provider_configuration")
    fields = {
        "schema", "site_origin", "account_id", "scope_sha256", "forward_archive_sha256", "hosted_route_receipt_sha256",
        "published_privacy_sha256", "provider_configuration_sha256", "ads_paused", "routes",
    }
    if INDIA in selected:
        _document(documents, pins, "india_provider_configuration")
        fields.add("india_provider_configuration_sha256")
        page_id = hosted["public_routes"][INDIA]
        require(type(page_id) is int and page_id == INDIA_PAGE_ID,
                "Expected the exact hosted India English page binding")
    privacy_at = max(earliest, _utc(hosted.get("privacy_observed_at_utc")))
    if website_only:
        site_only_readback = _document(documents, pins, WEBSITE_ONLY_DOCUMENT)
        require(hosted.get("website_only_evidence_sha256") == pins[WEBSITE_ONLY_DOCUMENT]
                and hosted.get("website_only_observed_at_utc") == site_only_readback.get("observed_at_utc")
                and _same_ids(site_only_readback.get("routes"), website_only),
                "Current measurement checks must use the verified website-only readback")
        privacy_at = max(privacy_at, _utc(site_only_readback["observed_at_utc"]))
    observed = _observation(checks, fields, "INDEPENDENT_HOSTED_BROWSER_MEASUREMENT_READBACK", privacy_at, latest)
    require(checks["schema"] == MEASUREMENT_SCHEMA and checks["site_origin"] == SITE
            and checks["account_id"] == ads.get("account_id") and checks["scope_sha256"] == ads["scope_sha256"]
            and checks["forward_archive_sha256"] == release.forward_sha256
            and checks["hosted_route_receipt_sha256"] == pins["hosted_route_receipt"]
            and checks["published_privacy_sha256"] == pins["published_privacy"] and checks["ads_paused"] is True
            and checks["provider_configuration_sha256"] == (pins["provider_configuration"] if UAE in selected else None)
            and (INDIA not in selected or checks["india_provider_configuration_sha256"] == pins["india_provider_configuration"]),
            "Hosted consent and privacy observations must match the selected paused scope")
    _fields(checks["routes"], selected.keys() | website_only.keys(), "measurement route scope")
    for path, row in checks["routes"].items():
        site_only_fields = WEBSITE_ONLY_COUNTERS if path in website_only else set()
        _fields(row, {"page_id", "granted_ads_transport"} | NO_EVENT_COUNTERS | BROWSER_CHECKS | site_only_fields,
                "hosted measurement observation")
        applicable = BROWSER_CHECKS
        notice = LOCALIZED_PRIVACY_ROUTES.get(path)
        if path in website_only or (release == WITHDRAWAL_REVIEW_RELEASE and notice and notice.variant == "INTAKE_ONLY"):
            require(row["withdrawal_retired_runtime"] is False, "An intake-only route has no Ads runtime to retire")
            applicable = BROWSER_CHECKS - {"withdrawal_retired_runtime"}
        if path in website_only:
            require(row["granted_ads_transport"] is None, "A website-only route cannot have granted Ads transport")
        require(type(row["page_id"]) is int and row["page_id"] == public[path]
                and all(type(row[key]) is int and row[key] == 0 for key in NO_EVENT_COUNTERS | site_only_fields)
                and all(row[key] is True for key in applicable),
                "Hosted default denial, withdrawal and privacy require observed no-conversion evidence on every checked route")
    configured = {}
    cutover_at = max(earliest, _utc(hosted.get("cutover_observed_at_utc")))
    gtm_publication = None
    supported_routes = (UAE, INDIA)
    if release in STRICT_RELEASES:
        supported_routes += tuple(regional_measurement_documents(release))
    if not fixture and (release in STRICT_RELEASES or require_native_gtm):
        gtm_publication = _gtm_publication(documents, pins, cutover_at, observed)
    for path in supported_routes:
        if path in selected:
            configured[path] = _provider_configuration(
                documents, pins, ads, hosted, path, cutover_at, latest, release, gtm_publication,
            )
    evidence_digests = {checks["source_evidence_sha256"]}
    replayed_grants = {}
    for path in selected:
        row = checks["routes"][path]
        configuration = configured.get(path, {})
        if release == WITHDRAWAL_REVIEW_RELEASE and not configuration:
            require(row["granted_ads_transport"] is None, "Unsupported successor route must remain held")
            continue
        configured_at = _utc(configuration["observed_at_utc"]) if configuration else privacy_at
        earliest_grant = max(privacy_at, configured_at)
        transport = row["granted_ads_transport"]
        capture_digest = _verify_granted_ads_transport(
            transport, path, row["page_id"], configuration, earliest_grant, observed,
        )
        require(capture_digest not in evidence_digests,
                "Each route needs its own granted Google Ads network evidence")
        evidence_digests.add(capture_digest)
        if require_original_transport and configuration:
            replayed_grants[path] = verify_original_grant(
                documents, pins, path, transport, earliest=earliest_grant, release=release,
                regional_documents=regional_measurement_documents(release).get(path),
            )
    holds = sorted(selected.keys() - configured.keys())
    result = {
        "status": "HOSTED_MEASUREMENT_CONFIG_HOLD" if holds else "PRELAUNCH_CONFIGURATION_MATCHED",
        "hosted_checks_observed_at_utc": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "configured_routes": configured,
        "provider_binding_holds": holds,
        "genuine_paid_attribution_status": "SEPARATE_POSTLAUNCH",
    }
    if gtm_publication is not None:
        result["native_gtm_publication"] = gtm_publication
    if require_original_transport:
        result["replayed_grant_har_sha256_by_route"] = replayed_grants
    return result
