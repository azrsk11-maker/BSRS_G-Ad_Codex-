"""Synthetic evidence tests. No WordPress, Ads, GTM or other provider calls."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from check_ads_settings_readback import read_plan
from check_current_offplan_release import measurement_documents, section
from release_review_common import (
    FORWARD_SHA256, FORWARD_VERSION, JOINED_RETRY_RELEASE, PHONE_RELEASE, RECOVERY_SHA256, R7_RELEASE,
    REGIONAL_ADVERTISING_POLICIES, STRICT_RELEASES, WITHDRAWAL_RELEASES, WITHDRAWAL_REVIEW_RELEASE,
)
import release_review_hosted as review
from test_hosted_native_routes import JOINED_ASSET_HASHES, joined_asset_urls, observation
from test_localized_privacy_evidence import localized_privacy_fixture
from test_native_draft_batch import COUNTRY_PATHS, COUNTRY_SCOPE, capture
from test_native_draft_readback import page

sys.path.insert(0, str(Path(__file__).with_name("measurement-release")))
try:
    from check_gtm_publication import OBSERVATION_SCOPE
    from test_check_gtm_exports import ACCOUNT_ID, CONTAINER_ID, CONTAINER_PATH, UI, synthetic_export
finally:
    sys.path.pop(0)


NOW = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
EARLIEST = datetime(2026, 11, 29, 19, 35, tzinfo=timezone.utc)
IN = review.INDIA
UAE = review.UAE
FR = "/off-plan-dubai-en-fr/"
NOTICE_FRAGMENT = (Path(__file__).with_name("privacy-addendum") / "NOTICE_ADDENDUM.en.html").read_bytes().removesuffix(b"\n")
GOOGLE_LINK = "https://business.safety.google/privacy/"


def observed(provenance, minute, digest):
    return {
        "provenance": provenance, "observed_at_utc": f"2026-11-29T19:{minute}:00Z",
        "source_evidence_sha256": digest * 64,
    }


def response(url, html):
    return {"final_url": url, "http_status": 200, "redirect_count": 0, "body_html": html}


def privacy_documents(public, shared, approval_pin, release):
    review_scope = {key: shared[key] for key in ("site_origin", "scope_sha256")}
    form_responses, notice_responses, routes = {}, {}, {}
    successor = release in WITHDRAWAL_RELEASES
    native_notices = {}
    for path, page_id in public.items():
        if successor and path in review.LOCALIZED_PRIVACY_ROUTES:
            route, form, rendered, native_notice = localized_privacy_fixture(path, page_id, page_id + 100)
            notice = route["privacy_url"]
            routes[path], form_responses[path], notice_responses[notice], native_notices[notice] = (
                route, form, rendered, native_notice,
            )
            continue
        url = review.SITE + path
        locale = review.LOCALES[path]
        notice = review.CANONICAL_PRIVACY_URL if path != IN or successor else review.SITE + "/india-privacy/"
        routes[path] = {"page_id": page_id, "locale": locale, "privacy_url": notice, "fragment_locale": "en",
                        "fragment_sha256": sha256(NOTICE_FRAGMENT).hexdigest(), "preference_validity_days": 180,
                        **dict.fromkeys(review.APPROVED_PRIVACY_DISCLOSURES, True)}
        form_responses[path] = response(url, (
            f'<!doctype html><html lang="{locale}"><head><link rel="canonical" href="{url}"></head><body>'
            f'<form data-bsre-form data-role="off_plan" data-landing-path="{UAE}">'
            f'<p class="purpose">Read the <a href="{notice}">privacy notice</a>.</p></form></body></html>'
        ))
        notice_responses[notice] = response(notice, (
            '<!doctype html><html lang="en"><body><article class="bsre-enquiry-privacy">'
            f'{NOTICE_FRAGMENT.decode("utf-8")}</article></body></html>'
        ))
    return {
        "approved_privacy": {
            **review_scope, "schema": review.WITHDRAWAL_PRIVACY_APPROVAL if successor else review.APPROVED_PRIVACY_SCHEMA,
            "forward_archive_sha256": release.forward_sha256,
            "routes": routes,
        },
        "published_privacy": {
            **observed("AUTHENTICATED_WORDPRESS_AND_PUBLIC_DISCLOSURE_READBACK", 44, "e"),
            **shared, "schema": review.WITHDRAWAL_PRIVACY_SCHEMA if successor else review.PRIVACY_SCHEMA,
            "forward_archive_sha256": release.forward_sha256,
            "approved_privacy_sha256": approval_pin, "view": review.VIEW.copy(),
            "form_responses": form_responses, "notice_responses": notice_responses,
            **({"native_notice_readbacks": native_notices} if successor else {}),
        },
    }


def granted_ads_transport(path, page_id, configuration_pin):
    return {
        **observed(review.GRANTED_ADS_PROVENANCE, 45, "c"),
        "source_evidence_sha256": sha256(("synthetic-ads-transport-" + path).encode()).hexdigest(),
        "landing_url": review.SITE + path, "page_id": page_id, "configuration_sha256": configuration_pin,
        "consent": review.ADS_ONLY_CONSENT.copy(), "sandbox": "allow-scripts", "runtime_active": True,
        "network_overrides_disabled": True, "browser_cache_bypassed": True,
        "reviewed_tag_ids_matched": True, "runtime_csp_sha256": "a" * 64,
        "scripts": {name: {"origin": review.ADS_SCRIPT_ORIGIN, "path": endpoint, "http_status": 200,
                           "response_source": "NETWORK"} for name, endpoint in review.ADS_SCRIPT_PATHS.items()},
        **dict.fromkeys(review.GRANTED_ADS_COUNTERS, 0),
    }


def fixture(*selected, release=R7_RELEASE):
    plan, _ = read_plan()
    policy = plan["accepted_conversion_policy"]
    pins = {name: format(index, "x") * 64
            for index, name in enumerate(
                review.HOSTED_DOCUMENTS + review.MEASUREMENT_DOCUMENTS + review.INDIA_MEASUREMENT_DOCUMENTS, start=1,
            )}
    routes = {path: {"country": "AE" if path == UAE else review.LOCALES[path].rsplit("-", 1)[-1],
                     "locale": "en-AE" if path == UAE else review.LOCALES[path]} for path in selected}
    ads = {"account_id": plan["account_id"], "scope_sha256": "f" * 64, "routes": routes,
           "selected_markets": sorted({route["country"] for route in routes.values()}),
           "selected_average_daily_budget_aed": 1000}
    regional = {
        path: names for path, names in review.regional_measurement_documents(release).items()
        if release in STRICT_RELEASES and path in selected
    }
    pins.update({name: sha256(name.encode()).hexdigest() for names in regional.values() for name in names})
    if IN in selected or regional:
        pins.update(ads_scope=ads["scope_sha256"], ads_staged="a" * 64, ads_destination_review="b" * 64,
                    ads_destinations="c" * 64)
        ads.update(staged_sha256=pins["ads_staged"], destination_review_sha256=pins["ads_destination_review"],
                   destination_receipt_sha256=pins["ads_destinations"])
    public = {UAE: review.CANONICAL_PAGE_ID, **{path: review.INDIA_PAGE_ID if path == IN else 30000 + index
                                             for index, path in enumerate(selected) if path != UAE}}
    shared = {"site_origin": review.SITE, "scope_sha256": ads["scope_sha256"],
              "hosted_route_receipt_sha256": pins["hosted_route_receipt"]}
    documents = {}
    documents["hosted_route_receipt"] = {
        "status": "HOSTED_ROUTE_IDENTITY_RECONCILED", "scope": "HOSTED_ROUTE_IDENTITY_ONLY",
        "forward_archive_sha256": release.forward_sha256, "version": release.forward_version,
        "native_capture_utc": "2026-11-29 19:40:00 UTC", "web_capture_utc": "2026-11-29 19:43:00 UTC",
        "public_routes": public, "held_routes": sorted(review.LOCALES.keys() - public.keys()),
        **review.OTHER_GATES,
    }
    if release in STRICT_RELEASES:
        documents["hosted_route_receipt"]["phone_pattern_verified"] = True
    documents["hosted_cutover"] = {
        **observed("AUTHENTICATED_HOST_AND_WORDPRESS_CUTOVER", 39, "a"),
        **shared, "schema": review.CUTOVER_SCHEMA, "installed_version": release.forward_version,
        "installed_archive_sha256": release.forward_sha256, "cache_opcache_verified": True,
        "cutover_at_utc": "2026-11-29T19:38:00Z", "candidate_delivery_sha256": pins["candidate_delivery"],
        "installed_preimage": {
            **observed(review.PREIMAGE_PROVENANCE, 36, "3"),
            "site_origin": review.SITE, "plugin_path": review.PREIMAGE_PLUGIN_PATH,
            "active_version": review.PREIMAGE_VERSION, "export_sha256": "4" * 64,
            "matching_receipt": {
                "status": "MATCHED_RETAINED_ROLLBACK_MEMBERS",
                "export_sha256": "4" * 64, "rollback_sha256": review.PREIMAGE_SHA256,
                "matched_members": review.PREIMAGE_MEMBER_COUNT, "authenticated_host_origin_verified_here": False,
                "production_change_authorized": False,
            },
        },
        "receipt_lock_verified": True, "rollback": {
            "version": release.recovery_version, "archive_sha256": release.recovery_sha256, "public_routes": dict(public),
        },
    }
    receipt_path = selected[0]
    lead_id_sha256 = "d" * 64
    transaction_id_sha256 = "e" * 64
    destination_identity = {"lead_id_sha256": lead_id_sha256}
    if release in STRICT_RELEASES:
        destination_identity["transaction_id_sha256"] = transaction_id_sha256
    documents["candidate_delivery"] = {
        **observed("AUTHENTICATED_CANDIDATE_DELIVERY_READBACK", 42, "b"),
        "schema": review.PHONE_DELIVERY_SCHEMA if release in STRICT_RELEASES else review.DELIVERY_SCHEMA,
        "scope_sha256": ads["scope_sha256"],
        "hosted_route_receipt_sha256": pins["hosted_route_receipt"], "mode": "EXISTING_GENUINE_RECEIPT",
        "destination_before_sha256": "c" * 64, "destination_after_sha256": "c" * 64,
        "additional_submissions": 0, "additional_conversions": 0,
        "receipt": {
            **observed("VERIFIED_SIGNED_INTAKE_RECEIPT", 41, "0"),
            "route_path": receipt_path, "page_id": public[receipt_path], "archive_sha256": release.forward_sha256,
            "accepted_at_utc": "2026-11-29T19:40:30Z", "record_kind": "GENUINE_ENQUIRY", "replayed": False,
            "lead_id_sha256": lead_id_sha256, "transaction_id_sha256": transaction_id_sha256,
        },
        "destinations": {
            name: {
                **observed(provenance, 42, source),
                "matches": [{**destination_identity, "target_record_sha256": source * 64}],
            }
            for (name, provenance), source in zip(review.DELIVERY_SOURCES.items(), ("1", "2"), strict=True)
        },
    }
    documents.update(privacy_documents(public, shared, pins["approved_privacy"], release))
    route_documents = {UAE: review.MEASUREMENT_DOCUMENTS[1:], IN: review.INDIA_MEASUREMENT_DOCUMENTS} | regional
    documents["hosted_measurement_checks"] = {
        **observed("INDEPENDENT_HOSTED_BROWSER_MEASUREMENT_READBACK", 45, "f"),
        **shared, "schema": review.MEASUREMENT_SCHEMA, "account_id": ads["account_id"],
        "forward_archive_sha256": release.forward_sha256, "published_privacy_sha256": pins["published_privacy"],
        "provider_configuration_sha256": pins["provider_configuration"] if UAE in selected else None,
        "ads_paused": True, "routes": {
            path: {"page_id": public[path],
                   "granted_ads_transport": None if release in WITHDRAWAL_RELEASES and path not in route_documents
                   else granted_ads_transport(path, public[path], pins.get(route_documents.get(path, (None,))[0])),
                   **dict.fromkeys(review.NO_EVENT_COUNTERS, 0), **dict.fromkeys(review.BROWSER_CHECKS, True)}
            for path in selected
        },
    }
    if IN in selected:
        documents["hosted_measurement_checks"]["india_provider_configuration_sha256"] = pins["india_provider_configuration"]
    for path, (name, receipt_name) in route_documents.items():
        if path not in selected:
            continue
        documents[name] = {
            "schema": review.CONFIG_SCHEMA,
            "wordpress": {
                **observed("AUTHENTICATED_HOST_AND_WORDPRESS_READBACK", 42, "7"),
                "url": review.SITE + path, "page_id": public[path], "archive_sha256": release.forward_sha256,
                "advertising_enabled": True,
            },
            "ads": {
                **observed("AUTHENTICATED_GOOGLE_ADS_CONFIGURATION", 43, "8"),
                "account": ads["account_id"], "action_id": policy["action_id"], "optimization": policy["optimization"],
                "count": policy["count"], "fallback_aed": policy["fallback_value_aed"],
                "duplicate_ga4_import": False, "destination_sha256": review.DESTINATION_SHA256,
                "auto_tagging": True, "website_source": True, "account_level_goal": False,
            },
            "gtm": observed("AUTHENTICATED_GTM_VERSIONS_READBACK", 43, "9"),
        }
        documents[receipt_name] = {
            "status": "HOLD", "configuration_evidence_matched": True, "paid_attribution_evidence_matched": False,
            "provider_independently_checked": False, "launch_ready": False, "activation_authorized": False,
            "configuration_sha256": pins[name], "reason": "Genuine paid receipt evidence is unavailable",
        }
        if path != UAE:
            documents[receipt_name].update(
                route_path=path, scope_sha256=pins["ads_scope"], ads_staged_sha256=pins["ads_staged"],
                ads_destination_review_sha256=pins["ads_destination_review"],
                ads_destinations_sha256=pins["ads_destinations"],
            )
        if path in regional:
            documents[name]["wordpress"]["country_notice_version"] = review.regional_advertising_policy(path, release)[1]
            documents[receipt_name]["hosted_route_receipt_sha256"] = pins["hosted_route_receipt"]
    return documents, pins, ads


def hosted(documents, pins, ads, *, release=R7_RELEASE, require_original=False):
    return review.verify_hosted_evidence(documents, pins, ads, not_before=EARLIEST, now=NOW, release=release,
                                         require_original=require_original)


def original_route_documents(receipt, release):
    public = receipt["public_routes"]
    joined = release == JOINED_RETRY_RELEASE
    assets = JOINED_ASSET_HASHES if joined else {"lead.js": "b" * 64, "assets.css": "c" * 64}
    public_assets = {f"{review.SITE}{review.hosted_routes.ASSETS}{name}?ver={release.forward_version}": pin
                     for name, pin in assets.items()}
    native = capture(receipt["native_capture_utc"], [
        page(26750, "enquire", "publish", bsre_parent_meta=["1"]),
        page(26751, "off-plan", "publish", post_parent=26750, page_uri="enquire/off-plan",
             public_permalink=review.SITE + UAE, bsre_service_meta=["off-plan"]),
        page(26865, IN.strip("/"), "publish", public_permalink=review.SITE + IN)
        if IN in public else page(26865, IN.strip("/"), "draft"),
    ])
    routes = {path: observation(path, path in public) for path in review.LOCALES}
    urls_by_route = {path: joined_asset_urls(path) if joined else public_assets for path in public}
    for path in public:
        routes[path].update(asset_urls=sorted(urls_by_route[path]), asset_sha256_by_url=urls_by_route[path])
    schema = review.hosted_routes.CAPTURE_SCHEMA
    if release in STRICT_RELEASES:
        schema = review.hosted_routes.PHONE_CAPTURE_SCHEMA
        for path, row in routes.items():
            row["phone_fields_by_form"] = [[{"pattern": review.hosted_routes.CORRECTED_PHONE_PATTERN,
                                             "required": True, "usable": True}]] if path in public else []
    web = {"schema": schema, "site_origin": review.SITE,
           "captured_at_utc": receipt["web_capture_utc"], "view": dict(review.VIEW), "routes": routes}
    route_review = {"schema": review.hosted_routes.REVIEW_SCHEMA, "site_origin": review.SITE,
                    "forward_archive_sha256": release.forward_sha256,
                    "public_routes": {path: sorted(urls) for path, urls in urls_by_route.items()}}
    values = (native, web, route_review, b"synthetic archive")
    return dict(zip(review.HOSTED_ROUTE_ORIGINAL_DOCUMENTS, values, strict=True)), assets


def original_route_fixture():
    release = WITHDRAWAL_REVIEW_RELEASE
    documents, pins, ads = fixture(UAE, release=release)
    sources, assets = original_route_documents(documents["hosted_route_receipt"], release)
    documents.update(sources)
    names = review.HOSTED_ROUTE_ORIGINAL_DOCUMENTS
    pins.update({name: sha256(name.encode()).hexdigest() for name in names[:-1]})
    pins[names[-1]] = release.forward_sha256
    return documents, pins, ads, assets


def website_only_fixture(*paid, release=WITHDRAWAL_REVIEW_RELEASE):
    documents, pins, ads = fixture(*paid, release=release)
    website_only = [path for path in COUNTRY_PATHS if path not in paid]
    published, _, _ = fixture(*paid, *website_only, release=release)
    documents.update({name: published[name] for name in review.HOSTED_DOCUMENTS})
    receipt = documents["hosted_route_receipt"]
    public = receipt["public_routes"]
    sources, assets = original_route_documents(receipt, release)
    documents.update(sources)
    names = review.HOSTED_ROUTE_ORIGINAL_DOCUMENTS + review.HOSTED_ROUTE_DRAFT_DOCUMENTS
    pins.update({name: sha256(name.encode()).hexdigest() for name in names})
    pins["hosted_route_forward"] = release.forward_sha256

    inventory = documents["hosted_native_inventory"]
    prior = [row if row["id"] != 26865 else page(26865, IN.strip("/"), "draft") for row in inventory["pages"]]
    drafts = [page(public[path], path.strip("/"), "draft") for path in COUNTRY_PATHS]
    batch_name, scope_name = review.HOSTED_ROUTE_DRAFT_DOCUMENTS
    documents[scope_name] = COUNTRY_SCOPE
    documents[batch_name] = review.hosted_routes.batch.review(
        capture("2026-11-29 19:36:00 UTC", prior), "d" * 64,
        capture("2026-11-29 19:37:00 UTC", prior + drafts), "e" * 64,
        now=review.hosted_routes.timestamp(inventory["captured_at_utc"]),
        draft_scope=documents[scope_name], draft_scope_sha256=pins[scope_name],
    )
    pages = inventory["pages"] + [page(public[path], path.strip("/"), "publish", public_permalink=review.SITE + path)
                                  for path in COUNTRY_PATHS]
    inventory = capture(inventory["captured_at_utc"], pages)
    inventory["options"]["bsre_offplan_country_page_ids_v1"] = {path: public[path] for path in COUNTRY_PATHS}
    documents["hosted_native_inventory"] = inventory

    native_name = review.WEBSITE_ONLY_DOCUMENT
    pins[native_name] = sha256(native_name.encode()).hexdigest()
    documents[native_name] = {
        **observed(review.WEBSITE_ONLY_PROVENANCE, 44, "b"),
        "schema": review.WEBSITE_ONLY_SCHEMA, "site_origin": review.SITE, "scope_sha256": ads["scope_sha256"],
        "forward_archive_sha256": release.forward_sha256, "hosted_route_receipt_sha256": pins["hosted_route_receipt"],
        "hosted_route_review_sha256": pins["hosted_route_review"],
        "routes": {path: public[path] for path in website_only},
        "country_advertising_bindings": {path: public[path] for path in paid
                                         if path in review.regional_measurement_documents(release)},
    }
    for path in website_only:
        documents["hosted_measurement_checks"]["routes"][path] = {
            "page_id": public[path], "granted_ads_transport": None, **dict.fromkeys(review.BROWSER_CHECKS, True),
            "withdrawal_retired_runtime": False, **dict.fromkeys(review.NO_EVENT_COUNTERS | review.WEBSITE_ONLY_COUNTERS, 0),
        }
    return documents, pins, ads, assets


def measurement(documents, pins, ads, *, release=R7_RELEASE, fixture=True):
    return review.verify_measurement_evidence(documents, pins, ads, hosted(documents, pins, ads, release=release),
                                              not_before=EARLIEST, now=NOW, release=release, fixture=fixture)


def gtm_publication_fixture(observed_at, *, published=True):
    """Build only synthetic GTM inputs for local verification."""
    export = synthetic_export(draft=published)
    version_id = "2" if published else "1"
    if published:
        version_path = f"{CONTAINER_PATH}/versions/{version_id}"
        export["containerVersion"].update(
            containerVersionId=version_id, path=version_path,
            tagManagerUrl=f"{UI}/versions/{version_path}?apiLink=version", name="Reviewed bootstrap",
        )
    identity = {"account_id": ACCOUNT_ID, "container_id": CONTAINER_ID, "public_id": "GTM-NW8WXKRF"}
    observation = {
        **identity, "scope": OBSERVATION_SCOPE, "observed_at_utc": observed_at, "live_version_id": version_id,
        "live_export_sha256": sha256(json.dumps(export, sort_keys=True).encode("utf-8")).hexdigest(),
    }
    capture = {
        **identity, "scope": "OFFPLAN_GTM_NATIVE_EXPORT_CAPTURE", "live_version_id": "1", "draft_workspace_id": "2",
        "live_export_sha256": "a" * 64, "draft_export_sha256": "b" * 64, "candidate_zip_sha256": "c" * 64,
    }
    return dict(zip(review.GTM_PUBLICATION_DOCUMENTS, (export, observation, capture), strict=True))


class HostedReviewTests(unittest.TestCase):
    def test_replays_eight_published_pages_and_limits_transport_to_approved_paid_routes(self):
        paid = (UAE, IN, *REGIONAL_ADVERTISING_POLICIES, review.GERMAN_ADVERTISING_ROUTE)
        for release, selected in ((WITHDRAWAL_REVIEW_RELEASE, paid), (WITHDRAWAL_REVIEW_RELEASE, (UAE, IN, FR)),
                                  (JOINED_RETRY_RELEASE, paid)):
            documents, pins, ads, assets = website_only_fixture(*selected, release=release)
            with self.subTest(release=release, selected=selected), patch.object(
                review.hosted_routes, "read_release_assets", return_value=(release.forward_version, assets),
            ) as load:
                result = hosted(documents, pins, ads, release=release)
                self.assertEqual(result["status"], "HOSTED_EVIDENCE_MATCHED")
                self.assertEqual(len(result["public_routes"]), 8)
                self.assertEqual(result["website_only_routes"].keys(), set(COUNTRY_PATHS) - set(selected))
                load.assert_called_once_with(documents["hosted_route_forward"], release.forward_sha256)
                with self.assertRaisesRegex(ValueError, "must use the verified website-only readback"):
                    review.verify_measurement_evidence(
                        documents, pins | {review.WEBSITE_ONLY_DOCUMENT: "0" * 64}, ads, result,
                        not_before=EARLIEST, now=NOW, release=release, fixture=True,
                    )
                result = review.verify_measurement_evidence(documents, pins, ads, result, not_before=EARLIEST,
                                                            now=NOW, release=release, fixture=True)
                self.assertEqual(result["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
                self.assertEqual(result["configured_routes"].keys(), set(selected))
                self.assertEqual(result["provider_binding_holds"], [])

    def test_joined_cutover_refuses_the_same_version_inverse_as_forward_and_requires_original_sources(self):
        release = JOINED_RETRY_RELEASE
        documents, pins, ads = fixture(UAE, release=release)
        cutover = documents["hosted_cutover"]
        self.assertEqual(cutover["installed_version"], cutover["rollback"]["version"])
        with patch.dict(cutover, {"installed_archive_sha256": release.recovery_sha256}):
            with self.assertRaisesRegex(ValueError, "exact installed forward archive"):
                hosted(documents, pins, ads, release=release)
        with patch.dict(cutover["rollback"], {"archive_sha256": release.forward_sha256}):
            with self.assertRaisesRegex(ValueError, "Direct recovery archive"):
                hosted(documents, pins, ads, release=release)
        with self.assertRaisesRegex(ValueError, "Pinned hosted_native_inventory"):
            hosted(documents, pins, ads, release=release, require_original=True)

    def test_website_only_readback_holds_missing_source_mismatched_identity_and_unreviewed_binding(self):
        release = WITHDRAWAL_REVIEW_RELEASE
        name = review.WEBSITE_ONLY_DOCUMENT
        for case, error in (
            ("missing", "Pinned hosted_website_only"),
            ("pin", "exact reviewed and published"),
            ("identity", "exact reviewed and published"),
            ("country_binding", "bindings must match"),
            ("stale", "outside the current review window"),
            ("rollback", "native rollback scope differs"),
            ("extra_route", "public and held routes do not match"),
            ("missing_route", "public and held routes do not match"),
            ("original_scope", "Published native form, canonical, language"),
        ):
            documents, pins, ads, assets = website_only_fixture(UAE, IN, FR)
            path = review.GERMAN_ADVERTISING_ROUTE
            native = documents[name]
            if case == "missing":
                del documents[name]
            elif case == "pin":
                native["hosted_route_review_sha256"] = "0" * 64
            elif case == "identity":
                native["routes"][path] += 1
            elif case == "country_binding":
                native["country_advertising_bindings"][path] = native["routes"][path]
            elif case == "stale":
                native["observed_at_utc"] = "2026-11-29T19:43:59Z"
            elif case == "rollback":
                del documents["hosted_cutover"]["rollback"]["public_routes"][path]
            elif case == "extra_route":
                documents["hosted_route_receipt"]["public_routes"]["/off-plan-dubai-hi-in/"] = 50000
            elif case == "missing_route":
                del documents["hosted_route_receipt"]["public_routes"][FR]
            elif case == "original_scope":
                documents["hosted_anonymous_capture"]["routes"][path]["http_status"] = 404
            with self.subTest(case=case), patch.object(review.hosted_routes, "read_release_assets",
                                                       return_value=(release.forward_version, assets)):
                with self.assertRaisesRegex(ValueError, error):
                    hosted(documents, pins, ads, release=release)

    def test_website_only_browser_evidence_requires_no_runtime_and_follows_native_readback(self):
        release = WITHDRAWAL_REVIEW_RELEASE
        for case, error in (
            ("omitted", "measurement route scope"),
            ("optional_choice_controls", "no-conversion evidence"),
            ("optional_runtime_frames", "no-conversion evidence"),
            ("optional_provider_requests", "no-conversion evidence"),
            ("conversion", "no-conversion evidence"),
            ("grant", "cannot have granted Ads transport"),
            ("timing", "outside the current review window"),
        ):
            documents, pins, ads, assets = website_only_fixture(UAE, IN, FR)
            path = review.GERMAN_ADVERTISING_ROUTE
            checks = documents["hosted_measurement_checks"]
            if case == "omitted":
                del checks["routes"][path]
            elif case == "timing":
                documents[review.WEBSITE_ONLY_DOCUMENT]["observed_at_utc"] = "2026-11-29T19:46:00Z"
            elif case == "grant":
                checks["routes"][path]["granted_ads_transport"] = {}
            else:
                field = "default_conversion_commands" if case == "conversion" else case
                checks["routes"][path][field] = 1
            with self.subTest(case=case), patch.object(review.hosted_routes, "read_release_assets",
                                                       return_value=(release.forward_version, assets)):
                with self.assertRaisesRegex(ValueError, error):
                    measurement(documents, pins, ads, release=release)

    def test_replays_original_hosted_routes_at_the_historical_capture_time(self):
        documents, pins, ads, assets = original_route_fixture()
        release = WITHDRAWAL_REVIEW_RELEASE
        with patch.object(review.hosted_routes, "read_release_assets", return_value=(release.forward_version, assets)) as load:
            result = hosted(documents, pins, ads, release=release, require_original=True)
        self.assertEqual(result["status"], "HOSTED_EVIDENCE_MATCHED")
        self.assertEqual(result["public_routes"], {UAE: 26751})
        load.assert_called_once_with(documents["hosted_route_forward"], release.forward_sha256)

    def test_original_hosted_route_sources_require_distinct_current_pins_and_exact_archive(self):
        inventory, web, _, _ = review.HOSTED_ROUTE_ORIGINAL_DOCUMENTS
        for name in review.HOSTED_ROUTE_ORIGINAL_DOCUMENTS:
            documents, pins, ads, _ = original_route_fixture()
            docs_without_source = {key: value for key, value in documents.items() if key != name}
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, f"Pinned {name}"):
                hosted(docs_without_source, pins, ads, release=WITHDRAWAL_REVIEW_RELEASE, require_original=True)
        documents, pins, ads, _ = original_route_fixture()
        with self.assertRaisesRegex(ValueError, "sources must be distinct"):
            hosted(documents, pins | {web: pins[inventory]}, ads, release=WITHDRAWAL_REVIEW_RELEASE, require_original=True)
        with self.assertRaisesRegex(ValueError, "Forward archive hash differs"):
            hosted(documents, pins, ads, release=WITHDRAWAL_REVIEW_RELEASE, require_original=True)

    def test_replay_holds_changed_receipt_phone_field_and_served_assets(self):
        release = WITHDRAWAL_REVIEW_RELEASE
        for case, error in (("receipt", "receipt differs from the verified original"),
                            ("phone", "corrected pattern"), ("asset", "asset bytes differ")):
            documents, pins, ads, assets = original_route_fixture()
            route = documents["hosted_anonymous_capture"]["routes"][UAE]
            if case == "receipt":
                documents["hosted_route_receipt"]["native_capture_utc"] = "2026-11-29 19:41:00 UTC"
            elif case == "phone":
                route["phone_fields_by_form"][0][0]["required"] = False
            else:
                url = next(iter(route["asset_sha256_by_url"]))
                route["asset_sha256_by_url"][url] = "0" * 64
            with self.subTest(case=case), patch.object(review.hosted_routes, "read_release_assets",
                                                       return_value=(release.forward_version, assets)):
                self.assertEqual(hosted(documents, pins, ads, release=release)["status"], "HOSTED_EVIDENCE_MATCHED")
                with self.assertRaisesRegex(ValueError, error):
                    hosted(documents, pins, ads, release=release, require_original=True)

    def test_replays_pinned_native_draft_scope_and_holds_incomplete_bindings(self):
        documents, pins, ads, assets = original_route_fixture()
        release = WITHDRAWAL_REVIEW_RELEASE
        native = documents["hosted_native_inventory"]
        drafts = [page(page_id, path.strip("/"), "draft") for page_id, path in enumerate(COUNTRY_PATHS, 32000)]
        batch_name, scope_name = review.HOSTED_ROUTE_DRAFT_DOCUMENTS
        pins.update({batch_name: "a" * 64, scope_name: "b" * 64})
        documents[scope_name] = COUNTRY_SCOPE
        documents[batch_name] = review.hosted_routes.batch.review(
            capture("2026-11-29 19:36:00 UTC", native["pages"]), "d" * 64,
            capture("2026-11-29 19:37:00 UTC", native["pages"] + drafts), "e" * 64,
            now=review.hosted_routes.timestamp(documents["hosted_anonymous_capture"]["captured_at_utc"]),
            draft_scope=documents[scope_name], draft_scope_sha256=pins[scope_name],
        )
        documents["hosted_native_inventory"] = capture(native["captured_at_utc"], native["pages"] + drafts)
        with patch.object(review.hosted_routes, "read_release_assets", return_value=(release.forward_version, assets)):
            self.assertEqual(hosted(documents, pins, ads, release=release, require_original=True)["status"],
                             "HOSTED_EVIDENCE_MATCHED")
            for name in review.HOSTED_ROUTE_DRAFT_DOCUMENTS:
                docs_without_source = {key: value for key, value in documents.items() if key != name}
                with self.subTest(missing=name), self.assertRaisesRegex(ValueError, f"Pinned {name}"):
                    hosted(docs_without_source, pins, ads, release=release, require_original=True)
            with self.assertRaisesRegex(ValueError, "does not match the pinned draft scope"):
                hosted(documents, pins | {scope_name: "0" * 64}, ads, release=release, require_original=True)

    def test_german_forward_matches_distinct_localized_provider_and_transport(self):
        from check_current_offplan_release import measurement_documents

        english = "/off-plan-dubai-en-de/"
        german = review.GERMAN_ADVERTISING_ROUTE
        release = WITHDRAWAL_REVIEW_RELEASE
        docs, pins, ads = fixture(english, german, release=release)
        config, receipt = review.GERMAN_MEASUREMENT_DOCUMENTS
        self.assertIn(config, measurement_documents(ads, release=release, fixture=True))
        self.assertIn(receipt, measurement_documents(ads, release=release, fixture=True))
        self.assertNotIn(config, measurement_documents(ads, release=PHONE_RELEASE, fixture=True))
        proof = measurement(docs, pins, ads, release=release)
        self.assertEqual(proof["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        self.assertEqual(proof["configured_routes"][german]["configuration_sha256"], pins[config])
        self.assertNotEqual(proof["configured_routes"][english]["configuration_sha256"], pins[config])
        self.assertEqual(proof["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")

        wp = docs[config]["wordpress"]
        original = dict(wp)
        for key in ("url", "page_id", "country_notice_version"):
            with self.subTest(field=key):
                wp[key] = docs["de_provider_configuration"]["wordpress"][key]
                with self.assertRaises(ValueError):
                    measurement(docs, pins, ads, release=release)
                wp.update(original)
        transport = docs["hosted_measurement_checks"]["routes"][german]["granted_ads_transport"]
        transport["landing_url"] = review.SITE + english
        with self.assertRaisesRegex(ValueError, "must match the reviewed page"):
            measurement(docs, pins, ads, release=release)
        transport["landing_url"] = review.SITE + german
        del docs[receipt]
        with self.assertRaises(ValueError):
            measurement(docs, pins, ads, release=release)

    def test_successor_intake_only_notices_match_and_provider_scope_stays_held(self):
        paths = ("/off-plan-dubai-fr-fr/", "/off-plan-dubai-zh-hant-tw/")
        docs, pins, ads = fixture(*paths, release=WITHDRAWAL_REVIEW_RELEASE)
        for path in paths:
            docs["hosted_measurement_checks"]["routes"][path]["withdrawal_retired_runtime"] = False
        proof = hosted(docs, pins, ads, release=WITHDRAWAL_REVIEW_RELEASE)
        self.assertEqual(proof["status"], "HOSTED_EVIDENCE_MATCHED")
        result = measurement(docs, pins, ads, release=WITHDRAWAL_REVIEW_RELEASE)
        self.assertEqual(result["configured_routes"], {})
        self.assertEqual(result["provider_binding_holds"], sorted(paths))

        key = paths[0]
        route = docs["approved_privacy"]["routes"][key]
        route["notice_page_id"] = 26761
        with self.assertRaisesRegex(ValueError, "distinct approved localized notice ID"):
            hosted(docs, pins, ads, release=WITHDRAWAL_REVIEW_RELEASE)

    def test_business_phone_routes_share_one_verified_gtm_observation(self):
        selected = (UAE, IN, *REGIONAL_ADVERTISING_POLICIES)
        documents, pins, ads = fixture(*selected, release=PHONE_RELEASE)
        inputs = gtm_publication_fixture("2026-11-29T19:43:00Z")
        documents.update(inputs)
        pins.update({key: sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()
                     for key, value in inputs.items()})
        export, observation, capture = review.GTM_PUBLICATION_DOCUMENTS
        route_documents = (review.MEASUREMENT_DOCUMENTS[1:], review.INDIA_MEASUREMENT_DOCUMENTS,
                           *review.REGIONAL_MEASUREMENT_DOCUMENTS.values())
        for config, _ in route_documents:
            documents[config]["gtm"]["source_evidence_sha256"] = pins[observation]
        with patch.object(review, "GTM_CAPTURE_SHA256", pins[capture]):
            result = measurement(documents, pins, ads, release=PHONE_RELEASE, fixture=False)
            self.assertEqual(set(result["configured_routes"]), set(selected))
            self.assertEqual(result["native_gtm_publication"]["live_version_id"], "2")
            india_gtm = documents["india_provider_configuration"]["gtm"]
            india_gtm["source_evidence_sha256"] = pins[export]
            with self.assertRaisesRegex(ValueError, "same verified live GTM observation"):
                measurement(documents, pins, ads, release=PHONE_RELEASE, fixture=False)
            india_gtm.update(source_evidence_sha256=pins[observation], observed_at_utc="2026-11-29T19:44:00Z")
            with self.assertRaisesRegex(ValueError, "same verified live GTM observation"):
                measurement(documents, pins, ads, release=PHONE_RELEASE, fixture=False)

    def test_phone_release_matches_its_exact_pair_and_supported_provider_routes(self):
        documents, pins, ads = fixture(UAE, IN, release=PHONE_RELEASE)
        public = hosted(documents, pins, ads, release=PHONE_RELEASE)
        self.assertEqual(public["forward_archive_sha256"], PHONE_RELEASE.forward_sha256)
        self.assertEqual(public["recovery_archive_sha256"], PHONE_RELEASE.recovery_sha256)
        self.assertEqual(public["installed_preimage_version"], "0.2.12")
        result = measurement(documents, pins, ads, release=PHONE_RELEASE)
        self.assertEqual(result["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        self.assertEqual(set(result["configured_routes"]), {UAE, IN})
        self.assertEqual(result["provider_binding_holds"], [])
        self.assertEqual(result["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")

    def test_phone_release_requires_exact_pattern_evidence_and_preserves_r7_shape(self):
        for release in (R7_RELEASE, PHONE_RELEASE):
            documents, pins, ads = fixture(UAE, release=release)
            receipt = documents["hosted_route_receipt"]
            if release == R7_RELEASE:
                receipt["phone_pattern_verified"] = True
            else:
                del receipt["phone_pattern_verified"]
            with self.subTest(release=release.forward_version), self.assertRaisesRegex(
                ValueError, "Unexpected hosted route reconciliation",
            ):
                hosted(documents, pins, ads, release=release)

        for value in (False, 1, "true"):
            documents, pins, ads = fixture(UAE, release=PHONE_RELEASE)
            documents["hosted_route_receipt"]["phone_pattern_verified"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "exact phone pattern"):
                hosted(documents, pins, ads, release=PHONE_RELEASE)

    def test_phone_release_preserves_all_four_false_route_gates(self):
        for field in ("publication_authorized", "editorial_approval_verified",
                      "provider_acceptance_verified", "activation_ready"):
            documents, pins, ads = fixture(UAE, release=PHONE_RELEASE)
            documents["hosted_route_receipt"][field] = True
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Reconcile actual hosted routes"):
                hosted(documents, pins, ads, release=PHONE_RELEASE)

    def test_phone_release_holds_r7_archive_crossed_into_hosted_evidence(self):
        for path, value, expected in (
            (("hosted_route_receipt", "forward_archive_sha256"), FORWARD_SHA256, "exact forward archive"),
            (("hosted_route_receipt", "version"), FORWARD_VERSION, "exact forward archive"),
            (("hosted_cutover", "installed_archive_sha256"), FORWARD_SHA256, "exact installed forward archive"),
            (("hosted_cutover", "installed_version"), FORWARD_VERSION, "exact installed forward archive"),
            (("hosted_cutover", "rollback", "archive_sha256"), RECOVERY_SHA256, "Direct recovery archive"),
            (("hosted_cutover", "rollback", "version"), R7_RELEASE.recovery_version, "Direct recovery archive"),
            (("candidate_delivery", "receipt", "archive_sha256"), FORWARD_SHA256, "existing genuine receipt"),
            (("approved_privacy", "forward_archive_sha256"), FORWARD_SHA256, "separately reviewed approval"),
            (("published_privacy", "forward_archive_sha256"), FORWARD_SHA256, "separately reviewed approval"),
        ):
            documents, pins, ads = fixture(UAE, release=PHONE_RELEASE)
            row = documents
            for field in path[:-1]:
                row = row[field]
            row[path[-1]] = value
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, expected):
                hosted(documents, pins, ads, release=PHONE_RELEASE)

    def test_phone_release_holds_r7_archive_crossed_into_measurement(self):
        documents, pins, ads = fixture(UAE, release=PHONE_RELEASE)
        public = hosted(documents, pins, ads, release=PHONE_RELEASE)
        public["recovery_archive_sha256"] = RECOVERY_SHA256
        with self.assertRaisesRegex(ValueError, "Current matched hosted evidence"):
            review.verify_measurement_evidence(
                documents, pins, ads, public, not_before=EARLIEST, now=NOW, release=PHONE_RELEASE,
            )

        for path, expected in (
            (("hosted_measurement_checks", "forward_archive_sha256"), "Hosted consent and privacy"),
            (("provider_configuration", "wordpress", "archive_sha256"), "Canonical provider configuration differs"),
            (("india_provider_configuration", "wordpress", "archive_sha256"), "India English provider configuration differs"),
        ):
            documents, pins, ads = fixture(UAE, IN, release=PHONE_RELEASE)
            row = documents
            for field in path[:-1]:
                row = row[field]
            row[path[-1]] = FORWARD_SHA256
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, expected):
                measurement(documents, pins, ads, release=PHONE_RELEASE)

    def test_default_denial_cannot_replace_granted_google_transport(self):
        documents, pins, ads = fixture(UAE)
        documents["hosted_measurement_checks"]["routes"][UAE].pop("granted_ads_transport", None)
        with self.assertRaisesRegex(ValueError, "Unexpected hosted measurement observation"):
            measurement(documents, pins, ads)

    def test_granted_ads_transport_rejects_interception_consent_csp_and_conversion_drift(self):
        for field, value in (
            ("network_overrides_disabled", False), ("browser_cache_bypassed", False),
            ("reviewed_tag_ids_matched", False), ("sandbox", "allow-scripts allow-same-origin"), ("runtime_active", False),
            ("consent", {**review.ADS_ONLY_CONSENT, "analytics_storage": "granted"}),
            ("csp_violations", 1), ("failed_provider_requests", 1), ("conversion_commands", 1),
            ("conversion_requests", 1), ("runtime_csp_sha256", ""),
        ):
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                transport = documents["hosted_measurement_checks"]["routes"][UAE]["granted_ads_transport"]
                transport[field] = value
                with self.assertRaisesRegex(ValueError, "clean consented Ads transport"):
                    measurement(documents, pins, ads)

    def test_granted_google_scripts_require_direct_network_evidence(self):
        for field, value in (("response_source", "LOCAL_STUB"), ("http_status", 403), ("http_status", 200.0),
                             ("path", "/gtag/js?id=unexpected"), ("origin", "https://different.invalid")):
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                transport = documents["hosted_measurement_checks"]["routes"][UAE]["granted_ads_transport"]
                transport["scripts"]["ads_tag"][field] = value
                with self.assertRaisesRegex(ValueError, "both load over the network"):
                    measurement(documents, pins, ads)

    def test_granted_network_evidence_must_be_fresh_and_separate_for_each_route(self):
        documents, pins, ads = fixture(UAE, IN)
        routes = documents["hosted_measurement_checks"]["routes"]
        uae = routes[UAE]["granted_ads_transport"]
        india = routes[IN]["granted_ads_transport"]
        routes[IN]["granted_ads_transport"] = uae.copy()
        with self.assertRaisesRegex(ValueError, "match the reviewed page"):
            measurement(documents, pins, ads)
        routes[IN]["granted_ads_transport"] = india
        india["source_evidence_sha256"] = uae["source_evidence_sha256"]
        with self.assertRaisesRegex(ValueError, "own granted Google Ads network evidence"):
            measurement(documents, pins, ads)
        for time in ("2026-11-29T19:43:59Z", "2026-11-29T19:45:01Z"):
            with self.subTest(time=time):
                documents, pins, ads = fixture(UAE)
                transport = documents["hosted_measurement_checks"]["routes"][UAE]["granted_ads_transport"]
                transport["observed_at_utc"] = time
                with self.assertRaisesRegex(ValueError, "outside the current review window"):
                    measurement(documents, pins, ads)

    def test_exact_canonical_prelaunch_configuration_does_not_need_genuine_paid_evidence(self):
        documents, pins, ads = fixture(UAE)
        public = hosted(documents, pins, ads)
        self.assertEqual(public["public_routes"], {UAE: 26751})
        self.assertEqual(public["forward_archive_sha256"], FORWARD_SHA256)
        self.assertEqual(public["recovery_archive_sha256"], RECOVERY_SHA256)
        self.assertEqual(public["installed_preimage_version"], "0.2.12")
        self.assertEqual(public["installed_preimage_observed_at_utc"], "2026-11-29T19:36:00Z")
        self.assertEqual(public["delivery_mode"], "EXISTING_GENUINE_RECEIPT")
        result = measurement(documents, pins, ads)
        self.assertEqual(result["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        self.assertEqual(result["configured_routes"][UAE]["configuration_sha256"], pins["provider_configuration"])
        self.assertEqual(result["provider_binding_holds"], [])
        self.assertEqual(result["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")

    def test_canonical_prelaunch_match_does_not_promote_other_public_routes(self):
        documents, pins, ads = fixture(UAE, FR)
        result = measurement(documents, pins, ads)
        self.assertEqual(result["status"], "HOSTED_MEASUREMENT_CONFIG_HOLD")
        self.assertEqual(set(result["configured_routes"]), {UAE})
        self.assertEqual(result["provider_binding_holds"], [FR])
        documents, pins, ads = fixture(FR)
        result = measurement(documents, pins, ads)
        self.assertEqual(result["configured_routes"], {})
        self.assertEqual(result["provider_binding_holds"], [FR])

    def test_phone_profile_requires_distinct_configurations_for_all_five_english_routes(self):
        selected = (UAE, IN, *REGIONAL_ADVERTISING_POLICIES)
        documents, pins, ads = fixture(*selected, release=PHONE_RELEASE)
        needed = measurement_documents(ads, release=PHONE_RELEASE, fixture=True)

        def evaluate():
            return measurement(documents, pins, ads, release=PHONE_RELEASE)

        result = section(documents, needed, evaluate)
        self.assertEqual(result["status"], "MATCHED")
        configuration = result["evidence"]
        self.assertEqual(set(configuration["configured_routes"]), set(selected))
        self.assertEqual(configuration["provider_binding_holds"], [])
        self.assertEqual(configuration["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")
        for path, (name, receipt) in review.REGIONAL_MEASUREMENT_DOCUMENTS.items():
            self.assertEqual(configuration["configured_routes"][path]["configuration_sha256"], pins[name])
            self.assertEqual(configuration["configured_routes"][path]["configuration_receipt_sha256"], pins[receipt])
            for missing in (name, receipt):
                with self.subTest(missing=missing):
                    saved = documents.pop(missing)
                    self.assertEqual(section(documents, needed, evaluate),
                                     {"status": "HOLD", "reason": "REVIEWED_INPUT_REQUIRED", "missing": [missing]})
                    documents[missing] = saved

    def test_phone_profile_rejects_crossed_regional_evidence_and_missing_policy(self):
        de, fr, tw = REGIONAL_ADVERTISING_POLICIES
        name, receipt = review.REGIONAL_MEASUREMENT_DOCUMENTS[fr]
        de_name, de_receipt = review.REGIONAL_MEASUREMENT_DOCUMENTS[de]
        for field, key, value in (
            ("wordpress", "country_notice_version", None),
            ("wordpress", "country_notice_version", REGIONAL_ADVERTISING_POLICIES[tw][1]),
            ("wordpress", "page_id", review.CANONICAL_PAGE_ID),
            ("receipt", "route_path", de),
            ("receipt", "configuration_sha256", de_name),
            ("receipt", "hosted_route_receipt_sha256", "0" * 64),
            ("transport", "landing_url", review.SITE + tw),
            ("transport", "configuration_sha256", de_name),
        ):
            with self.subTest(field=field, key=key, value=value):
                documents, pins, ads = fixture(UAE, de, fr, tw, release=PHONE_RELEASE)
                rows = {"wordpress": documents[name]["wordpress"], "receipt": documents[receipt],
                        "transport": documents["hosted_measurement_checks"]["routes"][fr]["granted_ads_transport"]}
                row = rows[field]
                if value is None:
                    row.pop(key)
                else:
                    row[key] = pins.get(value, value)
                with self.assertRaises(ValueError):
                    measurement(documents, pins, ads, release=PHONE_RELEASE)
        documents, pins, ads = fixture(de, fr, release=PHONE_RELEASE)
        documents[receipt] = documents[de_receipt].copy()
        with self.assertRaises(ValueError):
            measurement(documents, pins, ads, release=PHONE_RELEASE)

    def test_india_only_uses_its_own_current_receipt_and_legacy_uae_pin_is_null(self):
        documents, pins, ads = fixture(IN)
        self.assertNotIn("provider_configuration", documents)
        self.assertIsNone(documents["hosted_measurement_checks"]["provider_configuration_sha256"])
        result = measurement(documents, pins, ads)
        self.assertEqual(result["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        self.assertEqual(result["configured_routes"], {IN: {
            "configuration_sha256": pins["india_provider_configuration"],
            "configuration_receipt_sha256": pins["india_provider_configuration_receipt"],
            "observed_at_utc": "2026-11-29T19:43:00Z",
        }})
        self.assertEqual(result["provider_binding_holds"], [])
        self.assertEqual(result["genuine_paid_attribution_status"], "SEPARATE_POSTLAUNCH")

    def test_mixed_routes_require_and_retain_independent_uae_and_india_pins(self):
        for selected, holds in (((UAE, IN), []), ((UAE, IN, FR), [FR])):
            with self.subTest(selected=selected):
                documents, pins, ads = fixture(*selected)
                result = measurement(documents, pins, ads)
                self.assertEqual(set(result["configured_routes"]), {IN, UAE})
                self.assertEqual(result["configured_routes"][UAE]["configuration_sha256"], pins["provider_configuration"])
                self.assertEqual(result["configured_routes"][IN]["configuration_sha256"], pins["india_provider_configuration"])
                self.assertEqual(result["provider_binding_holds"], holds)
                self.assertEqual(result["status"], "HOSTED_MEASUREMENT_CONFIG_HOLD" if holds else
                                 "PRELAUNCH_CONFIGURATION_MATCHED")

    def test_missing_or_crossed_india_evidence_never_borrows_uae_configuration(self):
        for name in review.INDIA_MEASUREMENT_DOCUMENTS:
            with self.subTest(name=name):
                documents, pins, ads = fixture(UAE, IN)
                del documents[name]
                with self.assertRaisesRegex(ValueError, "Pinned india_provider_configuration"):
                    measurement(documents, pins, ads)
        for selected, changed_pin in (((UAE, IN), "provider_configuration"), ((IN,), "published_privacy")):
            with self.subTest(selected=selected):
                documents, pins, ads = fixture(*selected)
                documents["hosted_measurement_checks"]["india_provider_configuration_sha256"] = pins[changed_pin]
                with self.assertRaisesRegex(ValueError, "selected paused scope"):
                    measurement(documents, pins, ads)
        documents, pins, ads = fixture(UAE, IN)
        documents["india_provider_configuration"] = documents["provider_configuration"]
        with self.assertRaisesRegex(ValueError, "exact hosted India English"):
            measurement(documents, pins, ads)

    def test_india_browser_field_is_required_only_for_that_selected_route(self):
        documents, pins, ads = fixture(IN)
        del documents["hosted_measurement_checks"]["india_provider_configuration_sha256"]
        with self.assertRaisesRegex(ValueError, "Unexpected observation fields"):
            measurement(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        self.assertNotIn("india_provider_configuration_sha256", documents["hosted_measurement_checks"])
        self.assertEqual(measurement(documents, pins, ads)["status"], "PRELAUNCH_CONFIGURATION_MATCHED")
        documents["hosted_measurement_checks"]["india_provider_configuration_sha256"] = pins["india_provider_configuration"]
        with self.assertRaisesRegex(ValueError, "Unexpected observation fields"):
            measurement(documents, pins, ads)

    def test_india_configuration_requires_exact_route_action_hosts_and_time(self):
        for part, field, altered in (
            ("wordpress", "page_id", 26751), ("wordpress", "archive_sha256", RECOVERY_SHA256),
            ("ads", "destination_sha256", "0" * 64), ("gtm", "observed_at_utc", "2026-11-29T19:38:00Z"),
            ("gtm", "source_evidence_sha256", "8" * 64),
        ):
            with self.subTest(part=part, field=field):
                documents, pins, ads = fixture(IN)
                documents["india_provider_configuration"][part][field] = altered
                with self.assertRaisesRegex(ValueError, "India English|outside the current review window"):
                    measurement(documents, pins, ads)
        documents, pins, ads = fixture(IN)
        public = hosted(documents, pins, ads)
        public["public_routes"][IN] = 26866
        with self.assertRaisesRegex(ValueError, "hosted India English page"):
            review.verify_measurement_evidence(documents, pins, ads, public, not_before=EARLIEST, now=NOW)

    def test_india_receipt_binds_every_scope_pin_to_the_exact_ads_summary(self):
        for field in ("scope_sha256", "ads_staged_sha256", "ads_destination_review_sha256",
                      "ads_destinations_sha256", "route_path"):
            with self.subTest(field=field):
                documents, pins, ads = fixture(IN)
                documents["india_provider_configuration_receipt"][field] = "0" * 64
                with self.assertRaisesRegex(ValueError, "differs from the exact Ads scope"):
                    measurement(documents, pins, ads)
        documents, pins, ads = fixture(IN)
        ads["staged_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "pinned India English Ads scope"):
            measurement(documents, pins, ads)

    def test_pinned_receipt_is_route_identity_only_and_archives_and_route_sets_are_exact(self):
        for change in [{"scope": "READY_TO_INSTALL"}, {"provider_acceptance_verified": True},
                       {"forward_archive_sha256": RECOVERY_SHA256}, {"public_routes": {UAE: 26750}},
                       {"held_routes": []}]:
            with self.subTest(change=change):
                documents, pins, ads = fixture(UAE)
                documents["hosted_route_receipt"].update(change)
                with self.assertRaises(ValueError):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        del pins["hosted_route_receipt"]
        with self.assertRaisesRegex(ValueError, "Pinned hosted_route_receipt"):
            hosted(documents, pins, ads)

    def test_ads_canonical_locale_is_en_ae_and_native_privacy_locale_is_en(self):
        documents, pins, ads = fixture(UAE)
        self.assertEqual(hosted(documents, pins, ads)["status"], "HOSTED_EVIDENCE_MATCHED")
        ads["routes"][UAE]["locale"] = "en"
        with self.assertRaisesRegex(ValueError, "Ads route country or locale differs"):
            hosted(documents, pins, ads)
        ads["routes"][UAE]["locale"] = "en-AE"
        documents["approved_privacy"]["routes"][UAE]["locale"] = "en-AE"
        with self.assertRaisesRegex(ValueError, "Approved privacy wording"):
            hosted(documents, pins, ads)

    def test_install_and_direct_recovery_must_match_exact_archives_and_scope(self):
        for field, value in [("installed_version", "0.2.12"), ("installed_archive_sha256", RECOVERY_SHA256),
                             ("cache_opcache_verified", False), ("receipt_lock_verified", False),
                             ("schema", "bsre.offplan.hosted-cutover-evidence.v2"),
                             ("cutover_at_utc", "2026-11-29T19:39:01Z"),
                             ("candidate_delivery_sha256", "0" * 64),
                             ("hosted_route_receipt_sha256", "0" * 64)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["hosted_cutover"][field] = value
                with self.assertRaisesRegex(ValueError, "Authenticated cutover"):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        documents["hosted_cutover"]["rollback"]["public_routes"] = {UAE: 26750}
        with self.assertRaisesRegex(ValueError, "recovery archive or native rollback scope"):
            hosted(documents, pins, ads)

    def test_installed_preimage_must_be_separate_authenticated_capture_before_cutover(self):
        documents, pins, ads = fixture(UAE)
        cutover = documents["hosted_cutover"]
        valid = cutover.pop("installed_preimage")
        with self.assertRaisesRegex(ValueError, "Unexpected observation fields"):
            hosted(documents, pins, ads)

        for field, value in (
            ("observed_at_utc", "2026-11-29T19:34:59Z"),
            ("observed_at_utc", cutover["cutover_at_utc"]),
            ("observed_at_utc", "2026-11-29T19:38:01Z"),
            ("provenance", "UNAUTHENTICATED_LOCAL_ZIP"),
            ("source_evidence_sha256", cutover["source_evidence_sha256"]),
            ("source_evidence_sha256", valid["export_sha256"]),
            ("site_origin", "https://other.example"),
            ("plugin_path", "public_html/wp-content/plugins"),
            ("active_version", FORWARD_VERSION),
            ("export_sha256", "5" * 64),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                cutover["installed_preimage"] = {**valid, field: value}
                hosted(documents, pins, ads)

    def test_installed_preimage_must_reuse_exact_offline_member_comparison(self):
        documents, pins, ads = fixture(UAE)
        preimage = documents["hosted_cutover"]["installed_preimage"]
        valid = preimage["matching_receipt"]
        for field, value in (
            ("status", "HOLD"),
            ("rollback_sha256", RECOVERY_SHA256),
            ("matched_members", 29),
            ("matched_members", 30.0),
            ("authenticated_host_origin_verified_here", True),
            ("production_change_authorized", True),
        ):
            with self.subTest(field=field, value=value):
                preimage["matching_receipt"] = {**valid, field: value}
                with self.assertRaisesRegex(ValueError, "fresh authenticated installed preimage"):
                    hosted(documents, pins, ads)

    def test_candidate_delivery_requires_exact_scope_unchanged_destinations_and_zero_new_activity(self):
        for field, value in [("source_evidence_sha256", review.EXCLUDED_TEST_SHA256),
                             ("scope_sha256", "4" * 64), ("hosted_route_receipt_sha256", "4" * 64),
                             ("additional_submissions", 1), ("additional_conversions", False),
                             ("destination_after_sha256", "4" * 64), ("mode", "APPROVED_TEST_RECEIPT")]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["candidate_delivery"][field] = value
                with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
                    hosted(documents, pins, ads)

    def test_candidate_delivery_requires_a_current_genuine_selected_route_receipt(self):
        for changes in [
            {"accepted_at_utc": "2026-11-29T19:37:59Z"},
            {"accepted_at_utc": "2026-11-29T19:38:00Z"},
            {"accepted_at_utc": "2026-11-29T19:42:00Z", "observed_at_utc": "2026-11-29T19:42:00Z"},
            {"route_path": IN, "page_id": review.INDIA_PAGE_ID},
            {"page_id": review.INDIA_PAGE_ID},
            {"archive_sha256": RECOVERY_SHA256},
            {"record_kind": "TEST"},
            {"replayed": True},
            {"source_evidence_sha256": review.EXCLUDED_TEST_SHA256},
            {"transaction_id_sha256": review.EXCLUDED_TEST_TRANSACTION_SHA256},
        ]:
            with self.subTest(fields=tuple(changes)):
                documents, pins, ads = fixture(UAE)
                documents["candidate_delivery"]["receipt"].update(changes)
                with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
                    hosted(documents, pins, ads)
        documents, pins, ads = fixture(IN)
        documents["candidate_delivery"]["receipt"].update(route_path=UAE, page_id=review.CANONICAL_PAGE_ID)
        with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
            hosted(documents, pins, ads)

    def test_candidate_receipt_can_be_accepted_between_actual_cutover_and_cutover_observation(self):
        documents, pins, ads = fixture(UAE)
        documents["candidate_delivery"]["receipt"]["accepted_at_utc"] = "2026-11-29T19:38:01Z"
        self.assertEqual(hosted(documents, pins, ads)["status"], "HOSTED_EVIDENCE_MATCHED")

    def test_candidate_delivery_requires_one_same_lead_in_each_destination(self):
        for name in review.DELIVERY_SOURCES:
            for problem in ("missing", "duplicate", "other_lead", "reused_source", "before_receipt", "after_readback"):
                with self.subTest(destination=name, problem=problem):
                    documents, pins, ads = fixture(UAE)
                    delivery = documents["candidate_delivery"]
                    observation = delivery["destinations"][name]
                    match, = observation["matches"]
                    if problem == "missing":
                        observation["matches"] = []
                    elif problem == "duplicate":
                        observation["matches"].append({**match, "target_record_sha256": "a" * 64})
                    elif problem == "other_lead":
                        match["lead_id_sha256"] = "a" * 64
                    elif problem == "reused_source":
                        observation["source_evidence_sha256"] = delivery["receipt"]["source_evidence_sha256"]
                    else:
                        observation["observed_at_utc"] = (
                            "2026-11-29T19:40:29Z" if problem == "before_receipt" else "2026-11-29T19:42:01Z"
                        )
                    with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation|current review window"):
                        hosted(documents, pins, ads)

    def test_phone_delivery_matches_both_receipt_ids_across_all_selected_markets(self):
        selected = (UAE, IN, *REGIONAL_ADVERTISING_POLICIES)
        documents, pins, ads = fixture(*selected, release=PHONE_RELEASE)
        self.assertEqual(hosted(documents, pins, ads, release=PHONE_RELEASE)["status"], "HOSTED_EVIDENCE_MATCHED")

        delivery = documents["candidate_delivery"]
        event_field = "transaction_id_sha256"
        for name, observation in delivery["destinations"].items():
            with self.subTest(destination=name):
                match, = observation["matches"]
                transaction = match.pop(event_field)
                with self.assertRaisesRegex(ValueError, "Unexpected delivery record fields"):
                    hosted(documents, pins, ads, release=PHONE_RELEASE)
                match[event_field] = "7" * 64
                with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
                    hosted(documents, pins, ads, release=PHONE_RELEASE)
                match[event_field] = transaction

        delivery["receipt"][event_field] = review.EXCLUDED_TEST_TRANSACTION_SHA256
        for observation in delivery["destinations"].values():
            observation["matches"][0][event_field] = review.EXCLUDED_TEST_TRANSACTION_SHA256
        with self.assertRaisesRegex(ValueError, "Candidate delivery reconciliation"):
            hosted(documents, pins, ads, release=PHONE_RELEASE)

    def test_candidate_delivery_rejects_diagnostics_with_otherwise_valid_evidence(self):
        documents, pins, ads = fixture(UAE)
        documents["candidate_delivery"]["mode"] = "SAFE_CHALLENGE_DIAGNOSTICS"
        with self.assertRaisesRegex(ValueError, "requires an existing genuine receipt"):
            hosted(documents, pins, ads)

    def test_exact_published_notice_checks_real_link_wording_and_optional_choices(self):
        for field, value in [("fragment_sha256", "0" * 64), ("privacy_url", review.CANONICAL_PRIVACY_URL + "?ignored=1"),
                             ("preference_validity_days", 120), ("separate_optional_choices_disclosed", False),
                             ("personalization_denial_disclosed", False), ("choice_retention_disclosed", False),
                             ("closed_enquiry_retention_disclosed", False)]:
            with self.subTest(approval_field=field):
                documents, pins, ads = fixture(UAE)
                documents["approved_privacy"]["routes"][UAE][field] = value
                with self.assertRaisesRegex(ValueError, "approved fragment|Approved privacy wording"):
                    hosted(documents, pins, ads)
        for before, after in [(GOOGLE_LINK, "https://example.test/"), ("180 days", "120 days"),
                              ("<article ", "<article hidden "), ("<section ", "<details><section "),
                              ("<article ", "<article style='display: none' ")]:
            with self.subTest(changed_markup=before, value=after):
                documents, pins, ads = fixture(UAE)
                notice = documents["published_privacy"]["notice_responses"][review.CANONICAL_PRIVACY_URL]
                notice["body_html"] = notice["body_html"].replace(before, after)
                with self.assertRaisesRegex(ValueError, "first-layer disclosure"):
                    hosted(documents, pins, ads)
        docs, pins, ads = fixture(UAE)
        docs["published_privacy"]["notice_responses"][review.CANONICAL_PRIVACY_URL]["http_status"] = 404
        with self.assertRaisesRegex(ValueError, "direct public HTML response"):
            hosted(docs, pins, ads)

    def test_current_privacy_rejects_replaced_digests_or_unbound_v1_observation(self):
        documents, pins, ads = fixture(UAE, IN)
        observed_privacy = documents["published_privacy"]
        observed_privacy["approved_privacy_sha256"] = "8" * 64
        notice_url = documents["approved_privacy"]["routes"][IN]["privacy_url"]
        notice = observed_privacy["notice_responses"][notice_url]
        notice["body_html"] = notice["body_html"].replace("180 days", "120 days")
        with self.assertRaisesRegex(ValueError, "separately reviewed approval"):
            hosted(documents, pins, ads)
        observed_privacy["approved_privacy_sha256"] = pins["approved_privacy"]
        with self.assertRaisesRegex(ValueError, "approved fragment"):
            hosted(documents, pins, ads)
        observed_privacy["schema"] = "bsre.offplan.published-privacy-evidence.v1"
        with self.assertRaisesRegex(ValueError, "separately reviewed approval"):
            hosted(documents, pins, ads)

    def test_india_privacy_url_must_be_the_actual_active_form_link(self):
        for after in ('href="https://blackswanrealestate.ae/about/"',
                      'href="https://blackswanrealestate.ae/india-privacy/" hidden',
                      'href="https://blackswanrealestate.ae/india-privacy/" href="/about/"'):
            with self.subTest(after=after):
                documents, pins, ads = fixture(UAE, IN)
                form = documents["published_privacy"]["form_responses"][IN]
                form["body_html"] = form["body_html"].replace('href="https://blackswanrealestate.ae/india-privacy/"', after)
                with self.assertRaisesRegex(ValueError, "form must link directly"):
                    hosted(documents, pins, ads)

    def test_exact_google_link_is_checked_even_if_replacement_fragment_is_pinned(self):
        documents, pins, ads = fixture(UAE)
        updated = NOTICE_FRAGMENT.replace(GOOGLE_LINK.encode("utf-8"), b"https://example.test/")
        documents["approved_privacy"]["routes"][UAE]["fragment_sha256"] = sha256(updated).hexdigest()
        notice = documents["published_privacy"]["notice_responses"][review.CANONICAL_PRIVACY_URL]
        notice["body_html"] = notice["body_html"].replace(NOTICE_FRAGMENT.decode("utf-8"), updated.decode("utf-8"))
        with self.assertRaisesRegex(ValueError, "Google link differs"):
            hosted(documents, pins, ads)

    def test_observation_time_links_native_cutover_privacy_delivery_and_provider(self):
        for name, inner, bad_time in [
            ("hosted_cutover", None, "2026-11-29T19:41:00Z"),
            ("published_privacy", None, "2026-11-29T19:42:00Z"),
            ("candidate_delivery", None, "2026-11-29T19:38:00Z"),
            ("provider_configuration", "ads", "2026-11-29T19:38:00Z"),
            ("hosted_measurement_checks", None, "2026-11-29T20:01:00Z"),
        ]:
            with self.subTest(name=name, inner=inner):
                documents, pins, ads = fixture(UAE)
                target = documents[name] if inner is None else documents[name][inner]
                target["observed_at_utc"] = bad_time
                with self.assertRaisesRegex(ValueError, "outside the current review window"):
                    measurement(documents, pins, ads)

    def test_hosted_probe_rejects_conversion_submission_and_unverified_privacy(self):
        for field, value in [("forms_submitted", 1), ("default_optional_requests", 1),
                             ("withdrawn_conversion_commands", False), ("synthetic_conversions_sent", 1),
                             ("private_payload_excluded", False), ("withdrawal_retired_runtime", False),
                             ("checked_without_click_id", False)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["hosted_measurement_checks"]["routes"][UAE][field] = value
                with self.assertRaisesRegex(ValueError, "no-conversion evidence"):
                    measurement(documents, pins, ads)
        documents, pins, ads = fixture(UAE)
        documents["hosted_measurement_checks"]["ads_paused"] = False
        with self.assertRaisesRegex(ValueError, "selected paused scope"):
            measurement(documents, pins, ads)

    def test_provider_configuration_must_match_native_action_forward_and_existing_receipt(self):
        for part, field, value in [
            ("wordpress", "archive_sha256", RECOVERY_SHA256), ("wordpress", "advertising_enabled", False),
            ("ads", "account", "123-000-0000"), ("ads", "count", "MANY"), ("ads", "fallback_aed", False),
            ("ads", "destination_sha256", "0" * 64), ("ads", "duplicate_ga4_import", True),
        ]:
            with self.subTest(part=part, field=field):
                documents, pins, ads = fixture(UAE)
                documents["provider_configuration"][part][field] = value
                with self.assertRaisesRegex(ValueError, "Canonical"):
                    measurement(documents, pins, ads)
        for field, value in [("configuration_sha256", "0" * 64),
                             ("configuration_evidence_matched", False), ("paid_attribution_evidence_matched", True)]:
            with self.subTest(field=field):
                documents, pins, ads = fixture(UAE)
                documents["provider_configuration_receipt"][field] = value
                with self.assertRaisesRegex(ValueError, "matched configuration receipt without postlaunch"):
                    measurement(documents, pins, ads)


if __name__ == "__main__":
    unittest.main()
