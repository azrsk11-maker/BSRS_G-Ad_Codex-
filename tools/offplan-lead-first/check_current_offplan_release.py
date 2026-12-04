"""Join reviewed release evidence for the current off-plan Search scope."""

from argparse import ArgumentParser
from datetime import datetime, time, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sys

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, read_plan
from check_hosted_native_routes import INDIA, SITE, UAE
from check_offplan_activation_scope import MATCHED as ADS_SCOPE_MATCHED, verify as verify_activation_scope
from check_offplan_ad_destinations import DUBAI, verify as verify_ad_destinations
from check_offplan_url_options import SCHEMA_V2 as URL_OPTIONS_V2, verify as verify_url_options
from check_staffed_schedules import DAYS
from official_ads_schedule_inventory import verify as verify_native_schedule
from release_review_ads import (
    ADS_DOCUMENTS, PAUSED_SCHEDULE_SEARCH, SERVING_CAMPAIGN_DETAILS_DOCUMENT, STAGED_CHILDREN_DOCUMENT,
    check_budget_assignments, latest_campaign_detail_time, planned_scope, read_time as read_ads_time,
    verify_ads_evidence, verify_serving_campaign_details,
)
from release_review_assets import (
    DOCUMENT as INHERITED_ASSETS_DOCUMENT, SERVING_DOCUMENT as SERVING_INHERITED_ASSETS_DOCUMENT,
    verify_inherited_assets,
)
from release_review_authority import AUTHORITY_DOCUMENTS, check_ads_review, verify_authority_evidence
from release_review_keyword_state import verify_keyword_state
from release_review_automation import (
    DOCUMENT as AUTOMATION_DOCUMENT, MANAGER_LINK_SEARCH, SUBSCRIPTION_SEARCH, verify_automation,
)
from release_review_budget_search import PAUSED_BUDGET_SEARCH, SERVING_BUDGET_SEARCH, verify_budget_search
from release_review_common import (
    FORWARD_SHA256, FORWARD_VERSION, JOINED_RETRY_PROFILE, JOINED_RETRY_RELEASE, MAX_HAR_BYTES,
    PHONE_RELEASE, R7_RELEASE, RECOVERY_SHA256, RECOVERY_VERSION,
    STRICT_RELEASES, WITHDRAWAL_REVIEW_RELEASE,
)
from release_review_conversion_goals import DOCUMENT as CONVERSION_GOAL_DOCUMENT, verify_conversion_goals
from release_review_discovery import DISCOVERY_DOCUMENT, verify_discovery_evidence
from release_review_ga4_imports import DOCUMENT as GA4_IMPORT_DOCUMENT, verify_ga4_imports
from release_review_granted_transport import GRANT_DOCUMENTS, GRANT_HAR_DOCUMENTS, grant_documents
from release_review_hosted import (
    CANONICAL_PAGE_ID, EXCLUDED_TEST_TRANSACTION_SHA256, GERMAN_MEASUREMENT_DOCUMENTS, GTM_PUBLICATION_DOCUMENTS,
    HOSTED_DOCUMENTS, HOSTED_ROUTE_DRAFT_DOCUMENTS, HOSTED_ROUTE_ORIGINAL_DOCUMENTS,
    INDIA_MEASUREMENT_DOCUMENTS, INDIA_PAGE_ID, MAX_GTM_JSON_BYTES, MEASUREMENT_DOCUMENTS,
    PREIMAGE_MEMBER_COUNT, PREIMAGE_SHA256, PREIMAGE_VERSION,
    REGIONAL_MEASUREMENT_DOCUMENTS, WEBSITE_ONLY_DOCUMENT,
    regional_measurement_documents, verify_hosted_evidence, verify_measurement_evidence,
)
from release_review_negatives import DOCUMENT as NEGATIVE_INVENTORY_DOCUMENT, verify_effective_negatives
from release_review_provider_health import NATIVE_HEALTH_DOCUMENTS, PROVIDER_HEALTH_DOCUMENT, verify_provider_health

sys.path.insert(0, str(Path(__file__).with_name("measurement-release")))
try:
    from check_provider_receipt import verify_paid
finally:
    sys.path.pop(0)


REVIEW_SCHEMA = "bsre.offplan.current-release-review.v1"
REPORT_SCHEMA = "bsre.offplan.current-release-report.v1"
PHONE_REVIEW_SCHEMA = "bsre.offplan.current-release-review.v2"
PHONE_REPORT_SCHEMA = "bsre.offplan.current-release-report.v2"
PHONE_PROFILE = "phone-pattern"
WITHDRAWAL_REVIEW_SCHEMA = "bsre.offplan.current-release-review.v3"
WITHDRAWAL_REPORT_SCHEMA = "bsre.offplan.current-release-report.v3"
WITHDRAWAL_PROFILE = "german-withdrawal"
JOINED_RETRY_REVIEW_SCHEMA = "bsre.offplan.current-release-review.v4"
JOINED_RETRY_REPORT_SCHEMA = "bsre.offplan.current-release-report.v4"
SUCCESSOR_PROFILES = {
    PHONE_REVIEW_SCHEMA: (PHONE_PROFILE, PHONE_REPORT_SCHEMA, PHONE_RELEASE),
    WITHDRAWAL_REVIEW_SCHEMA: (WITHDRAWAL_PROFILE, WITHDRAWAL_REPORT_SCHEMA, WITHDRAWAL_REVIEW_RELEASE),
    JOINED_RETRY_REVIEW_SCHEMA: (JOINED_RETRY_PROFILE, JOINED_RETRY_REPORT_SCHEMA, JOINED_RETRY_RELEASE),
}
R7_SHA256 = "26fcfdfd55b2a675a3a569a2ba2a60c02a825ee5f35e7fd374d1934481d90807"
PHONE_PREFLIGHT_SHA256 = "83a6800f3193e8c5fa4ebb5eb249e580591640325c0d8a423346e09c9a869aa2"
WITHDRAWAL_PREFLIGHT_SHA256 = "3c8b636e06cf7ee6705dc0abe6a525fb8d631f198f4e16e39cbd9bc2821eff55"
JOINED_RETRY_PREFLIGHT_SHA256 = "66771e5266b27b54cbfdce5a7385d475eba6e535a3c6bd8be2a8730cfaa6c9f1"
PHONE_TECHNICAL_EVIDENCE = {
    "archive_replay", "forward_native", "recovery_native", "scoped_recovery", "first_upgrade_restore",
    "excluded_test",
}
WITHDRAWAL_TECHNICAL_EVIDENCE = PHONE_TECHNICAL_EVIDENCE | {
    "forward_chrome_withdrawal", "recovery_chrome_withdrawal", "chrome_peer_invalidation",
}
JOINED_RETRY_TECHNICAL_EVIDENCE = {
    "archive_manifest", "joined_readback", "inverse_readback", "enrolled_delivery",
    "browser_transaction_replay", "retained_installed_preimage", "excluded_test",
}
TECHNICAL_DOCUMENT = "technical_preflight"
POSTLAUNCH_DOCUMENTS = ("ads_serving", "ads_serving_destinations", "provider_paid_receipt", "provider_paid_evidence")
INDIA_POSTLAUNCH_DOCUMENTS = POSTLAUNCH_DOCUMENTS[:2] + ("india_provider_paid_receipt", "india_provider_paid_evidence")
SERVING_SCOPE_DOCUMENTS = ("ads_serving_account_settings", "ads_serving_ad_groups")
SERVING_AD_CAPTURES = ("ads_staged_ad_capture", "ads_serving_ad_capture")
SERVING_BUDGET_DOCUMENT = "ads_serving_budget_assignments"
SERVING_SCHEDULE_SEARCH = "ads_serving_schedule_search"
KEYWORD_URL_DOCUMENTS = ("ads_url_options_capture", "ads_keyword_review")
KEYWORD_STATE_DOCUMENTS = ("ads_keyword_enablement", "ads_staged_keywords", STAGED_CHILDREN_DOCUMENT)
SERVING_KEYWORD_DOCUMENT = "ads_serving_keywords"
FIXTURE_GTM_VERSION = "2"
PENDING_PROVIDER_ATTRIBUTION = "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION"
DOCUMENTS = (
    {TECHNICAL_DOCUMENT, PROVIDER_HEALTH_DOCUMENT, DISCOVERY_DOCUMENT, WEBSITE_ONLY_DOCUMENT, *NATIVE_HEALTH_DOCUMENTS} |
    set(ADS_DOCUMENTS) | set(HOSTED_DOCUMENTS) | set(HOSTED_ROUTE_ORIGINAL_DOCUMENTS) | set(HOSTED_ROUTE_DRAFT_DOCUMENTS) |
    set(MEASUREMENT_DOCUMENTS) | set(INDIA_MEASUREMENT_DOCUMENTS) | set(GERMAN_MEASUREMENT_DOCUMENTS) |
    {name for route_documents in REGIONAL_MEASUREMENT_DOCUMENTS.values() for name in route_documents} |
    set(AUTHORITY_DOCUMENTS) | GRANT_DOCUMENTS |
    set(POSTLAUNCH_DOCUMENTS) | set(INDIA_POSTLAUNCH_DOCUMENTS) | set(SERVING_SCOPE_DOCUMENTS) |
    set(SERVING_AD_CAPTURES) |
    set(KEYWORD_URL_DOCUMENTS) | set(KEYWORD_STATE_DOCUMENTS) | {SERVING_KEYWORD_DOCUMENT} |
    {STAGED_CHILDREN_DOCUMENT, SERVING_BUDGET_DOCUMENT, PAUSED_BUDGET_SEARCH, SERVING_BUDGET_SEARCH,
     NEGATIVE_INVENTORY_DOCUMENT, CONVERSION_GOAL_DOCUMENT, GA4_IMPORT_DOCUMENT, INHERITED_ASSETS_DOCUMENT,
     SERVING_INHERITED_ASSETS_DOCUMENT, SERVING_CAMPAIGN_DETAILS_DOCUMENT,
     AUTOMATION_DOCUMENT, SUBSCRIPTION_SEARCH, MANAGER_LINK_SEARCH, PAUSED_SCHEDULE_SEARCH, SERVING_SCHEDULE_SEARCH}
)
MAX_DOCUMENT_BYTES = 2_000_000
DIGEST = re.compile(r"[a-f0-9]{64}")
INVALID = (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError)


def require(condition):
    if not condition:
        raise ValueError("The reviewed evidence is invalid or outside the declared scope")


def exact_fields(value, fields):
    return isinstance(value, dict) and set(value) == fields


def digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def checked_pairs(pairs):
    document = {}
    for key, value in pairs:
        require(key not in document)
        document[key] = value
    return document


def reject_nonfinite(_):
    raise ValueError("Non-finite JSON is outside the reviewed evidence format")


def finite_float(raw):
    value = float(raw)
    require(isfinite(value))
    return value


def read_pinned_bytes(path, pin, *, max_bytes=MAX_DOCUMENT_BYTES):
    require(digest(pin) and path.is_file() and not path.is_symlink())
    with path.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    require(len(raw) <= max_bytes and sha256(raw).hexdigest() == pin)
    return raw


def read_pinned(path, pin, *, max_bytes=MAX_DOCUMENT_BYTES):
    raw = read_pinned_bytes(path, pin, max_bytes=max_bytes)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=checked_pairs,
                      parse_constant=reject_nonfinite, parse_float=finite_float)


def instant(value):
    require(isinstance(value, str))
    for layout in ("%Y-%m-%dT%H:%M:%SZ", CAPTURE_TIME_FORMAT):
        try:
            observed = datetime.strptime(value, layout).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if observed.strftime(layout) == value:
            return observed
    try:
        return read_ads_time(value, allow_milliseconds=True)
    except ValueError:
        raise ValueError("An exact UTC timestamp is required") from None


def read_manifest(path, approved_review_sha256, now):
    review = read_pinned(path, approved_review_sha256)
    base_fields = {"schema", "scope", "not_before_utc", "documents"}
    require(isinstance(review, dict))
    if review.get("schema") in SUCCESSOR_PROFILES:
        require(exact_fields(review, base_fields | {"profile"})
                and review["profile"] == SUCCESSOR_PROFILES[review["schema"]][0])
        allowed_documents = DOCUMENTS | set(GTM_PUBLICATION_DOCUMENTS)
    else:
        require(exact_fields(review, base_fields) and review["schema"] == REVIEW_SCHEMA)
        allowed_documents = DOCUMENTS
    require(review["scope"] in ("business", "fixture"))
    pins = review["documents"]
    require(isinstance(pins, dict) and pins.keys() <= allowed_documents and all(digest(value) for value in pins.values()))
    not_before = instant(review["not_before_utc"])
    require(not_before <= now)
    return review, not_before


def read_documents(directory, pins):
    documents, failures = {}, {}
    for name, pin in pins.items():
        try:
            limit = MAX_GTM_JSON_BYTES if name in GTM_PUBLICATION_DOCUMENTS else MAX_DOCUMENT_BYTES
            if name == "hosted_route_forward":
                documents[name] = read_pinned_bytes(directory / "hosted_route_forward.zip", pin, max_bytes=limit)
            elif name in GRANT_HAR_DOCUMENTS:
                documents[name] = read_pinned(directory / (name + ".har"), pin, max_bytes=MAX_HAR_BYTES)
            else:
                documents[name] = read_pinned(directory / (name + ".json"), pin, max_bytes=limit)
        except (OSError, *INVALID):
            failures[name] = "MISSING_CHANGED_OR_UNREADABLE"
    return documents, failures


def verify_excluded_test(document):
    test = document["delivery_test"]
    require(all(test[key] is False for key in ("conversion_sent", "eligible_for_measurement", "replayed_here"))
            and all(type(test[key]) is int and test[key] == 1 for key in ("matched_inbox_messages", "matched_sheet_rows")))


def verify_joined_technical(document, pin, fixture):
    require(fixture or pin == JOINED_RETRY_PREFLIGHT_SHA256)
    require(exact_fields(document, {
        "schema", "status", "launch_ready", "production_change_authorized", "archives", "delivery_test", "evidence_sha256",
    }) and document["schema"] == "bsre.private.offplan-current-release-preflight.v10"
        and document["status"] == "HOLD" and document["launch_ready"] is False
        and document["production_change_authorized"] is False)
    evidence = document["evidence_sha256"]
    require(exact_fields(evidence, JOINED_RETRY_TECHNICAL_EVIDENCE) and all(digest(value) for value in evidence.values()))
    release = JOINED_RETRY_RELEASE
    archives = document["archives"]
    expected = {
        "forward": {"version": release.forward_version, "sha256": release.forward_sha256, "members": 66},
        "immediate_inverse": {"version": release.recovery_version, "sha256": release.recovery_sha256, "members": 66,
                              "base_archive_sha256": release.forward_sha256, "requires_measurement_off": True},
        "retained_installed_preimage": {"version": PREIMAGE_VERSION, "sha256": PREIMAGE_SHA256,
                                        "members": PREIMAGE_MEMBER_COUNT},
    }
    require(archives == expected and all(type(row["members"]) is int for row in archives.values())
            and archives["immediate_inverse"]["requires_measurement_off"] is True)
    verify_excluded_test(document)
    return {"forward_version": release.forward_version, "recovery_version": release.recovery_version,
            "archive_roles": expected, "delivery_test_excluded": True}


def verify_technical(document, pin, fixture, *, release=R7_RELEASE):
    if release == JOINED_RETRY_RELEASE:
        return verify_joined_technical(document, pin, fixture)
    if release == WITHDRAWAL_REVIEW_RELEASE:
        version, expected_pin, members = "v9", WITHDRAWAL_PREFLIGHT_SHA256, 62
        evidence = WITHDRAWAL_TECHNICAL_EVIDENCE
    elif release == PHONE_RELEASE:
        version, expected_pin, members = "v8", PHONE_PREFLIGHT_SHA256, 59
        evidence = PHONE_TECHNICAL_EVIDENCE
    else:
        version, expected_pin, members = "v7", R7_SHA256, 59
        evidence = None
    require(fixture or pin == expected_pin)
    require(document["schema"] == f"bsre.private.offplan-current-release-preflight.{version}"
            and document["status"] == "HOLD" and document["launch_ready"] is False
            and document["production_change_authorized"] is False)
    if evidence is not None:
        require(exact_fields(document, {
            "schema", "status", "launch_ready", "production_change_authorized", "archives",
            "delivery_test", "evidence_sha256",
        }) and exact_fields(document["evidence_sha256"], evidence)
            and all(digest(value) for value in document["evidence_sha256"].values())
            and exact_fields(document["archives"], {release.forward_version, release.recovery_version}))
    forward = document["archives"][release.forward_version]
    recovery = document["archives"][release.recovery_version]
    require(forward["sha256"] == release.forward_sha256 and recovery["sha256"] == release.recovery_sha256
            and recovery["base_archive_sha256"] == release.forward_sha256
            and forward["members"] == recovery["members"] == members)
    verify_excluded_test(document)
    return {"forward_version": release.forward_version, "recovery_version": release.recovery_version,
            "delivery_test_excluded": True}


def section(documents, needed, evaluate, *, prerequisite=True):
    missing = sorted(set(needed) - documents.keys())
    if missing:
        return {"status": "HOLD", "reason": "REVIEWED_INPUT_REQUIRED", "missing": missing}
    if not prerequisite:
        return {"status": "HOLD", "reason": "PREREQUISITE_EVIDENCE_HELD"}
    try:
        evidence = evaluate()
    except INVALID:
        return {"status": "HOLD", "reason": "INCONSISTENT_OR_OUT_OF_SCOPE_EVIDENCE"}
    if evidence.get("provider_binding_holds"):
        return {"status": "HOLD", "reason": "ROUTE_PROVIDER_CONFIGURATION_REQUIRED", "evidence": evidence}
    return {"status": "MATCHED", "evidence": evidence}


def replay_staged_scope(documents, pins):
    before = documents["ads_staged"]
    staged = verify_activation_scope(
        "staged", documents["ads_account_settings"], documents[STAGED_CHILDREN_DOCUMENT],
        documents["ads_account_reference"], documents["ads_scope"],
        before["earliest_readback_utc"], settings_capture_sha256=pins["ads_account_settings"],
        now=instant(before["latest_readback_utc"]), scope_sha256=pins["ads_scope"],
        reference_sha256=pins["ads_account_reference"],
    )
    require(staged == before)
    return staged


def verify_serving_scope(documents, pins, serving_window, now):
    settings, groups = SERVING_SCOPE_DOCUMENTS
    require(all(isinstance(documents.get(name), dict) and isinstance(pins.get(name), str)
                for name in (*SERVING_SCOPE_DOCUMENTS, STAGED_CHILDREN_DOCUMENT)))
    staged = replay_staged_scope(documents, pins)
    rebuilt = verify_activation_scope(
        "serving", documents[settings], documents[groups], documents["ads_account_reference"], documents["ads_scope"],
        serving_window.strftime(CAPTURE_TIME_FORMAT), settings_capture_sha256=pins[settings],
        prior=staged, now=now, scope_sha256=pins["ads_scope"], reference_sha256=pins["ads_account_reference"],
    )
    require(rebuilt == documents["ads_serving"])
    return instant(documents[settings]["captured_at_utc"])


def verify_original_serving_schedule(documents, pins, *, settings_at, click_at):
    capture = documents[SERVING_SCHEDULE_SEARCH]
    observed_at = read_ads_time(capture["observed_at_utc"])
    require(settings_at <= observed_at <= click_at)
    # The shared parser checks one Dubai day. Replay on the day of the original observation.
    local_day = observed_at.astimezone(DUBAI).date()
    day_start = datetime.combine(local_day, time.min, DUBAI).astimezone(timezone.utc)
    not_before = max(settings_at, day_start).strftime(CAPTURE_TIME_FORMAT)
    _, pools, selected, _ = planned_scope(documents["ads_scope"])
    enabled_ids = {pools[country]["id"] for country in selected}
    schedule = verify_native_schedule(capture, pins[SERVING_SCHEDULE_SEARCH], not_before,
                                      now=observed_at, enabled_ids=enabled_ids)
    require({row["campaign_id"] for row in schedule["markets"]
             if row["campaign_id"] in enabled_ids and row["state"] == "EXACT_WEEK_MATCHED"} == enabled_ids)
    return observed_at


def replay_serving_destinations(documents, pins, observed_at):
    staged_capture, serving_capture = SERVING_AD_CAPTURES
    require(all(isinstance(documents.get(name), dict) and isinstance(pins.get(name), str)
                for name in SERVING_AD_CAPTURES))
    transition = documents["ads_serving_destinations"]
    rebuilt = verify_ad_destinations(
        documents[serving_capture], documents["ads_destination_review"], documents["ads_scope"],
        documents["ads_staged"], transition["not_before_utc"], capture_sha256=pins[serving_capture],
        review_sha256=pins["ads_destination_review"], scope_sha256=pins["ads_scope"],
        staged_sha256=pins["ads_staged"], stage="serving", activation=documents["ads_serving"],
        activation_sha256=pins["ads_serving"], staged_ad_capture=documents[staged_capture],
        staged_ad_capture_sha256=pins[staged_capture], staged_ad_receipt=documents["ads_destinations"],
        staged_ad_receipt_sha256=pins["ads_destinations"], now=observed_at,
    )
    require(json.dumps(rebuilt, sort_keys=True) == json.dumps(transition, sort_keys=True))


def verify_postlaunch(documents, pins, ads, now, *, configured_at, live_gtm_version, route=UAE, release=R7_RELEASE,
                      require_native_budget=False, require_original_scope=False):
    require(route in (UAE, INDIA))
    india = route == INDIA
    country = "IN" if india else "AE"
    _, _, outcome_name, paid_name = INDIA_POSTLAUNCH_DOCUMENTS if india else POSTLAUNCH_DOCUMENTS
    configuration_name = "india_provider_configuration" if india else "provider_configuration"
    serving = documents["ads_serving"]
    before = documents["ads_staged"]
    transitions = documents["ads_serving_destinations"]
    outcome = documents[outcome_name]
    paid = documents[paid_name]
    configuration_pin = pins[configuration_name]
    require(route in ads["routes"] and ads["routes"][route]["country"] == country)
    require(serving["status"] == ADS_SCOPE_MATCHED and serving["stage"] == "serving" and serving["scope_match"] is True
            and serving["account_id"] == ads["account_id"] and serving["scope_sha256"] == ads["scope_sha256"]
            and serving["reference_sha256"] == before["reference_sha256"]
            and serving["selected_markets"] == ads["selected_markets"]
            and type(serving["enabled_daily_budget_aed"]) is int
            and serving["enabled_daily_budget_aed"] == ads["selected_average_daily_budget_aed"]
            and serving["uae_resale_ad_group_state"] == "Paused" and serving["launch_authorized"] is False)
    require(transitions["status"] == "MATCHED_OFFPLAN_AD_STAGE_TRANSITION" and transitions["stage"] == "serving"
            and transitions["ad_stage_transition_verified"] is True and transitions["account_id"] == ads["account_id"]
            and transitions["activation_sha256"] == pins["ads_serving"]
            and transitions["staged_sha256"] == pins["ads_staged"]
            and transitions["staged_ad_receipt_sha256"] == pins["ads_destinations"]
            and transitions["staged_ad_capture_sha256"] == documents["ads_destinations"]["capture_sha256"]
            and transitions["review_sha256"] == pins["ads_destination_review"]
            and transitions["reference_sha256"] == before["reference_sha256"]
            and transitions["scope_sha256"] == ads["scope_sha256"] and transitions["launch_authorized"] is False)
    require(outcome["status"] == "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE"
            and outcome["configuration_evidence_matched"] is True and outcome["paid_attribution_evidence_matched"] is True
            and outcome["configuration_sha256"] == configuration_pin
            and outcome["paid_sha256"] == pins[paid_name] and outcome["activation_authorized"] is False)
    click = paid["paid_click"]
    bindings = None
    if india:
        bindings = {
            "route_path": INDIA, "scope_sha256": pins["ads_scope"], "ads_staged_sha256": pins["ads_staged"],
            "ads_destination_review_sha256": pins["ads_destination_review"],
            "ads_destinations_sha256": pins["ads_destinations"],
        }
        require(all(outcome[key] == value for key, value in bindings.items()))
    identity_fields = ("campaign_id", "ad_group_id", "ad_id")
    url = SITE + route
    approved = {tuple(row[key] for key in identity_fields) for row in documents["ads_destination_review"]["ads"]
                if row["country"] == country and row["final_url"] == url}
    identity = tuple(click[key] for key in identity_fields)
    require(identity in approved and type(paid["receipt"]["page_id"]) is int)
    plan, _ = read_plan()
    scope = {"account": ads["account_id"], "action_id": plan["accepted_conversion_policy"]["action_id"],
             "url": url, "page_id": INDIA_PAGE_ID if india else CANONICAL_PAGE_ID,
             "approved_ads": approved, **dict(zip(identity_fields, identity))}
    verify_paid(paid, configuration_pin, scope, configured_at, live_gtm_version, EXCLUDED_TEST_TRANSACTION_SHA256, now,
                forward_sha256=release.forward_sha256, binding=bindings)
    staged_at = instant(before["latest_readback_utc"])
    paused_ads_at = instant(documents["ads_destinations"]["latest_ad_readback_utc"])
    serving_window = instant(transitions["not_before_utc"])
    serving_ads_at = instant(transitions["latest_ad_readback_utc"])
    clicked_at = instant(click["clicked_at_utc"])
    require(staged_at <= paused_ads_at < serving_window <= instant(serving["earliest_readback_utc"])
            <= instant(serving["latest_readback_utc"])
            <= serving_ads_at <= now
            and serving_window <= clicked_at)
    budget_start, budget_end = instant(serving["earliest_readback_utc"]), now
    if require_original_scope or any(name in documents or name in pins for name in SERVING_SCOPE_DOCUMENTS):
        budget_start = verify_serving_scope(documents, pins, serving_window, now)
        budget_end = clicked_at
    serving_keywords_at = verify_keyword_transition(documents, pins, stage="serving", not_before=serving_window, now=now)
    require(instant(serving["latest_readback_utc"]) <= serving_keywords_at <= clicked_at)
    if require_original_scope or any(name in documents or name in pins for name in SERVING_AD_CAPTURES):
        replay_serving_destinations(documents, pins, serving_ads_at)
    _, pools, selected, _ = planned_scope(documents["ads_scope"])
    budgets = documents[SERVING_BUDGET_DOCUMENT]
    check_budget_assignments(budgets, serving, ads["account_id"], pools, budget_start, budget_end)
    require(serving["settings_capture_sha256"] != before["settings_capture_sha256"]
            and budgets["assignments"] == documents["ads_budget_assignments"]["assignments"])
    if require_native_budget or SERVING_BUDGET_SEARCH in documents:
        verify_budget_search(documents.get(SERVING_BUDGET_SEARCH), pins.get(SERVING_BUDGET_SEARCH), budgets,
                             enabled_ids={pools[country]["id"] for country in selected})
    return {"supported_route": route, "paid_receipt_projection_matched": True}


def measurement_documents(ads, *, release=R7_RELEASE, fixture=False):
    routes = {} if ads is None else ads["routes"]
    documents = MEASUREMENT_DOCUMENTS if ads is None or UAE in routes else ("hosted_measurement_checks",)
    if INDIA in routes:
        documents += INDIA_MEASUREMENT_DOCUMENTS
    regional = {}
    if release in STRICT_RELEASES:
        if not fixture:
            documents += GTM_PUBLICATION_DOCUMENTS
        regional = regional_measurement_documents(release)
        for path, route_documents in regional.items():
            if path in routes:
                documents += route_documents
    if not fixture:
        for path in sorted(set(routes) & {UAE, INDIA, *regional}):
            documents += grant_documents(path)
    return documents


def verify_archived_stage(documents, pins, *, not_before, now, require_native_budget=False):
    """Recheck the frozen staging proof without treating it as today's readiness."""
    staged_at = max(
        instant(documents["ads_staged"]["latest_readback_utc"]),
        instant(documents["ads_destinations"]["latest_ad_readback_utc"]),
        instant(documents["ads_schedule"]["weekly_detail_evidence"]["captured_at_utc"]),
        instant(documents["ads_budget_assignments"]["observed_at_utc"]),
        latest_campaign_detail_time(documents["ads_campaign_details"]),
    )
    if PAUSED_SCHEDULE_SEARCH in documents:
        staged_at = max(staged_at, instant(documents[PAUSED_SCHEDULE_SEARCH]["observed_at_utc"]))
    require(not_before <= staged_at <= now)
    return verify_ads_evidence(documents, pins, not_before=not_before, now=staged_at,
                               require_native_budget=require_native_budget)


def verify_keyword_transition(documents, pins, *, stage, not_before, now):
    enablement_name, staged_name, child_name = KEYWORD_STATE_DOCUMENTS
    _, review_name = KEYWORD_URL_DOCUMENTS
    account, pools, markets, _ = planned_scope(documents["ads_scope"])
    selected = {group: pools[country]["id"] for country, groups in markets.items() for group in groups}
    current = documents[SERVING_KEYWORD_DOCUMENT] if stage == "serving" else None
    return verify_keyword_state(
        stage, documents[staged_name], current, documents[enablement_name], documents[review_name],
        account_id=account, scope_sha256=pins["ads_scope"], review_sha256=pins[review_name],
        children=documents[child_name], selected=selected, not_before=not_before, now=now,
    )


def verify_keyword_urls(documents, pins, *, not_before, now, release=R7_RELEASE):
    capture_name, keyword_review_name = KEYWORD_URL_DOCUMENTS
    capture = documents[capture_name]
    configured = documents["ads_destinations"]
    window = configured["not_before_utc"]
    require(capture["schema"] == URL_OPTIONS_V2 and instant(window) == not_before)
    result = verify_url_options(
        capture, configured, documents["ads_destination_review"], documents["ads_scope"], window,
        capture_sha256=pins[capture_name], configured_sha256=pins["ads_destinations"],
        review_sha256=pins["ads_destination_review"], scope_sha256=pins["ads_scope"],
        keyword_review=documents[keyword_review_name], keyword_review_sha256=pins[keyword_review_name], now=now,
    )
    require(result["account_auto_tagging_enabled"] is True)
    if release in STRICT_RELEASES:
        require(result.get("reviewed_positive_keyword_locales_matched") is True)
    result["effective_negative_inventory"] = verify_effective_negatives(
        documents, pins, not_before=not_before, now=now,
    )
    staged = replay_staged_scope(documents, pins)
    keyword_observed = verify_keyword_transition(documents, pins, stage="staged", not_before=not_before, now=now)
    require(max(instant(staged["latest_readback_utc"]), instant(capture["completed_at_utc"])) <= keyword_observed)
    result["staged_keyword_states_matched"] = True
    result["staged_keyword_state_sha256"] = pins[KEYWORD_STATE_DOCUMENTS[1]]
    result["keyword_enablement_sha256"] = pins[KEYWORD_STATE_DOCUMENTS[0]]
    return result


def verify_archived_postlaunch(documents, pins, ads, *, not_before, now, route, release=R7_RELEASE, fixture=False):
    staged_at = instant(ads["latest_readback_utc"])
    serving_window = instant(documents["ads_serving_destinations"]["not_before_utc"])
    keyword_options_at = instant(documents[KEYWORD_URL_DOCUMENTS[0]]["completed_at_utc"])
    discovery_at = instant(documents[DISCOVERY_DOCUMENT]["observed_at_utc"])
    require(max(staged_at, keyword_options_at, discovery_at) < serving_window <= now
            and staged_at.astimezone(DUBAI).date() == serving_window.astimezone(DUBAI).date())
    verify_keyword_urls(documents, pins, not_before=not_before, now=serving_window, release=release)
    verify_conversion_goals(documents, pins, ads, not_before=not_before, now=serving_window)
    verify_ga4_imports(documents, pins, ads, not_before=not_before, now=serving_window)
    if not fixture or AUTOMATION_DOCUMENT in pins:
        verify_automation(documents, pins, ads, not_before=not_before, now=serving_window)
    if not fixture or INHERITED_ASSETS_DOCUMENT in pins:
        assets = verify_inherited_assets(documents, pins, not_before=not_before, now=serving_window)
        authority = documents["authority"]
        if not fixture:
            verify_authority_evidence(documents, pins, ads, not_before=not_before, now=serving_window,
                                      release=release, asset_evidence=assets)
        else:
            check_ads_review(authority["ads_review"], documents, pins, asset_evidence=assets)
        assets_at = instant(assets["latest_readback_utc"])
        authority_at = instant(authority["observed_at_utc"])
        details_at = instant(ads["campaign_details_observed_at_utc"])
        keywords_at = instant(documents[KEYWORD_STATE_DOCUMENTS[1]]["captured_at_utc"])
        require(assets_at < serving_window and max(assets_at, details_at, keywords_at) <= authority_at <= serving_window)
        if "schedule_search_observed_at_utc" in ads:
            require(instant(ads["schedule_search_observed_at_utc"]) <= authority_at)
    hosted = verify_hosted_evidence(
        documents, pins, ads, not_before=not_before, now=serving_window, release=release,
        require_original=not fixture,
    )
    verify_discovery_evidence(documents, pins, ads, hosted, not_before=not_before, now=serving_window, release=release)
    configuration = verify_measurement_evidence(
        documents, pins, ads, hosted, not_before=not_before, now=serving_window, release=release, fixture=fixture,
        require_native_gtm=not fixture, require_original_transport=not fixture,
    )
    require(route in configuration["configured_routes"] and not configuration["provider_binding_holds"])
    verify_provider_health(documents, pins, ads, configuration, not_before=not_before, now=serving_window,
                           require_native=not fixture)
    live_gtm_version = (FIXTURE_GTM_VERSION if fixture else configuration["native_gtm_publication"]["live_version_id"])
    require_original_schedule = not fixture or SERVING_SCHEDULE_SEARCH in documents or SERVING_SCHEDULE_SEARCH in pins
    paid_result = verify_postlaunch(documents, pins, ads, now, route=route, release=release,
        configured_at=instant(configuration["configured_routes"][route]["observed_at_utc"]),
        live_gtm_version=live_gtm_version, require_native_budget=not fixture, require_original_scope=require_original_schedule)
    if require_original_schedule:
        paid_name = (INDIA_POSTLAUNCH_DOCUMENTS if route == INDIA else POSTLAUNCH_DOCUMENTS)[-1]
        click_at = instant(documents[paid_name]["paid_click"]["clicked_at_utc"])
        settings_name, _ = SERVING_SCOPE_DOCUMENTS
        verify_original_serving_schedule(documents, pins,
                                         settings_at=instant(documents[settings_name]["captured_at_utc"]), click_at=click_at)
    if not fixture:
        serving_settings_at = instant(documents["ads_serving"]["latest_readback_utc"])
        dubai_click = click_at.astimezone(DUBAI)
        reviewed_week = {row["day"]: row for row in documents["ads_schedule"]["reviewed_week"]}
        shift = reviewed_week[DAYS[dubai_click.weekday()]]
        require(ads["schedule_receipt_sha256"] == pins["ads_schedule"]
                and time.fromisoformat(shift["start"]) <= dubai_click.time() < time.fromisoformat(shift["end"]))
        serving_geography_at = verify_serving_campaign_details(documents, pins, not_before=serving_settings_at, now=click_at)
        require(serving_settings_at <= serving_geography_at < click_at)
        serving_ready_at = max(serving_window, serving_settings_at,
                               instant(documents["ads_serving_destinations"]["latest_ad_readback_utc"]))
        serving_assets = verify_inherited_assets(documents, pins, document_name=SERVING_INHERITED_ASSETS_DOCUMENT,
                                                 not_before=serving_ready_at, now=click_at)
        require(serving_ready_at < instant(serving_assets["latest_readback_utc"]) <= click_at
                and serving_assets["effective_route_scope_sha256"] == assets["effective_route_scope_sha256"])
    return paid_result


def postlaunch_section(documents, pins, names, ads, *, not_before, now, fixture, route, release=R7_RELEASE):
    needed = (*names, SERVING_BUDGET_DOCUMENT, *ADS_DOCUMENTS, *KEYWORD_URL_DOCUMENTS, NEGATIVE_INVENTORY_DOCUMENT,
              *KEYWORD_STATE_DOCUMENTS, SERVING_KEYWORD_DOCUMENT,
              *(() if fixture else (PAUSED_BUDGET_SEARCH, SERVING_BUDGET_SEARCH, SERVING_SCHEDULE_SEARCH, AUTOMATION_DOCUMENT,
                                    *SERVING_SCOPE_DOCUMENTS, *SERVING_AD_CAPTURES, SERVING_INHERITED_ASSETS_DOCUMENT,
                                    SERVING_CAMPAIGN_DETAILS_DOCUMENT)),
              *(() if fixture and INHERITED_ASSETS_DOCUMENT not in pins else (INHERITED_ASSETS_DOCUMENT, *AUTHORITY_DOCUMENTS)),
              CONVERSION_GOAL_DOCUMENT, GA4_IMPORT_DOCUMENT, *HOSTED_DOCUMENTS,
              *(() if fixture else HOSTED_ROUTE_ORIGINAL_DOCUMENTS), DISCOVERY_DOCUMENT,
              *measurement_documents(ads, release=release, fixture=fixture),
              *(() if fixture or release in STRICT_RELEASES else GTM_PUBLICATION_DOCUMENTS),
              PROVIDER_HEALTH_DOCUMENT, *(() if fixture else NATIVE_HEALTH_DOCUMENTS))
    result = section(
        documents, needed,
        lambda: verify_archived_postlaunch(documents, pins, ads, not_before=not_before, now=now, route=route,
                                           release=release, fixture=fixture),
        prerequisite=ads is not None,
    )
    if result["status"] != "MATCHED":
        return result
    if fixture:
        return {"status": "SYNTHETIC_FIXTURE_ONLY", "genuine_paid_receipt_matched": False}
    # The pinned projection is replayable. Its provenance label cannot authenticate the original Ads result.
    return {"status": PENDING_PROVIDER_ATTRIBUTION, **result["evidence"],
            "genuine_paid_receipt_matched": False}


def empty_report():
    return {
        "schema": REPORT_SCHEMA, "status": "HOLD", "prelaunch_evidence_matched": False,
        "publication_authorized": False, "tracking_publication_authorized": False, "ads_configuration_authorized": False,
        "activation_authorized": False, "expenditure_authorized": False, "network_calls": 0, "production_writes": 0,
        "prelaunch": {}, "postlaunch": {"status": "AWAITING_GENUINE_PAID_EVIDENCE"},
    }


def measurement_diagnostics(documents, pins, ads, hosted_documents, *, release, fixture, not_before, now):
    """Show reviewed transport and action health while delivery still holds release."""
    shared = {"release": release, "not_before": not_before, "now": now, "diagnostics_only": True}
    hosted = section(documents, tuple(name for name in hosted_documents if name != "candidate_delivery"),
        lambda: verify_hosted_evidence(documents, pins, ads, **shared, require_original=not fixture))
    configuration = section(documents, measurement_documents(ads, release=release, fixture=fixture),
        lambda: verify_measurement_evidence(documents, pins, ads, hosted["evidence"], **shared, fixture=fixture,
                                            require_original_transport=not fixture),
        prerequisite=hosted["status"] == "MATCHED")
    health = section(documents, (PROVIDER_HEALTH_DOCUMENT,) + (() if fixture else NATIVE_HEALTH_DOCUMENTS),
        lambda: verify_provider_health(documents, pins, ads, configuration["evidence"], not_before=not_before,
                                       now=now, require_native=not fixture),
        prerequisite=configuration["status"] == "MATCHED")
    return {
        "hosted_route_and_privacy": hosted, "measurement_configuration": configuration, "provider_action_health": health,
        "delivery_verified": False, "conversion_delivery_verified": False, "activation_authorized": False,
    }


def check_release(manifest_path, approved_review_sha256, *, now=None):
    report = empty_report()
    now = datetime.now(timezone.utc) if now is None else now
    try:
        manifest, not_before = read_manifest(manifest_path, approved_review_sha256, now)
        documents, failures = read_documents(manifest_path.resolve().parent, manifest["documents"])
    except (OSError, *INVALID):
        report["reason"] = "CURRENT_APPROVED_RELEASE_REVIEW_REQUIRED"
        return report

    pins = manifest["documents"]
    fixture = manifest["scope"] == "fixture"
    release = R7_RELEASE
    if manifest["schema"] in SUCCESSOR_PROFILES:
        profile, schema, release = SUCCESSOR_PROFILES[manifest["schema"]]
        report.update(schema=schema, profile=profile)
    time_window = {"not_before": not_before, "now": now}
    gates = report["prelaunch"]
    gates["technical_archives"] = section(documents, (TECHNICAL_DOCUMENT,),
        lambda: verify_technical(documents[TECHNICAL_DOCUMENT], pins[TECHNICAL_DOCUMENT], fixture, release=release))
    ads_documents = ADS_DOCUMENTS + (() if fixture else (PAUSED_BUDGET_SEARCH,))
    if PAUSED_SCHEDULE_SEARCH in pins:
        ads_documents += (PAUSED_SCHEDULE_SEARCH,)
    gates["paused_ads"] = section(documents, ads_documents,
        lambda: verify_ads_evidence(documents, pins, **time_window, require_native_budget=not fixture))
    ads = gates["paused_ads"].get("evidence")
    if not fixture or AUTOMATION_DOCUMENT in pins:
        gates["ads_automation"] = section(documents, (AUTOMATION_DOCUMENT,),
            lambda: verify_automation(documents, pins, ads, **time_window), prerequisite=ads is not None)
    asset_evidence = None
    if not fixture or INHERITED_ASSETS_DOCUMENT in pins:
        gates["inherited_ad_assets"] = section(documents, (INHERITED_ASSETS_DOCUMENT,),
            lambda: verify_inherited_assets(documents, pins, **time_window), prerequisite=ads is not None)
        asset_evidence = gates["inherited_ad_assets"].get("evidence")
    gates["keyword_urls"] = section(documents, (*KEYWORD_URL_DOCUMENTS, NEGATIVE_INVENTORY_DOCUMENT, *KEYWORD_STATE_DOCUMENTS),
        lambda: verify_keyword_urls(documents, pins, **time_window, release=release), prerequisite=ads is not None)
    gates["conversion_goal_selection"] = section(documents, (CONVERSION_GOAL_DOCUMENT,),
        lambda: verify_conversion_goals(documents, pins, ads, **time_window), prerequisite=ads is not None)
    gates["ga4_imports"] = section(documents, (GA4_IMPORT_DOCUMENT,),
        lambda: verify_ga4_imports(documents, pins, ads, **time_window), prerequisite=ads is not None)
    hosted_documents = HOSTED_DOCUMENTS + (() if fixture else HOSTED_ROUTE_ORIGINAL_DOCUMENTS)
    gates["hosted_routes"] = section(documents, hosted_documents,
        lambda: verify_hosted_evidence(documents, pins, ads, **time_window, release=release, require_original=not fixture),
        prerequisite=ads is not None)
    hosted = gates["hosted_routes"].get("evidence")
    gates["public_discovery"] = section(documents, (DISCOVERY_DOCUMENT,),
        lambda: verify_discovery_evidence(documents, pins, ads, hosted, **time_window, release=release),
        prerequisite=hosted is not None)
    gates["measurement_configuration"] = section(documents, measurement_documents(ads, release=release, fixture=fixture),
        lambda: verify_measurement_evidence(documents, pins, ads, hosted, **time_window, release=release, fixture=fixture,
                                            require_original_transport=not fixture),
        prerequisite=ads is not None and hosted is not None)
    measurement = gates["measurement_configuration"]
    health_documents = (PROVIDER_HEALTH_DOCUMENT,) + (() if fixture else NATIVE_HEALTH_DOCUMENTS)
    gates["provider_action_health"] = section(documents, health_documents,
        lambda: verify_provider_health(documents, pins, ads, measurement["evidence"],
                                       require_native=not fixture, **time_window),
        prerequisite=measurement["status"] == "MATCHED")
    if ads is not None and hosted is None and "candidate_delivery" not in documents and "hosted_cutover" in documents:
        report["measurement_diagnostics"] = measurement_diagnostics(
            documents, pins, ads, hosted_documents, **time_window, release=release, fixture=fixture)
    gates["owner_staff_market_and_review"] = section(documents, AUTHORITY_DOCUMENTS,
        lambda: verify_authority_evidence(documents, pins, ads, **time_window, release=release,
                                          asset_evidence=asset_evidence),
        prerequisite=ads is not None and gates["keyword_urls"]["status"] == "MATCHED"
        and ("inherited_ad_assets" not in gates or asset_evidence is not None))

    uae_paid_present = bool(set(POSTLAUNCH_DOCUMENTS[2:]).intersection(pins))
    india_paid_present = bool(set(INDIA_POSTLAUNCH_DOCUMENTS[2:]).intersection(pins))
    archived_ads = None
    if uae_paid_present or india_paid_present or set(POSTLAUNCH_DOCUMENTS[:2]).intersection(pins):
        archived_ads = section(documents, ads_documents,
            lambda: verify_archived_stage(documents, pins, **time_window, require_native_budget=not fixture)).get("evidence")
    if uae_paid_present:
        report["postlaunch"] = postlaunch_section(
            documents, pins, POSTLAUNCH_DOCUMENTS, archived_ads, **time_window, fixture=fixture, route=UAE, release=release)
    if india_paid_present:
        report["india_english_postlaunch"] = postlaunch_section(
            documents, pins, INDIA_POSTLAUNCH_DOCUMENTS, archived_ads, **time_window, fixture=fixture, route=INDIA,
            release=release)
        paid_match = "SYNTHETIC_FIXTURE_ONLY" if fixture else PENDING_PROVIDER_ATTRIBUTION
        if report["postlaunch"]["status"] == report["india_english_postlaunch"]["status"] == paid_match:
            uae_receipt = documents["provider_paid_evidence"]["receipt"]
            india_receipt = documents["india_provider_paid_evidence"]["receipt"]
            if uae_receipt["transaction_id_sha256"] == india_receipt["transaction_id_sha256"]:
                for key in ("postlaunch", "india_english_postlaunch"):
                    report[key] = {"status": "HOLD", "reason": "SAME_TRANSACTION_ACROSS_PAID_ROUTES"}
    elif INDIA in (archived_ads or ads or {}).get("routes", {}):
        report["india_english_postlaunch"] = {"status": "AWAITING_GENUINE_PAID_EVIDENCE"}

    matched = all(gate["status"] == "MATCHED" for gate in gates.values())
    report["status"] = "SYNTHETIC_FIXTURE_ONLY" if fixture else "MATCHED_RELEASE_EVIDENCE_FOR_REVIEW" if matched else "HOLD"
    report["prelaunch_evidence_matched"] = matched and not fixture
    report["approved_review_sha256"] = approved_review_sha256
    report["input_failures"] = failures
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("approved_review_sha256")
    args = parser.parse_args()
    report = check_release(args.review, args.approved_review_sha256)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["prelaunch_evidence_matched"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
