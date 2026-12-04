"""Synthetic assembly cases for the current read-only review."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_current_offplan_release as checker
import check_hosted_native_routes as native_hosted
import check_offplan_ad_destinations as ad_destinations
import check_offplan_url_options as url_options
import inspect_granted_ads_har as granted_inspector
import release_review_automation as automation_review
import release_review_hosted as hosted_review
import test_offplan_activation_scope as activation_fixture
from check_ads_settings_readback import read_plan
from check_staffed_schedules import DAYS
from release_review_ads import verify_ads_evidence
from release_review_hosted import DESTINATION_SHA256
from release_review_conversion_goals import APPROVED_ACTION_NAME
from release_review_ga4_imports import OWNED_PROPERTY_ID, SELF
from release_review_negatives import SCHEMA as NEGATIVE_SCHEMA, SOURCE as NEGATIVE_SOURCE
from release_review_provider_health import DETAIL_DOCUMENT, native_pair_digest
from test_official_ads_automation_inventory import capture as subscription_capture, manager_capture, manager_link, subscription
from test_official_ads_schedule_inventory import evidence as schedule_capture, row as schedule_row
from test_release_review_ads import evidence as staged_evidence, native_budget_fixture, utc
from test_release_review_assets import inherited_assets_fixture
from test_release_review_authority import capacity_fixture, fixture as authority_fixture
from test_release_review_conversion_goals import goal_capture_fixture
from test_release_review_discovery import discovery_document
from test_release_review_ga4_imports import ga4_capture_fixture
from test_release_review_granted_transport import SYNTHETIC_ADS_TAG_SHA256, make_grant_fixture
from test_release_review_hosted import fixture as hosted_fixture
from test_release_review_hosted import gtm_publication_fixture, original_route_documents
from test_release_review_provider_health import native_health_captures


NEXT_DAY_PAID_CLICK = "2026-11-28T06:00:00Z"
NEXT_DAY_PAID_REVIEW = checker.instant("2026-11-28T06:02:00Z")


def technical_receipt(release=checker.R7_RELEASE):
    successor = release == checker.WITHDRAWAL_REVIEW_RELEASE
    phone = release in checker.STRICT_RELEASES
    members = 62 if successor else 59
    receipt = {
        "schema": "bsre.private.offplan-current-release-preflight." + ("v9" if successor else "v8" if phone else "v7"),
        "status": "HOLD",
        "launch_ready": False, "production_change_authorized": False,
        "archives": {
            release.forward_version: {"sha256": release.forward_sha256, "members": members},
            release.recovery_version: {
                "sha256": release.recovery_sha256, "members": members, "base_archive_sha256": release.forward_sha256,
            },
        },
        "delivery_test": {"conversion_sent": False, "eligible_for_measurement": False, "replayed_here": False,
                          "matched_inbox_messages": 1, "matched_sheet_rows": 1},
    }
    if phone:
        fields = checker.WITHDRAWAL_TECHNICAL_EVIDENCE if successor else checker.PHONE_TECHNICAL_EVIDENCE
        receipt["evidence_sha256"] = dict.fromkeys(fields, "e" * 64)
    if release == checker.JOINED_RETRY_RELEASE:
        receipt.update(schema="bsre.private.offplan-current-release-preflight.v10", archives={
            "forward": {"version": "0.2.35", "sha256": release.forward_sha256, "members": 66},
            "immediate_inverse": {"version": "0.2.35", "sha256": release.recovery_sha256, "members": 66,
                                  "base_archive_sha256": release.forward_sha256, "requires_measurement_off": True},
            "retained_installed_preimage": {"version": "0.2.12", "sha256": checker.PREIMAGE_SHA256, "members": 30},
        }, evidence_sha256=dict.fromkeys(checker.JOINED_RETRY_TECHNICAL_EVIDENCE, "e" * 64))
    return receipt


def healthy_provider(ads, configuration_by_route):
    return {
        "schema": "bsre.offplan.provider-action-health.v1",
        "provenance": "AUTHENTICATED_GOOGLE_ADS_ACTION_HEALTH_READBACK",
        "observed_at_utc": "2026-11-27T19:46:00Z",
        "source_evidence_sha256": "c" * 64,
        "account_id": ads["account_id"],
        "scope_sha256": ads["scope_sha256"],
        "action_id": "7873290954",
        "destination_sha256": DESTINATION_SHA256,
        "configuration_sha256_by_route": configuration_by_route,
        "summary_tracking_status": "Awaiting conversions",
        "blocking_setup_issues": [],
        "readback_sources": {
            "summary": "Google Ads Conversions Summary",
            "action_detail": "Google Ads conversion action details",
        },
    }


def public_discovery(scope_pin, hosted_pin, public_routes, *, release=checker.R7_RELEASE):
    return discovery_document(
        {"hosted_route_receipt": hosted_pin}, {"scope_sha256": scope_pin}, {"public_routes": public_routes},
        observed_at_utc="2026-11-27T19:44:00Z", release=release,
    )


class CurrentOffplanReleaseTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.now = checker.instant(utc("19:04:00"))
        self.review = self.root / "review.json"
        self.enterContext(patch.object(granted_inspector, "ADS_TAG_ID_SHA256", SYNTHETIC_ADS_TAG_SHA256))

    def write(self, name, data):
        if name == "hosted_route_forward":
            raw = data
            (self.root / "hosted_route_forward.zip").write_bytes(raw)
        else:
            raw = json.dumps(data, sort_keys=True).encode("utf-8")
            suffix = ".har" if name in checker.GRANT_HAR_DOCUMENTS else ".json"
            (self.root / (name + suffix)).write_bytes(raw)
        return sha256(raw).hexdigest()

    def make_review(self, documents, *, scope="fixture", release=checker.R7_RELEASE):
        pins = {name: self.write(name, data) for name, data in documents.items()}
        manifest = {"schema": checker.REVIEW_SCHEMA, "scope": scope,
                    "not_before_utc": utc("19:00:00"), "documents": pins}
        if release == checker.PHONE_RELEASE:
            manifest.update(schema=checker.PHONE_REVIEW_SCHEMA, profile=checker.PHONE_PROFILE)
        if release == checker.WITHDRAWAL_REVIEW_RELEASE:
            manifest.update(schema=checker.WITHDRAWAL_REVIEW_SCHEMA, profile=checker.WITHDRAWAL_PROFILE)
        if release == checker.JOINED_RETRY_RELEASE:
            manifest.update(schema=checker.JOINED_RETRY_REVIEW_SCHEMA, profile=checker.JOINED_RETRY_PROFILE)
        return self.write("review", manifest), pins

    def report(self, pin, *, now=None):
        return checker.check_release(self.review, pin, now=self.now if now is None else now)

    def bind_hosted(self, hosted, scope_pin):
        hosted_pin = self.write("hosted_route_receipt", hosted["hosted_route_receipt"])
        for name in ("hosted_cutover", "candidate_delivery", "published_privacy", "hosted_measurement_checks"):
            hosted[name].update(scope_sha256=scope_pin, hosted_route_receipt_sha256=hosted_pin)
        hosted["hosted_cutover"]["candidate_delivery_sha256"] = self.write("candidate_delivery", hosted["candidate_delivery"])
        hosted["approved_privacy"]["scope_sha256"] = scope_pin
        hosted["published_privacy"]["approved_privacy_sha256"] = self.write("approved_privacy", hosted["approved_privacy"])
        return hosted_pin

    def add_keyword_urls(self, documents, pins, *, release=checker.R7_RELEASE):
        from release_review_keyword_state import ENABLEMENT_SCHEMA, SNAPSHOT_SCHEMA, SNAPSHOT_SOURCE

        capture_key, review_key = checker.KEYWORD_URL_DOCUMENTS
        scope = documents["ads_scope"]
        capture = {
            "schema": url_options.SCHEMA_V2, "source": url_options.SOURCE, "account_id": scope["account_id"],
            "configured_sha256": pins["ads_destinations"], "changes_made": False,
            "started_at_utc": utc("19:03:30"), "completed_at_utc": utc("19:04:00"),
            "customer": {"tracking_url_template": "", "final_url_suffix": "", "auto_tagging_enabled": True},
            "campaigns": {}, "groups": {}, "ads": {}, "positive_keyword_views": {},
        }
        phone = release in checker.STRICT_RELEASES
        review = {
            "schema": url_options.LOCALE_KEYWORD_REVIEW_SCHEMA if phone else url_options.KEYWORD_REVIEW_SCHEMA,
            "account_id": scope["account_id"],
            "scope_sha256": pins["ads_scope"], "groups": {},
        }
        for index, row in enumerate(documents["ads_destination_review"]["ads"], start=1):
            campaign, group, ad = (row[key] for key in ("campaign_id", "ad_group_id", "ad_id"))
            capture["campaigns"][campaign] = dict(deepcopy(url_options.OPTIONS), ai_max_enabled=False)
            capture["groups"][group] = dict(deepcopy(url_options.OPTIONS), campaign_id=campaign, type="SEARCH_STANDARD")
            capture["ads"][ad] = dict(deepcopy(url_options.OPTIONS), ad_group_id=group, type="RESPONSIVE_SEARCH_AD")
            criterion_id = str(990000000100 + index)
            criterion = dict(text="synthetic off-plan query", match_type="EXACT", status="Paused")
            review["groups"][group] = {"campaign_id": campaign, "criteria": {criterion_id: criterion}}
            if phone:
                review["groups"][group]["locale"] = row["locale"]
            capture["positive_keyword_views"][group] = {
                "campaign_id": campaign, "ad_group_id": group, "criterion_type": "KEYWORD", "negative": False,
                "statuses": url_options.AD_STATUSES.copy(), "other_filters": [], "total": 1,
                "rows": {criterion_id: deepcopy(url_options.OPTIONS | url_options.KEYWORD_URLS) | criterion},
            }
        capture["keyword_review_sha256"] = self.write(review_key, review)
        pins[review_key] = capture["keyword_review_sha256"]
        empty = {"total": 0, "other_filters": [], "rows": {}}
        negatives = {
            "schema": NEGATIVE_SCHEMA, "source": NEGATIVE_SOURCE, "account_id": scope["account_id"],
            "scope_sha256": pins["ads_scope"], "keyword_review_sha256": capture["keyword_review_sha256"],
            "keyword_url_capture_sha256": self.write(capture_key, capture),
            "observed_at_utc": utc("19:04:15"), "changes_made": False,
            "account": deepcopy(empty), "shared_lists": deepcopy(empty),
            "campaigns": {campaign: deepcopy(empty) for campaign in capture["campaigns"]},
            "ad_groups": {group: deepcopy(empty) for group in capture["groups"]},
        }
        documents.update({capture_key: capture, review_key: review, checker.NEGATIVE_INVENTORY_DOCUMENT: negatives})
        fixture = activation_fixture.OffplanActivationScopeTest()
        fixture.setUp()
        _, children, _ = fixture.fixture("staged", *scope["markets"])
        enablement_name, snapshot_name, child_name = checker.KEYWORD_STATE_DOCUMENTS
        documents[child_name] = children
        documents[enablement_name] = {
            "schema": ENABLEMENT_SCHEMA, "account_id": scope["account_id"], "scope_sha256": pins["ads_scope"],
            "keyword_review_sha256": capture["keyword_review_sha256"],
            "groups": {group: {"campaign_id": view["campaign_id"], "enabled_criterion_ids": list(view["criteria"])}
                       for group, view in review["groups"].items()},
        }
        groups = {}
        for child_capture in children.values():
            for child in child_capture["ad_groups"]:
                group = child["ad_group_id"]
                rows = deepcopy(review["groups"].get(group, {}).get("criteria", {}))
                groups[group] = {
                    "campaign_id": child["campaign_id"], "statuses": url_options.AD_STATUSES.copy(),
                    "other_filters": [], "total": len(rows), "rows": rows,
                }
        documents[snapshot_name] = {
            "schema": SNAPSHOT_SCHEMA, "source": SNAPSHOT_SOURCE, "account_id": scope["account_id"],
            "scope_sha256": pins["ads_scope"], "captured_at_utc": utc("19:04:05"), "groups": groups,
        }

    def assert_no_authority(self, report):
        for key in ("publication_authorized", "tracking_publication_authorized", "ads_configuration_authorized",
                    "activation_authorized", "expenditure_authorized"):
            self.assertIs(report[key], False)
        self.assertEqual((report["network_calls"], report["production_writes"]), (0, 0))

    def test_verified_paused_ads_can_be_reported_with_technical_only_hosted_hold(self):
        inputs = {**staged_evidence("AE", "DE"), "technical_preflight": technical_receipt()}
        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertEqual(result["prelaunch"]["technical_archives"]["status"], "MATCHED")
        ads = result["prelaunch"]["paused_ads"]["evidence"]
        self.assertEqual(ads["selected_average_daily_budget_aed"], 1350)
        self.assertEqual(ads["configured_average_daily_budget_aed"], 2500)
        self.assertEqual(result["prelaunch"]["hosted_routes"]["status"], "HOLD")
        self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
        self.assertIs(result["prelaunch_evidence_matched"], False)
        self.assert_no_authority(result)

    def test_changed_document_cannot_be_substituted_for_approved_exact_bytes(self):
        for name in ("ads_scope", "ads_account_settings"):
            with self.subTest(document=name):
                pin, _ = self.make_review(staged_evidence("AE"))
                path = self.root / (name + ".json")
                path.write_bytes(path.read_bytes() + b" ")
                result = self.report(pin)
                self.assertEqual(result["input_failures"], {name: "MISSING_CHANGED_OR_UNREADABLE"})
                self.assertEqual(result["prelaunch"]["paused_ads"]["missing"], [name])
                self.assert_no_authority(result)

    def test_missing_required_ads_readback_holds_the_paused_ads_section(self):
        for name in ("ads_account_reference", "ads_campaign_details"):
            with self.subTest(document=name):
                inputs = staged_evidence("AE")
                del inputs[name]
                pin, _ = self.make_review(inputs)
                result = self.report(pin)
                self.assertEqual(result["prelaunch"]["paused_ads"]["missing"], [name])
                self.assert_no_authority(result)

    def test_geography_guards_current_and_frozen_ads_evidence(self):
        inputs = staged_evidence("AE")
        details = inputs["ads_campaign_details"]
        exclusions = details["geography"]["exclusions"]
        start = checker.instant(utc("19:00:00"))
        archive_time = checker.instant("2026-11-28T01:00:00Z")
        details["geography"]["locations"]["captured_at_utc"] = "2026-11-27T19:03:59.699Z"
        exclusions["captured_at_utc"] = "2026-11-27T19:03:59.757Z"
        approved, pins = self.make_review(inputs)
        paused = self.report(approved)["prelaunch"]["paused_ads"]
        archived = checker.verify_archived_stage(inputs, pins, not_before=start, now=archive_time)
        self.assertEqual(paused["evidence"], archived)
        self.assertEqual(archived["latest_readback_utc"], exclusions["captured_at_utc"])
        self.assertEqual(archived["campaign_details_observed_at_utc"], exclusions["captured_at_utc"])

        cutoff = checker.instant(details["geography"]["locations"]["captured_at_utc"])
        early = checker.check_release(self.review, approved, now=cutoff)
        self.assertEqual(early["prelaunch"]["paused_ads"]["status"], "HOLD")
        with self.assertRaises(ValueError):
            checker.verify_archived_stage(inputs, pins, not_before=start, now=cutoff)

        exclusions.update(view_total=0, rows=[])
        approved, pins = self.make_review(inputs)
        paused = self.report(approved)["prelaunch"]["paused_ads"]
        self.assertEqual(paused["status"], "HOLD")
        with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_GEOGRAPHY_INVALID$"):
            checker.verify_archived_stage(inputs, pins, not_before=start, now=archive_time)

        details["schema"] = "bsre.offplan.campaign-detail-readback.v1"
        del details["geography"]
        approved, pins = self.make_review(inputs)
        self.assertEqual(self.report(approved)["prelaunch"]["paused_ads"]["status"], "HOLD")
        with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
            checker.verify_archived_stage(inputs, pins, not_before=start, now=archive_time)

    def test_unapproved_or_unknown_document_manifest_cannot_open_inputs(self):
        pin, _ = self.make_review({"unknown_file": technical_receipt()})
        for result in (self.report(pin), self.report("f" * 64)):
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["prelaunch"], {})
            self.assertEqual(result["reason"], "CURRENT_APPROVED_RELEASE_REVIEW_REQUIRED")
            self.assert_no_authority(result)

    def test_historical_or_test_conversion_technical_evidence_holds(self):
        for field, value in (("schema", "bsre.private.offplan-current-release-preflight.v6"),
                             ("delivery_test", {"conversion_sent": True})):
            receipt = technical_receipt()
            receipt[field] = value
            pin, _ = self.make_review({"technical_preflight": receipt})
            self.assertEqual(self.report(pin)["prelaunch"]["technical_archives"]["status"], "HOLD")

    def test_prelaunch_measurement_match_never_requires_postlaunch_paid_input(self):
        self.now = checker.instant(utc("19:04:15"))
        inputs = {**staged_evidence("AE"), "technical_preflight": technical_receipt()}
        inputs[checker.PAUSED_BUDGET_SEARCH] = native_budget_fixture(inputs["ads_budget_assignments"])
        for name in (*checker.HOSTED_DOCUMENTS, *checker.MEASUREMENT_DOCUMENTS, *checker.AUTHORITY_DOCUMENTS):
            inputs[name] = {}
        inputs.update(dict.fromkeys((*checker.KEYWORD_URL_DOCUMENTS, *checker.KEYWORD_STATE_DOCUMENTS), {}))
        inputs[checker.NEGATIVE_INVENTORY_DOCUMENT] = {}
        inputs[checker.CONVERSION_GOAL_DOCUMENT] = {}
        inputs[checker.GA4_IMPORT_DOCUMENT] = {}
        inputs[checker.PROVIDER_HEALTH_DOCUMENT] = {}
        inputs.update(dict.fromkeys(checker.NATIVE_HEALTH_DOCUMENTS, {}))
        inputs[checker.DISCOVERY_DOCUMENT] = {}
        inputs.update(dict.fromkeys(checker.HOSTED_ROUTE_ORIGINAL_DOCUMENTS, {}))
        inputs["hosted_route_forward"] = b"synthetic pinned archive"
        inputs.update(dict.fromkeys(checker.grant_documents(checker.UAE), {}))
        self.add_inherited_assets(inputs)
        self.add_automation_review(inputs, self.write("ads_scope", inputs["ads_scope"]), clock="19:03:30")
        for scope in ("fixture", "business"):
            pin, pins = self.make_review(inputs, scope=scope)
            with (patch.object(checker, "R7_SHA256", pins["technical_preflight"]),
                  patch.object(checker, "verify_keyword_urls", return_value={}),
                  patch.object(checker, "verify_conversion_goals", return_value={}),
                  patch.object(checker, "verify_ga4_imports", return_value={}),
                  patch.object(checker, "verify_hosted_evidence", return_value={"public_routes": {checker.UAE: 26751}}),
                  patch.object(checker, "verify_discovery_evidence", return_value={}),
                  patch.object(checker, "verify_measurement_evidence", return_value={"configured_routes": {checker.UAE: {}}}),
                  patch.object(checker, "verify_provider_health", return_value={"status": "PROVIDER_ACTION_HEALTH_MATCHED"}),
                  patch.object(checker, "verify_authority_evidence", return_value={"reviewed_markets": ["AE"]})):
                result = self.report(pin)
            self.assertEqual({name: gate for name, gate in result["prelaunch"].items() if gate["status"] != "MATCHED"}, {})
            self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
            self.assertIs(result["prelaunch_evidence_matched"], scope == "business")
            self.assert_no_authority(result)

    def add_original_hosted_sources(self, documents, release):
        originals, assets = original_route_documents(documents["hosted_route_receipt"], release)
        documents.update(originals)

        def supplied_archive(raw, expected):
            self.assertEqual((raw, expected), (originals["hosted_route_forward"], release.forward_sha256))
            return release.forward_version, assets

        self.enterContext(patch.object(native_hosted, "read_release_assets", side_effect=supplied_archive))

    def add_inherited_assets(self, documents, *, linked=False, serving_at=None):
        scope, review = documents["ads_scope"], documents["ads_destination_review"]
        name = checker.INHERITED_ASSETS_DOCUMENT if serving_at is None else checker.SERVING_INHERITED_ASSETS_DOCUMENT
        capture = inherited_assets_fixture(
            scope, self.write("ads_scope", scope), review, self.write("ads_destination_review", review), linked=linked,
        )
        if serving_at is not None:
            for section in ("direct_associations", "direct_details", "asset_set_links", "asset_set_details"):
                if capture[section] is not None:
                    capture[section]["observed_at_utc"] = serving_at
            capture["automated_asset_controls"]["captured_at_utc"] = serving_at
        documents[name] = capture
        return self.write(name, capture)

    def add_grant_capture(self, documents):
        har_name, review_name = checker.grant_documents(checker.UAE)
        transport = documents["hosted_measurement_checks"]["routes"][checker.UAE]["granted_ads_transport"]
        documents[har_name], documents[review_name] = make_grant_fixture(checker.UAE, transport)
        transport["source_evidence_sha256"] = self.write(har_name, documents[har_name])

    def add_automation_review(self, documents, scope_sha256, *, clock="19:46:00"):
        staged = documents["ads_staged"]
        documents[checker.AUTOMATION_DOCUMENT] = {
            "schema": automation_review.SCHEMA, "method": "AUTHENTICATED_CONFIGURATION_READBACK",
            "account": staged["account_id"], "scope_sha256": scope_sha256,
            "settings_capture_sha256": staged["settings_capture_sha256"], "source_evidence_sha256": "e" * 64,
            "observed_at_utc": utc(clock), "valid_until_utc": utc("19:59:00"),
            "production_synthetic_conversions": 0, "automation": dict(automation_review.AUTOMATION_SAFE_STATE),
            "reviewed_direct_manager_ids": [],
        }

    def full_prelaunch_fixture(self, release=checker.R7_RELEASE):
        self.now = checker.instant(utc("19:50:00"))
        inputs = staged_evidence("AE")
        inputs["ads_campaign_details"]["geography"]["exclusions"]["captured_at_utc"] = "2026-11-27T19:03:30.757Z"
        inputs[checker.PAUSED_BUDGET_SEARCH] = native_budget_fixture(inputs["ads_budget_assignments"])
        _, pins = self.make_review(inputs)
        self.add_keyword_urls(inputs, pins, release=release)
        inputs[checker.CONVERSION_GOAL_DOCUMENT] = goal_capture_fixture(inputs["ads_scope"], pins["ads_scope"],
                                                                      utc("19:04:15"))
        inputs[checker.GA4_IMPORT_DOCUMENT] = ga4_capture_fixture(inputs["ads_scope"], pins["ads_scope"], utc("19:04:15"))
        ads = verify_ads_evidence(inputs, pins, not_before=checker.instant(utc("19:00:00")), now=self.now)
        hosted, _, _ = hosted_fixture(checker.UAE, release=release)
        hosted = json.loads(json.dumps(hosted).replace("2026-11-29", "2026-11-27"))
        hosted_pin = self.bind_hosted(hosted, ads["scope_sha256"])
        config_pin = self.write("provider_configuration", hosted["provider_configuration"])
        hosted["provider_configuration_receipt"]["configuration_sha256"] = config_pin
        hosted["hosted_measurement_checks"].update(
            published_privacy_sha256=self.write("published_privacy", hosted["published_privacy"]),
            provider_configuration_sha256=config_pin,
        )
        hosted["hosted_measurement_checks"]["routes"][checker.UAE]["granted_ads_transport"][
            "configuration_sha256"
        ] = config_pin
        authority_documents, _, _ = authority_fixture(release=release)
        authority = authority_documents["authority"]
        for key in ("account_id", "scope_sha256", "selected_markets", "routes", "selected_average_daily_budget_aed"):
            authority[key] = ads[key]
        authority.update(observed_at_utc=utc("19:47:00"), valid_until_utc=utc("19:59:00"))
        coverage = authority["staffing"]["coverage_by_route"]
        authority["staffing"]["coverage_by_route"] = {checker.UAE: coverage[checker.UAE]}
        authority["staffing"]["schedule_receipt_sha256"] = pins["ads_schedule"]
        authority["market_reviews"] = {"AE": authority["market_reviews"]["AE"]}
        authority["ads_review"].update(staged_receipt_sha256=pins["ads_staged"],
                                       settings_capture_sha256=inputs["ads_staged"]["settings_capture_sha256"],
                                       destination_receipt_sha256=pins["ads_destinations"],
                                       campaign_details_sha256=pins["ads_campaign_details"],
                                       keyword_enablement_sha256=self.write("ads_keyword_enablement", inputs["ads_keyword_enablement"]),
                                       keyword_review_sha256=self.write("ads_keyword_review", inputs["ads_keyword_review"]),
                                       staged_keyword_state_sha256=self.write("ads_staged_keywords", inputs["ads_staged_keywords"]),
                                       inherited_assets_sha256=self.add_inherited_assets(inputs))
        self.add_automation_review(inputs, ads["scope_sha256"])
        inputs.update(hosted, authority=authority, technical_preflight=technical_receipt(release),
                      staffing_capacity=capacity_fixture(authority, self.write("authority", authority)))
        inputs[checker.DISCOVERY_DOCUMENT] = public_discovery(
            ads["scope_sha256"], hosted_pin, hosted["hosted_route_receipt"]["public_routes"], release=release,
        )
        inputs[checker.PROVIDER_HEALTH_DOCUMENT] = healthy_provider(ads, {checker.UAE: config_pin})
        self.bind_native_health(inputs)
        self.add_grant_capture(inputs)
        self.add_original_hosted_sources(inputs, release)
        return inputs

    def test_business_release_holds_without_saved_budget_search(self):
        inputs = self.full_prelaunch_fixture()
        del inputs[checker.PAUSED_BUDGET_SEARCH]
        approved, _ = self.make_review(inputs, scope="business")
        report = self.report(approved)
        self.assertEqual(report["prelaunch"]["paused_ads"]["missing"], [checker.PAUSED_BUDGET_SEARCH])
        self.assertIs(report["prelaunch_evidence_matched"], False)
        self.assert_no_authority(report)

    def test_business_replays_optional_original_schedule_for_only_the_selected_parent(self):
        inputs = staged_evidence("AE")
        inputs[checker.PAUSED_BUDGET_SEARCH] = native_budget_fixture(inputs["ads_budget_assignments"])
        approved, _ = self.make_review(inputs, scope="business")
        native = self.report(approved)["prelaunch"]["paused_ads"]
        self.assertEqual(native["status"], "MATCHED")
        self.assertNotIn("schedule_search_sha256", native["evidence"])

        name = checker.PAUSED_SCHEDULE_SEARCH
        rows = [schedule_row("AE", day, index) for index, day in enumerate(DAYS, start=1)]
        capture = schedule_capture(*rows)
        capture["observed_at_utc"] = utc("19:03:45")
        inputs[name] = capture
        approved, pins = self.make_review(inputs, scope="business")
        paused = self.report(approved)["prelaunch"]["paused_ads"]
        self.assertEqual(paused["status"], "MATCHED")
        ads = paused["evidence"]
        self.assertEqual(ads["schedule_search_sha256"], pins[name])
        self.assertEqual(ads["latest_readback_utc"], capture["observed_at_utc"])
        self.assertEqual(ads["selected_markets"], ["AE"])
        archived = checker.verify_archived_stage(inputs, pins, not_before=checker.instant(utc("19:00:00")),
            now=checker.instant("2026-11-28T01:00:00Z"), require_native_budget=True)
        self.assertEqual(archived, ads)

        path = self.root / (name + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        report = self.report(approved)
        self.assertEqual(report["input_failures"], {name: "MISSING_CHANGED_OR_UNREADABLE"})
        self.assertEqual(report["prelaunch"]["paused_ads"]["missing"], [name])

        del inputs["ads_schedule"]
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["paused_ads"]["missing"], ["ads_schedule"])

    def test_supplied_original_schedule_cannot_override_native_selected_week_or_time_window(self):
        name = checker.PAUSED_SCHEDULE_SEARCH
        inputs = staged_evidence("AE")
        rows = [schedule_row("AE", day, index) for index, day in enumerate(DAYS, start=1)]
        for label, observed, original in (
            ("missing selected row", "19:03:45", rows[:-1]),
            ("before action window", "18:59:59", rows),
            ("after observation", "19:04:01", rows),
        ):
            with self.subTest(label=label):
                inputs[name] = schedule_capture(*original)
                inputs[name]["observed_at_utc"] = utc(observed)
                approved, pins = self.make_review(inputs)
                self.assertEqual(self.report(approved)["prelaunch"]["paused_ads"]["status"], "HOLD")
                with self.assertRaises(ValueError):
                    checker.verify_archived_stage(inputs, pins, not_before=checker.instant(utc("19:00:00")),
                                                  now=self.now)

    def test_business_release_requires_current_ads_automation_evidence(self):
        inputs = self.full_prelaunch_fixture()
        del inputs[checker.AUTOMATION_DOCUMENT]
        approved, _ = self.make_review(inputs, scope="business")
        report = self.report(approved)
        self.assertEqual(report["prelaunch"]["ads_automation"], {
            "status": "HOLD", "reason": "REVIEWED_INPUT_REQUIRED", "missing": ["ads_automation"],
        })
        self.assertFalse(report["prelaunch_evidence_matched"])

    def test_business_automation_accepts_reviewed_native_scope_and_holds_a_conflicting_api_result(self):
        inputs = self.full_prelaunch_fixture()
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["ads_automation"]["status"], "MATCHED")
        enabled = subscription_capture(subscription("KEYWORD", "ENABLED", "6"))
        enabled["observed_at_utc"] = utc("19:46:00")
        inputs[checker.SUBSCRIPTION_SEARCH] = enabled
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["ads_automation"]["status"], "HOLD")
        enabled["pages"][0]["response"]["results"][0]["recommendationSubscription"]["status"] = "PAUSED"
        approved, _ = self.make_review(inputs, scope="business")
        accepted = self.report(approved)["prelaunch"]["ads_automation"]
        self.assertTrue(accepted["evidence"]["subscription_search_matched"])
        links = manager_capture(manager_link("1234567890", "1", "ACTIVE"))
        links["observed_at_utc"] = utc("19:46:00")
        inputs[checker.MANAGER_LINK_SEARCH] = links
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["ads_automation"]["status"], "HOLD")
        inputs[checker.AUTOMATION_DOCUMENT]["reviewed_direct_manager_ids"] = ["1234567890"]
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["ads_automation"]["status"], "MATCHED")
        inputs[checker.AUTOMATION_DOCUMENT]["automation"]["manager_automation_with_launch_control"] = 1
        approved, _ = self.make_review(inputs, scope="business")
        self.assertEqual(self.report(approved)["prelaunch"]["ads_automation"]["status"], "HOLD")

    def test_business_pending_projections_still_hold_same_transaction_across_routes(self):
        inputs = staged_evidence("AE", "IN")
        names = ("provider_paid_evidence", "india_provider_paid_evidence")
        for name in names:
            inputs[name] = {"receipt": {"transaction_id_sha256": "8" * 64}}
        pending = {"status": "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION",
                   "paid_receipt_projection_matched": True, "genuine_paid_receipt_matched": False}
        with patch.object(checker, "postlaunch_section", return_value=pending):
            approved, _ = self.make_review(inputs, scope="business")
            duplicate = self.report(approved)
            inputs[names[1]]["receipt"]["transaction_id_sha256"] = "9" * 64
            approved, _ = self.make_review(inputs, scope="business")
            independent = self.report(approved)
        for key in ("postlaunch", "india_english_postlaunch"):
            self.assertEqual(duplicate[key], {"status": "HOLD", "reason": "SAME_TRANSACTION_ACROSS_PAID_ROUTES"})
            self.assertEqual(independent[key], pending)

    def test_no_conversion_diagnostics_remain_available_before_delivery(self):
        release = checker.PHONE_RELEASE
        documents = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(documents)
        del documents["candidate_delivery"]
        documents["hosted_cutover"]["candidate_delivery_sha256"] = None
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            approved, _ = self.make_review(documents, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["status"], "HOLD")
            self.assertEqual(report["prelaunch"]["hosted_routes"]["missing"], ["candidate_delivery"])
            self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "HOLD")
            diagnostics = report["measurement_diagnostics"]
            for name in ("hosted_route_and_privacy", "measurement_configuration", "provider_action_health"):
                self.assertEqual(diagnostics[name]["status"], "MATCHED")
            self.assertEqual(set(diagnostics["measurement_configuration"]["evidence"]["configured_routes"]),
                             {checker.UAE})
            self.assertEqual(set(diagnostics["measurement_configuration"]["evidence"][
                "replayed_grant_har_sha256_by_route"]), {checker.UAE})
            self.assertFalse(diagnostics["delivery_verified"])
            self.assertFalse(diagnostics["conversion_delivery_verified"])
            self.assertFalse(diagnostics["activation_authorized"])
            self.assertEqual(report["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
            self.assert_no_authority(report)

            for key, replacement in (("conversion_requests", 1),
                                     ("consent", dict(hosted_review.ADS_ONLY_CONSENT, analytics_storage="granted"))):
                with self.subTest(key=key):
                    invalid = deepcopy(documents)
                    invalid["hosted_measurement_checks"]["routes"][checker.UAE]["granted_ads_transport"][key] = replacement
                    approved, _ = self.make_review(invalid, scope="business", release=release)
                    diagnostics = self.report(approved)["measurement_diagnostics"]
                    self.assertEqual(diagnostics["measurement_configuration"]["status"], "HOLD")
                    self.assertEqual(diagnostics["provider_action_health"]["status"], "HOLD")

            documents["provider_action_health"]["summary_tracking_status"] = "Misconfigured"
            approved, _ = self.make_review(documents, scope="business", release=release)
            diagnostics = self.report(approved)["measurement_diagnostics"]
            self.assertEqual(diagnostics["measurement_configuration"]["status"], "MATCHED")
            self.assertEqual(diagnostics["provider_action_health"]["status"], "HOLD")

    def test_business_replays_inherited_assets_and_checks_the_reviewer_binding(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        asset_document = checker.INHERITED_ASSETS_DOCUMENT
        asset_pin = docs["authority"]["ads_review"]["inherited_assets_sha256"]
        self.assertEqual(asset_pin, pins[asset_document])
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            approved, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["inherited_ad_assets"]["status"], "MATCHED")
            self.assertEqual(report["prelaunch"]["owner_staff_market_and_review"]["status"], "MATCHED")
            self.assertEqual(self.report(approved, now=NEXT_DAY_PAID_REVIEW)["postlaunch"]["status"],
                             "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION")

            missing = {key: document for key, document in docs.items() if key != asset_document}
            approved, _ = self.make_review(missing, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["inherited_ad_assets"]["missing"], [asset_document])
            self.assertEqual(report["postlaunch"]["missing"], [asset_document])
            self.assertFalse(report["prelaunch_evidence_matched"])

            self.assertNotEqual(self.add_inherited_assets(docs, linked=True), asset_pin)
            approved, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["inherited_ad_assets"]["status"], "MATCHED")
            self.assertEqual(report["prelaunch"]["owner_staff_market_and_review"]["status"], "HOLD")
            self.assertEqual(self.report(approved, now=NEXT_DAY_PAID_REVIEW)["postlaunch"]["status"], "HOLD")
            self.assert_no_authority(report)

    def test_business_replays_the_same_inherited_asset_scope_after_serving_and_by_the_click(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        name = checker.SERVING_INHERITED_ASSETS_DOCUMENT
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            for variant, expected in (("before_ads", "HOLD"), ("after_click", "HOLD"), ("asset_drift", "HOLD"),
                                      ("before_click", "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION"),
                                      ("at_click", "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION")):
                with self.subTest(variant=variant):
                    candidate = deepcopy(docs)
                    if variant == "before_ads":
                        self.add_inherited_assets(candidate, serving_at=utc("19:48:00"))
                    elif variant == "asset_drift":
                        self.add_inherited_assets(candidate, serving_at=utc("19:48:03"), linked=True)
                    else:
                        observed = {"after_click": "2026-11-28T06:00:00.001Z",
                                    "before_click": "2026-11-28T05:59:59.999Z", "at_click": NEXT_DAY_PAID_CLICK}[variant]
                        candidate[name]["automated_asset_controls"]["captured_at_utc"] = observed
                    approved, candidate_pins = self.make_review(candidate, scope="business", release=release)
                    report = self.report(approved)
                    self.assertEqual(report["prelaunch"]["inherited_ad_assets"]["status"], "MATCHED")
                    if variant == "asset_drift":
                        staged = report["prelaunch"]["inherited_ad_assets"]["evidence"]
                        serving = checker.verify_inherited_assets(
                            candidate, candidate_pins, document_name=name,
                            not_before=checker.instant(utc("19:48:01")), now=checker.instant(utc("19:48:05")),
                        )
                        self.assertNotEqual(staged["effective_route_scope_sha256"], serving["effective_route_scope_sha256"])
                    archived = self.report(approved, now=NEXT_DAY_PAID_REVIEW)
                    self.assertEqual(archived["postlaunch"]["status"], expected)
                    self.assert_no_authority(archived)

    def test_business_replays_exact_serving_geography_after_group_readback_and_before_click(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        name = checker.SERVING_CAMPAIGN_DETAILS_DOCUMENT
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            for variant, expected in (("wrong_exclusion", "HOLD"), ("before_groups", "HOLD"), ("at_click", "HOLD"),
                                      ("after_click", "HOLD"), ("before_click", "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION")):
                with self.subTest(variant=variant):
                    candidate = deepcopy(docs)
                    exclusions = candidate[name]["geography"]["exclusions"]
                    if variant == "wrong_exclusion":
                        next(row for row in exclusions["rows"] if row["name"] == "Pakistan")["name"] = "France"
                    elif variant == "before_groups":
                        candidate[name]["campaigns"]["AE"]["captured_at_utc"] = "2026-11-27T19:47:59.999Z"
                    else:
                        exclusions["captured_at_utc"] = {
                            "at_click": "2026-11-28T06:00:00.000Z", "after_click": "2026-11-28T06:00:00.001Z",
                            "before_click": "2026-11-28T05:59:59.999Z",
                        }[variant]
                    approved, _ = self.make_review(candidate, scope="business", release=release)
                    report = self.report(approved)
                    self.assertEqual(report["prelaunch"]["paused_ads"]["status"], "MATCHED")
                    archived = self.report(approved, now=NEXT_DAY_PAID_REVIEW)
                    self.assertEqual(archived["postlaunch"]["status"], expected)
                    self.assert_no_authority(archived)

    def test_business_paid_click_must_be_inside_the_dubai_staffed_shift(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            for clicked_at, expected in (
                ("2026-11-27T19:48:05Z", "HOLD"),
                ("2026-11-28T05:59:59Z", "HOLD"),
                (NEXT_DAY_PAID_CLICK, "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION"),
                ("2026-11-28T14:59:59Z", "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION"),
                ("2026-11-28T15:00:00Z", "HOLD"),
            ):
                with self.subTest(clicked_at=clicked_at):
                    self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=clicked_at)
                    approved, _ = self.make_review(docs, scope="business", release=release)
                    report = self.report(approved, now=checker.instant(clicked_at) + timedelta(minutes=2))
                    self.assertEqual(report["postlaunch"]["status"], expected)
                    self.assert_no_authority(report)

    def test_business_replays_original_serving_schedule_from_settings_through_next_day_click(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        name = checker.SERVING_SCHEDULE_SEARCH
        settings_name = checker.SERVING_SCOPE_DOCUMENTS[0]
        settings_at = checker.instant(docs[settings_name]["captured_at_utc"])
        click_at = checker.instant(NEXT_DAY_PAID_CLICK)
        self.assertEqual(
            checker.verify_original_serving_schedule(docs, pins, settings_at=settings_at, click_at=click_at),
            click_at,
        )
        for variant in ("before_settings", "after_click", "wrong_parent", "inactive_slot", "missing_slot"):
            with self.subTest(variant=variant):
                capture = deepcopy(docs[name])
                response = capture["pages"]["schedule"][0]["response"]
                if variant == "before_settings":
                    capture["observed_at_utc"] = utc("19:47:29")
                elif variant == "after_click":
                    capture["observed_at_utc"] = "2026-11-28 06:00:01 UTC"
                elif variant == "wrong_parent":
                    response["results"][0]["campaign"]["status"] = "PAUSED"
                elif variant == "inactive_slot":
                    response["results"][0]["campaignCriterion"]["status"] = "REMOVED"
                else:
                    response["results"].pop()
                    response["totalResultsCount"] = str(len(response["results"]))
                candidate = {**docs, name: capture}
                candidate_pins = {**pins, name: self.write(name, capture)}
                with self.assertRaises(ValueError):
                    checker.verify_original_serving_schedule(candidate, candidate_pins,
                                                              settings_at=settings_at, click_at=click_at)

        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            approved, _ = self.make_review(docs, scope="business", release=release)
            good = self.report(approved, now=NEXT_DAY_PAID_REVIEW)
            self.assertEqual(good["postlaunch"]["status"], "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION")
            self.assert_no_authority(good)

            response = docs[name]["pages"]["schedule"][0]["response"]
            response["results"][0]["campaignCriterion"]["adSchedule"]["endHour"] = 18
            approved, _ = self.make_review(docs, scope="business", release=release)
            drift = self.report(approved, now=NEXT_DAY_PAID_REVIEW)
            self.assertEqual(drift["postlaunch"], {
                "status": "HOLD", "reason": "INCONSISTENT_OR_OUT_OF_SCOPE_EVIDENCE",
            })
            self.assert_no_authority(drift)

    def test_full_release_holds_without_pinned_capacity_or_below_the_target(self):
        inputs = self.full_prelaunch_fixture()
        capacity = inputs.pop("staffing_capacity")
        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        gate = result["prelaunch"]["owner_staff_market_and_review"]
        self.assertEqual(gate["status"], "HOLD")
        self.assertEqual(gate["missing"], ["staffing_capacity"])
        self.assert_no_authority(result)

        inputs["staffing_capacity"] = capacity
        capacity["receiver"]["supported_daily_enquiries"] = 344
        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        self.assertEqual(result["prelaunch"]["paused_ads"]["status"], "MATCHED")
        self.assertEqual(result["prelaunch"]["owner_staff_market_and_review"]["status"], "HOLD")
        self.assert_no_authority(result)

        capacity["receiver"]["supported_daily_enquiries"] = 345
        pin, _ = self.make_review(inputs)
        changed = self.root / "staffing_capacity.json"
        changed.write_bytes(changed.read_bytes() + b" ")
        result = self.report(pin)
        self.assertEqual(result["input_failures"]["staffing_capacity"], "MISSING_CHANGED_OR_UNREADABLE")
        self.assertEqual(result["prelaunch"]["owner_staff_market_and_review"]["status"], "HOLD")
        self.assert_no_authority(result)

    def test_all_real_sections_join_one_canonical_fixture_on_the_same_reviewed_bytes(self):
        inputs = self.full_prelaunch_fixture()
        coverage = inputs["authority"]["staffing"]["coverage_by_route"]
        scope_pin = inputs["ads_staged"]["scope_sha256"]
        pin, _ = self.make_review(inputs)
        result = self.report(pin)
        self.assertEqual({key: gate["status"] for key, gate in result["prelaunch"].items()},
                         dict.fromkeys(result["prelaunch"], "MATCHED"))
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertFalse(result["prelaunch_evidence_matched"])
        self.assert_no_authority(result)

        inventory = inputs.pop(checker.NEGATIVE_INVENTORY_DOCUMENT)
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["keyword_urls"]["missing"], [checker.NEGATIVE_INVENTORY_DOCUMENT])
        inputs[checker.NEGATIVE_INVENTORY_DOCUMENT] = inventory
        inventory["account"].update(total=1, rows={"190000000001": {
            "text": "synthetic off-plan query", "match_type": "EXACT",
        }})
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["keyword_urls"]["status"], "HOLD")
        inventory["account"].update(total=0, rows={})

        goals = inputs[checker.CONVERSION_GOAL_DOCUMENT]
        row = goals["requests"]["campaign_goals"][0]["response"]["results"][0]
        goal_name = APPROVED_ACTION_NAME.split("/conversionActions/")[0] + "/customConversionGoals/910"
        row["conversionGoalCampaignConfig"].update(goalConfigLevel="CAMPAIGN", customConversionGoal=goal_name)
        row["customConversionGoal"] = {"resourceName": goal_name, "status": "ENABLED",
                                       "conversionActions": [APPROVED_ACTION_NAME]}
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["conversion_goal_selection"]["status"], "HOLD")
        inputs[checker.CONVERSION_GOAL_DOCUMENT] = goal_capture_fixture(inputs["ads_scope"], scope_pin, utc("19:04:15"))

        ga4 = inputs[checker.GA4_IMPORT_DOCUMENT]["requests"]["ga4_import_actions"][0]["response"]
        ga4.update(totalResultsCount="1", results=[{"conversionAction": {
            "resourceName": f"{SELF}/conversionActions/901", "id": "901", "ownerCustomer": SELF,
            "status": "ENABLED", "type": "GOOGLE_ANALYTICS_4_GENERATE_LEAD",
            "googleAnalytics4Settings": {"propertyId": OWNED_PROPERTY_ID, "eventName": "generate_lead"},
        }}])
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["conversion_goal_selection"]["status"], "MATCHED")
        self.assertEqual(held["ga4_imports"]["status"], "HOLD")
        inputs[checker.GA4_IMPORT_DOCUMENT] = ga4_capture_fixture(inputs["ads_scope"], scope_pin, utc("19:04:15"))

        sunday = coverage[checker.UAE]["weekly_coverage"]["Sunday"]
        authority = inputs["authority"]
        sunday[0]["end"] = "18:59"
        inputs["staffing_capacity"] = capacity_fixture(authority, self.write("authority", authority))
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["owner_staff_market_and_review"]["status"], "HOLD")
        self.assertEqual(held["owner_staff_market_and_review"]["reason"], "INCONSISTENT_OR_OUT_OF_SCOPE_EVIDENCE")
        sunday[0]["end"] = "19:00"
        inputs["staffing_capacity"] = capacity_fixture(authority, self.write("authority", authority))

        cutover = inputs["hosted_cutover"]
        preimage = cutover.pop("installed_preimage")
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["hosted_routes"]["status"], "HOLD")
        self.assertEqual(held["measurement_configuration"]["reason"], "PREREQUISITE_EVIDENCE_HELD")
        cutover["installed_preimage"] = preimage

        delivery = inputs["candidate_delivery"]
        accepted_at = delivery["receipt"]["accepted_at_utc"]
        delivery["receipt"]["accepted_at_utc"] = "2026-11-27T19:37:59Z"
        self.bind_hosted(inputs, scope_pin)
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["hosted_routes"]["status"], "HOLD")
        self.assertEqual(held["measurement_configuration"]["reason"], "PREREQUISITE_EVIDENCE_HELD")
        delivery["receipt"]["accepted_at_utc"] = accepted_at
        self.bind_hosted(inputs, scope_pin)

        surfaces = inputs[checker.DISCOVERY_DOCUMENT]["routes"][checker.UAE]["surfaces"]
        rss = surfaces["rss"]
        surfaces["rss"] = {**rss, "paid_url_matches": 1}
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["hosted_routes"]["status"], "MATCHED")
        self.assertEqual(held["public_discovery"]["status"], "HOLD")
        surfaces["rss"] = rss

        capture = inputs[checker.KEYWORD_URL_DOCUMENTS[0]]
        view = next(iter(capture["positive_keyword_views"].values()))
        saved_rows, saved_total = view["rows"], view["total"]
        view.update(rows={}, total=0)
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["keyword_urls"]["status"], "HOLD")
        view.update(rows=saved_rows, total=saved_total)

        capture["customer"]["auto_tagging_enabled"] = False
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["measurement_configuration"]["status"], "MATCHED")
        self.assertEqual(held["keyword_urls"]["status"], "HOLD")
        capture["customer"]["auto_tagging_enabled"] = True

        health = inputs.pop(checker.PROVIDER_HEALTH_DOCUMENT)
        pin, _ = self.make_review(inputs)
        self.assertEqual(self.report(pin)["prelaunch"]["provider_action_health"]["missing"],
                         [checker.PROVIDER_HEALTH_DOCUMENT])
        inputs[checker.PROVIDER_HEALTH_DOCUMENT] = {**health, "summary_tracking_status": "Misconfigured"}
        pin, _ = self.make_review(inputs)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["measurement_configuration"]["status"], "MATCHED")
        self.assertEqual(held["provider_action_health"]["status"], "HOLD")
        inputs[checker.PROVIDER_HEALTH_DOCUMENT] = health

        inputs["hosted_cutover"]["scope_sha256"] = "f" * 64
        pin, _ = self.make_review(inputs)
        held = self.report(pin)
        self.assertEqual(held["prelaunch"]["paused_ads"]["status"], "MATCHED")
        self.assertEqual(held["prelaunch"]["hosted_routes"]["status"], "HOLD")
        self.assertEqual(held["prelaunch"]["measurement_configuration"]["reason"], "PREREQUISITE_EVIDENCE_HELD")

    def test_phone_manifest_selects_its_own_prelaunch_evidence_without_authority(self):
        release = checker.PHONE_RELEASE
        inputs = self.full_prelaunch_fixture(release)
        pin, _ = self.make_review(inputs, release=release)
        result = self.report(pin)
        self.assertEqual(result["schema"], checker.PHONE_REPORT_SCHEMA)
        self.assertEqual(result["profile"], checker.PHONE_PROFILE)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertTrue(all(gate["status"] == "MATCHED" for gate in result["prelaunch"].values()))
        self.assertFalse(result["prelaunch_evidence_matched"])
        self.assert_no_authority(result)

        old_urls = deepcopy(inputs)
        review_name = checker.KEYWORD_URL_DOCUMENTS[1]
        capture_name = checker.KEYWORD_URL_DOCUMENTS[0]
        old_keywords = old_urls[review_name]
        old_keywords["schema"] = url_options.KEYWORD_REVIEW_SCHEMA
        for placement in old_keywords["groups"].values():
            del placement["locale"]
        old_urls[capture_name]["keyword_review_sha256"] = self.write(review_name, old_keywords)
        without_locales, _ = self.make_review(old_urls, release=release)
        gates = self.report(without_locales)["prelaunch"]
        self.assertEqual(gates["paused_ads"]["status"], "MATCHED")
        self.assertEqual(gates["keyword_urls"]["status"], "HOLD")

        legacy, _ = self.make_review(inputs)
        gates = self.report(legacy)["prelaunch"]
        for section in ("technical_archives", "hosted_routes", "owner_staff_market_and_review"):
            self.assertEqual(gates[section]["status"], "HOLD")
        inputs["technical_preflight"] = technical_receipt()
        crossed, _ = self.make_review(inputs, release=release)
        self.assertEqual(self.report(crossed)["prelaunch"]["technical_archives"]["status"], "HOLD")
        inputs["technical_preflight"] = technical_receipt(release)
        unreviewed, _ = self.make_review(inputs, scope="business", release=release)
        self.assertEqual(self.report(unreviewed)["prelaunch"]["technical_archives"]["status"], "HOLD")

    def test_successor_profile_keeps_exact_archive_and_no_new_authority(self):
        release = checker.WITHDRAWAL_REVIEW_RELEASE
        inputs = self.full_prelaunch_fixture(release)
        pin, _ = self.make_review(inputs, release=release)
        result = self.report(pin)
        self.assertEqual(result["schema"], checker.WITHDRAWAL_REPORT_SCHEMA)
        self.assertEqual(result["profile"], checker.WITHDRAWAL_PROFILE)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertTrue(all(gate["status"] == "MATCHED" for gate in result["prelaunch"].values()))
        self.assertFalse(result["prelaunch_evidence_matched"])
        self.assert_no_authority(result)

        inputs["hosted_route_receipt"]["forward_archive_sha256"] = checker.PHONE_RELEASE.forward_sha256
        self.bind_hosted(inputs, inputs["ads_staged"]["scope_sha256"])
        del inputs["technical_preflight"]["evidence_sha256"]["chrome_peer_invalidation"]
        pin, _ = self.make_review(inputs, release=release)
        held = self.report(pin)["prelaunch"]
        self.assertEqual(held["technical_archives"]["status"], "HOLD")
        self.assertEqual(held["hosted_routes"]["status"], "HOLD")

    def test_joined_profile_matches_all_prelaunch_fixture_sections_without_paid_event(self):
        release = checker.JOINED_RETRY_RELEASE
        inputs = self.full_prelaunch_fixture(release)
        pin, _ = self.make_review(inputs, release=release)
        result = self.report(pin)
        self.assertEqual(result["schema"], checker.JOINED_RETRY_REPORT_SCHEMA)
        self.assertEqual(result["profile"], checker.JOINED_RETRY_PROFILE)
        self.assertEqual(result["status"], "SYNTHETIC_FIXTURE_ONLY")
        self.assertEqual({name: gate["status"] for name, gate in result["prelaunch"].items()
                          if gate["status"] != "MATCHED"}, {})
        self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
        self.assert_no_authority(result)

    def test_joined_technical_roles_keep_same_version_hashes_separate(self):
        release = checker.JOINED_RETRY_RELEASE
        original = technical_receipt(release)
        result = checker.verify_technical(original, "e" * 64, True, release=release)
        roles = result["archive_roles"]
        self.assertEqual(roles["forward"]["version"], roles["immediate_inverse"]["version"])
        self.assertNotEqual(roles["forward"]["sha256"], roles["immediate_inverse"]["sha256"])
        self.assertEqual(roles["retained_installed_preimage"]["version"], "0.2.12")
        for role, changed in (
            ("forward", {"sha256": release.recovery_sha256}),
            ("immediate_inverse", {"requires_measurement_off": False}),
            ("immediate_inverse", {"base_archive_sha256": checker.WITHDRAWAL_REVIEW_RELEASE.forward_sha256}),
            ("retained_installed_preimage", {"sha256": release.recovery_sha256}),
        ):
            with self.subTest(role=role, changed=changed):
                payload = json.loads(json.dumps(original))
                payload["archives"][role].update(changed)
                with self.assertRaises(ValueError):
                    checker.verify_technical(payload, "e" * 64, True, release=release)
        with self.assertRaises(ValueError):
            checker.verify_technical(original, "e" * 64, False, release=release)

    def bind_native_gtm(self, docs, *, published=True, time="19:43:00"):
        observed_at = checker.instant(utc(time)).strftime("%Y-%m-%dT%H:%M:%SZ")
        docs.update(gtm_publication_fixture(observed_at, published=published))
        _, observation, capture = checker.GTM_PUBLICATION_DOCUMENTS
        config = docs["provider_configuration"]
        config["gtm"].update(
            source_evidence_sha256=self.write(observation, docs[observation]), observed_at_utc=observed_at,
        )
        config_pin = self.write("provider_configuration", config)
        docs["provider_configuration_receipt"]["configuration_sha256"] = config_pin
        docs["hosted_measurement_checks"]["provider_configuration_sha256"] = config_pin
        transport = docs["hosted_measurement_checks"]["routes"][checker.UAE]["granted_ads_transport"]
        transport["configuration_sha256"] = config_pin
        self.add_grant_capture(docs)
        docs[checker.PROVIDER_HEALTH_DOCUMENT]["configuration_sha256_by_route"][checker.UAE] = config_pin
        return self.write(capture, docs[capture])

    def bind_native_health(self, docs):
        health = docs[checker.PROVIDER_HEALTH_DOCUMENT]
        docs.update(native_health_captures(health))
        pins = {name: self.write(name, docs[name]) for name in checker.NATIVE_HEALTH_DOCUMENTS}
        health["source_evidence_sha256"] = native_pair_digest(pins)

    def test_business_release_and_paid_window_hold_if_exact_action_details_are_missing(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        capture_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release)
        del docs[DETAIL_DOCUMENT]
        pin, _ = self.make_review(docs, scope="business", release=release)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", capture_pin):
            report = self.report(pin)
        self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "MATCHED")
        for gate in (report["prelaunch"]["provider_action_health"], report["postlaunch"]):
            self.assertEqual(gate["status"], "HOLD")
            self.assertEqual(gate["missing"], [DETAIL_DOCUMENT])
        self.assert_no_authority(report)

    def test_business_phone_delivery_holds_a_repinned_receipt_with_the_wrong_event(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        pin, pins = self.make_review(docs, scope="business", release=release)
        self.assertEqual(self.report(pin)["prelaunch"]["hosted_routes"]["status"], "MATCHED")
        delivery = docs["candidate_delivery"]
        delivery["receipt"]["transaction_id_sha256"] = "7" * 64
        self.bind_hosted(docs, pins["ads_scope"])
        pin, _ = self.make_review(docs, scope="business", release=release)
        report = self.report(pin)
        self.assertEqual(report["prelaunch"]["hosted_routes"]["status"], "HOLD")
        self.assertEqual(report["prelaunch"]["public_discovery"]["reason"], "PREREQUISITE_EVIDENCE_HELD")
        self.assert_no_authority(report)

    def test_business_phone_requires_raw_native_gtm_publication_for_both_windows(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        pin, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release)
        pin, _ = self.make_review(docs, scope="business", release=release)
        report = self.report(pin)
        for section in (report["prelaunch"]["measurement_configuration"], report["postlaunch"]):
            self.assertEqual(section["missing"], sorted(checker.GTM_PUBLICATION_DOCUMENTS))
        self.assert_no_authority(report)

        for published, time, expected in ((False, "19:43:00", "HOLD"), (True, "19:37:00", "HOLD"),
                                          (True, "19:43:00", "MATCHED")):
            with self.subTest(published=published, time=time):
                capture_pin = self.bind_native_gtm(docs, published=published, time=time)
                pin, pins = self.make_review(docs, scope="business", release=release)
                self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
                pin, _ = self.make_review(docs, scope="business", release=release)
                with patch.object(hosted_review, "GTM_CAPTURE_SHA256", capture_pin):
                    report = self.report(pin)
                    archived = self.report(pin, now=NEXT_DAY_PAID_REVIEW)
                self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], expected)
                postlaunch = "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION" if expected == "MATCHED" else expected
                self.assertEqual(archived["postlaunch"]["status"], postlaunch)
                self.assert_no_authority(archived)

        unrecognized_capture = self.report(pin)
        self.assertEqual(unrecognized_capture["prelaunch"]["measurement_configuration"]["status"], "HOLD")
        self.assertEqual(self.report(pin, now=NEXT_DAY_PAID_REVIEW)["postlaunch"]["status"], "HOLD")

        paid = docs["provider_paid_evidence"]
        paid["provider"]["live_gtm_version"] = "3"
        docs["provider_paid_receipt"]["paid_sha256"] = self.write("provider_paid_evidence", paid)
        pin, _ = self.make_review(docs, scope="business", release=release)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", capture_pin):
            report = self.report(pin)
            archived = self.report(pin, now=NEXT_DAY_PAID_REVIEW)
        self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "MATCHED")
        self.assertEqual(archived["postlaunch"]["status"], "HOLD")
        self.assert_no_authority(archived)

    def test_business_grant_har_replays_in_measurement_diagnostics_and_paid_review(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        har_name, _ = checker.grant_documents(checker.UAE)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            approved, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "MATCHED")
            self.assertEqual(self.report(approved, now=NEXT_DAY_PAID_REVIEW)["postlaunch"]["status"],
                             "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION")

            missing = {name: value for name, value in docs.items() if name != har_name}
            approved, _ = self.make_review(missing, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["measurement_configuration"]["missing"], [har_name])
            self.assertEqual(report["postlaunch"]["missing"], [har_name])

            docs[har_name]["log"]["entries"][2]["response"]["_transferSize"] = 0
            projection = docs["hosted_measurement_checks"]["routes"][checker.UAE]["granted_ads_transport"]
            projection["source_evidence_sha256"] = self.write(har_name, docs[har_name])
            approved, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(approved)
            self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "HOLD")
            self.assertEqual(self.report(approved, now=NEXT_DAY_PAID_REVIEW)["postlaunch"]["status"], "HOLD")
            self.assert_no_authority(report)

            del docs["candidate_delivery"]
            approved, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(approved)
            diagnostic = report["measurement_diagnostics"]
            self.assertEqual(diagnostic["hosted_route_and_privacy"]["status"], "MATCHED")
            self.assertEqual(diagnostic["measurement_configuration"]["status"], "HOLD")
            self.assertFalse(diagnostic["activation_authorized"])

    def test_business_requires_original_hosted_documents_for_both_windows(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        capture_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release)
        del docs["hosted_anonymous_capture"]
        pin, _ = self.make_review(docs, scope="business", release=release)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", capture_pin):
            held = self.report(pin)
        for result in (held["prelaunch"]["hosted_routes"], held["postlaunch"]):
            self.assertEqual(result["status"], "HOLD")
            self.assertEqual(result["missing"], ["hosted_anonymous_capture"])
        self.assert_no_authority(held)

    def add_paid(self, docs, pins, route, budget, *, release=checker.R7_RELEASE, clicked_at="2026-11-27T19:48:05Z",
                 settings_at=utc("19:47:30"), children_at=utc("19:48:00"), budget_at=utc("19:48:02")):
        india = route == checker.INDIA
        config = "india_provider_configuration" if india else "provider_configuration"
        outcome, paid = (checker.INDIA_POSTLAUNCH_DOCUMENTS if india else checker.POSTLAUNCH_DOCUMENTS)[2:]
        account = docs["ads_staged"]["account_id"]
        action_id = read_plan()[0]["accepted_conversion_policy"]["action_id"]
        ad = next(row for row in docs["ads_destination_review"]["ads"] if row["final_url"] == checker.SITE + route)
        bindings = {
            "route_path": route, "scope_sha256": pins["ads_scope"], "ads_staged_sha256": pins["ads_staged"],
            "ads_destination_review_sha256": pins["ads_destination_review"],
            "ads_destinations_sha256": pins["ads_destinations"],
        } if india else {}
        fixture = activation_fixture.OffplanActivationScopeTest()
        fixture.setUp()
        settings, groups, scope = fixture.fixture("serving", *docs["ads_scope"]["markets"])
        _, staged_groups, _ = fixture.fixture("staged", *scope["markets"])
        self.assertEqual(scope, docs["ads_scope"])
        settings["captured_at_utc"] = settings_at
        for capture in groups.values():
            capture["captured_at_utc"] = children_at
        settings_name, groups_name = checker.SERVING_SCOPE_DOCUMENTS
        original_captures = {settings_name: settings, groups_name: groups,
                             checker.STAGED_CHILDREN_DOCUMENT: staged_groups}
        docs.update(original_captures)
        pins.update({name: self.write(name, data) for name, data in original_captures.items()})
        keyword_snapshot = deepcopy(docs["ads_staged_keywords"])
        keyword_snapshot["captured_at_utc"] = utc("19:48:00")
        for group, row in docs["ads_keyword_enablement"]["groups"].items():
            for criterion_id in row["enabled_criterion_ids"]:
                keyword_snapshot["groups"][group]["rows"][criterion_id]["status"] = "Enabled"
        docs[checker.SERVING_KEYWORD_DOCUMENT] = keyword_snapshot
        pins[checker.SERVING_KEYWORD_DOCUMENT] = self.write(checker.SERVING_KEYWORD_DOCUMENT, keyword_snapshot)
        serving = {**docs["ads_staged"], "stage": "serving", "earliest_readback_utc": min(settings_at, children_at),
                   "latest_readback_utc": max(settings_at, children_at),
                   "settings_capture_sha256": pins[settings_name],
                   "enabled_daily_budget_aed": budget}
        click_link = {"click_id_kind": "gclid", "click_id_sha256": "4" * 64}
        transaction = {"transaction_id_sha256": "6" * 64}
        click_time = checker.instant(clicked_at)

        def later(seconds):
            return (click_time + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")

        paid_data = {
            **bindings, "schema": "bsre.offplan.genuine-paid-receipt.v1", "configuration_sha256": pins[config],
            "paid_click": {
                **click_link, **{key: ad[key] for key in ("campaign_id", "ad_group_id", "ad_id")},
                "url": ad["final_url"], "account": account, "clicked_at_utc": clicked_at,
                "provenance": "AUTHENTICATED_GOOGLE_ADS_PAID_CLICK_READBACK",
                "observed_at_utc": later(85), "source_evidence_sha256": "3" * 64,
            },
            "receipt": {
                **click_link, **transaction, "url": ad["final_url"],
                "page_id": checker.INDIA_PAGE_ID if india else checker.CANONICAL_PAGE_ID,
                "record_kind": "GENUINE_ENQUIRY", "measurement_eligible": True,
                "archive_sha256": release.forward_sha256, "replayed": False,
                "accepted_at_utc": later(10), "provenance": "VERIFIED_SIGNED_INTAKE_RECEIPT",
                "observed_at_utc": later(86), "source_evidence_sha256": "5" * 64,
            },
            "provider": {
                **click_link, **transaction, "account": account, "action_id": action_id,
                "destination_sha256": DESTINATION_SHA256, "live_gtm_version": checker.FIXTURE_GTM_VERSION,
                "conversion_at_utc": later(77),
                "provenance": "AUTHENTICATED_GOOGLE_ADS_ATTRIBUTION_AND_DEDUPLICATION",
                "observed_at_utc": later(87), "source_evidence_sha256": "7" * 64,
                "producer": "NATIVE_WEBSITE_ACTION", "attributed_count": 1, "duplicate_count": 0,
            },
        }
        pins["ads_serving"] = self.write("ads_serving", serving)
        pins[paid] = self.write(paid, paid_data)
        staged_ads_name, serving_ads_name = checker.SERVING_AD_CAPTURES
        staged_ads = staged_evidence(*scope["markets"], include_ad_capture=True)[staged_ads_name]
        serving_ads = deepcopy(staged_ads)
        serving_ads.update(stage="serving", activation_sha256=pins["ads_serving"],
                           staged_ad_receipt_sha256=pins["ads_destinations"])
        reviewed_ads = {row["ad_id"] for row in docs["ads_destination_review"]["ads"]}
        serving_ads_at = utc("19:48:01")
        for view in serving_ads["views"]:
            view["captured_at_utc"] = serving_ads_at
            for row in view["ads"]:
                if row["ad_id"] in reviewed_ads:
                    row["explicit_status"] = "Enabled"
        ads_captures = {staged_ads_name: staged_ads, serving_ads_name: serving_ads}
        docs.update(ads_captures, ads_serving=serving)
        pins.update({name: self.write(name, data) for name, data in ads_captures.items()})
        docs["ads_serving_destinations"] = ad_destinations.verify(
            serving_ads, docs["ads_destination_review"], docs["ads_scope"], docs["ads_staged"], utc("19:47:00"),
            capture_sha256=pins[serving_ads_name], review_sha256=pins["ads_destination_review"],
            scope_sha256=pins["ads_scope"], staged_sha256=pins["ads_staged"], stage="serving",
            activation=serving, activation_sha256=pins["ads_serving"], staged_ad_capture=staged_ads,
            staged_ad_capture_sha256=pins[staged_ads_name], staged_ad_receipt=docs["ads_destinations"],
            staged_ad_receipt_sha256=pins["ads_destinations"], now=checker.instant(serving_ads_at),
        )
        docs[paid] = paid_data
        docs[outcome] = {
            **bindings, "status": "MATCHED_GENUINE_PAID_RECEIPT_EVIDENCE", "configuration_evidence_matched": True,
            "paid_attribution_evidence_matched": True, "configuration_sha256": pins[config],
            "paid_sha256": pins[paid], "provider_independently_checked": False,
            "launch_ready": False, "activation_authorized": False,
        }
        serving_budgets = deepcopy(docs["ads_budget_assignments"])
        serving_budgets.update(settings_capture_sha256=serving["settings_capture_sha256"],
                               observed_at_utc=budget_at)
        enabled = {row["campaign_id"] for row in docs["ads_scope"]["markets"].values()}
        capture = native_budget_fixture(serving_budgets, enabled_ids=enabled)
        docs[checker.SERVING_BUDGET_DOCUMENT] = serving_budgets
        docs[checker.SERVING_BUDGET_SEARCH] = capture
        pins[checker.SERVING_BUDGET_SEARCH] = self.write(checker.SERVING_BUDGET_SEARCH, capture)
        pins[checker.SERVING_BUDGET_DOCUMENT] = self.write(checker.SERVING_BUDGET_DOCUMENT, serving_budgets)
        rows = [schedule_row(country, day, index, parent_status="ENABLED")
                for country in scope["markets"] for index, day in enumerate(DAYS, start=1)]
        schedule = schedule_capture(*rows, serving=True)
        schedule["observed_at_utc"] = click_time.strftime(checker.CAPTURE_TIME_FORMAT)
        docs[checker.SERVING_SCHEDULE_SEARCH] = schedule
        pins[checker.SERVING_SCHEDULE_SEARCH] = self.write(checker.SERVING_SCHEDULE_SEARCH, schedule)
        if checker.INHERITED_ASSETS_DOCUMENT in docs:
            pins[checker.SERVING_INHERITED_ASSETS_DOCUMENT] = self.add_inherited_assets(docs, serving_at=utc("19:48:03"))
            details_name = checker.SERVING_CAMPAIGN_DETAILS_DOCUMENT
            serving_details = deepcopy(docs["ads_campaign_details"])
            serving_details["settings_capture_sha256"] = pins[settings_name]
            for row in serving_details["campaigns"].values():
                row.update(status_display="Enabled", no_ads_running_banner=False, captured_at_utc="2026-11-27T19:48:01.699Z")
            serving_details["geography"]["locations"]["captured_at_utc"] = "2026-11-27T19:48:02.699Z"
            serving_details["geography"]["exclusions"]["captured_at_utc"] = "2026-11-27T19:48:02.757Z"
            docs[details_name] = serving_details
            pins[details_name] = self.write(details_name, serving_details)

    def test_paid_receipt_and_serving_scope_are_joined_separately(self):
        docs = staged_evidence("AE")
        _, pins = self.make_review(docs)
        self.add_keyword_urls(docs, pins)
        self.now = checker.instant(utc("19:50:00"))
        ads = verify_ads_evidence(docs, pins, not_before=checker.instant(utc("19:00:00")), now=self.now)
        pins["provider_configuration"] = "a" * 64
        self.add_paid(docs, pins, checker.UAE, 1000)
        configuration = {"configured_at": checker.instant(utc("19:43:00")),
                         "live_gtm_version": checker.FIXTURE_GTM_VERSION}
        self.assertEqual(checker.verify_postlaunch(docs, pins, ads, self.now, **configuration, require_native_budget=True),
                         {"supported_route": checker.UAE, "paid_receipt_projection_matched": True})
        incomplete_keywords = deepcopy(docs)
        enabled_group = next(iter(docs["ads_keyword_enablement"]["groups"]))
        enabled_criterion = docs["ads_keyword_enablement"]["groups"][enabled_group]["enabled_criterion_ids"][0]
        incomplete_keywords[checker.SERVING_KEYWORD_DOCUMENT]["groups"][enabled_group]["rows"][enabled_criterion]["status"] = "Paused"
        with self.assertRaisesRegex(ValueError, "ADS_KEYWORD_STATE_INVALID"):
            checker.verify_postlaunch(incomplete_keywords, pins, ads, self.now, **configuration)
        late_keywords = deepcopy(docs)
        late_keywords[checker.SERVING_KEYWORD_DOCUMENT]["captured_at_utc"] = "2026-11-27T19:48:05.001Z"
        with self.assertRaises(ValueError):
            checker.verify_postlaunch(late_keywords, pins, ads, self.now, **configuration)
        absent = dict(docs)
        del absent[checker.SERVING_BUDGET_SEARCH]
        with self.assertRaisesRegex(ValueError, "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"):
            checker.verify_postlaunch(absent, pins, ads, self.now, **configuration, require_native_budget=True)
        for name, key, value in (("ads_serving", "enabled_daily_budget_aed", 2500),
                                 ("ads_serving", "earliest_readback_utc", utc("19:46:59")),
                                 ("ads_serving_destinations", "stage", "rollback"),
                                 (checker.SERVING_BUDGET_DOCUMENT, "observed_at_utc", utc("19:46:59")),
                                 ("provider_paid_receipt", "configuration_sha256", "f" * 64)):
            altered = deepcopy(docs)
            altered[name][key] = value
            with self.assertRaises(ValueError):
                checker.verify_postlaunch(altered, pins, ads, self.now, **configuration)
        changed_budget = deepcopy(docs)
        assignment = changed_budget[checker.SERVING_BUDGET_DOCUMENT]["assignments"]["AE"]
        assignment["budget_resource_name"] = assignment["budget_resource_name"].rsplit("/", 1)[0] + "/999888777"
        with self.assertRaises(ValueError):
            checker.verify_postlaunch(changed_budget, pins, ads, self.now, **configuration)
        docs["provider_paid_evidence"]["paid_click"]["clicked_at_utc"] = "2026-11-27T19:46:00Z"
        with self.assertRaises(ValueError):
            checker.verify_postlaunch(docs, pins, ads, self.now, **configuration)

    def verify_serving_budget_window(self, **times):
        docs = staged_evidence("AE")
        _, pins = self.make_review(docs)
        self.add_keyword_urls(docs, pins)
        now = checker.instant(utc("19:50:00"))
        ads = verify_ads_evidence(docs, pins, not_before=checker.instant(utc("19:00:00")), now=now)
        pins["provider_configuration"] = "a" * 64
        self.add_paid(docs, pins, checker.UAE, 1000, **times)
        return checker.verify_postlaunch(
            docs, pins, ads, now, configured_at=checker.instant(utc("19:43:00")),
            live_gtm_version=checker.FIXTURE_GTM_VERSION, require_native_budget=True, require_original_scope=True,
        )

    def test_serving_budget_requires_search_at_or_after_bound_settings(self):
        with self.assertRaisesRegex(ValueError, "ADS_READBACK_WINDOW_INVALID"):
            self.verify_serving_budget_window(settings_at=utc("19:47:45"), children_at=utc("19:47:30"),
                                              budget_at=utc("19:47:40"))

    def test_serving_budget_rejects_search_after_paid_click(self):
        with self.assertRaisesRegex(ValueError, "ADS_READBACK_WINDOW_INVALID"):
            self.verify_serving_budget_window(budget_at=utc("19:48:06"))

    def test_serving_budget_accepts_search_at_paid_click_time(self):
        self.assertEqual(self.verify_serving_budget_window(budget_at=utc("19:48:05")),
                         {"supported_route": checker.UAE, "paid_receipt_projection_matched": True})

    def test_business_successor_rechecks_repinned_paid_provider_observations(self):
        release = checker.WITHDRAWAL_REVIEW_RELEASE
        docs = self.full_prelaunch_fixture(release)
        capture_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", capture_pin):
            pin, _ = self.make_review(docs, scope="business", release=release)
            report = self.report(pin)
            self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "MATCHED")
            self.assertEqual(self.report(pin, now=NEXT_DAY_PAID_REVIEW)["postlaunch"], {
                "status": "AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION", "supported_route": checker.UAE,
                "paid_receipt_projection_matched": True, "genuine_paid_receipt_matched": False,
            })
            for field, value in (
                ("account", "000-000-0000"),
                ("action_id", "1234567890"),
                ("destination_sha256", "f" * 64),
                ("provenance", "AUTHENTICATED_GOOGLE_ADS_AGGREGATE_ACTION_REPORT"),
                ("source_evidence_sha256", docs["provider_paid_evidence"]["receipt"]["source_evidence_sha256"]),
                ("click_id_sha256", "f" * 64),
                ("producer", "GA4_IMPORT"),
                ("attributed_count", 0),
                ("duplicate_count", 2),
            ):
                with self.subTest(field=field):
                    altered = deepcopy(docs)
                    paid = altered["provider_paid_evidence"]
                    paid["provider"][field] = value
                    altered["provider_paid_receipt"]["paid_sha256"] = self.write("provider_paid_evidence", paid)
                    pin, _ = self.make_review(altered, scope="business", release=release)
                    report = self.report(pin)
                    self.assertEqual(report["prelaunch"]["measurement_configuration"]["status"], "MATCHED")
                    archived = self.report(pin, now=NEXT_DAY_PAID_REVIEW)
                    self.assertEqual(archived["postlaunch"], {
                        "status": "HOLD", "reason": "INCONSISTENT_OR_OUT_OF_SCOPE_EVIDENCE",
                    })
                    self.assert_no_authority(archived)

    def test_business_requires_original_full_serving_scope(self):
        release = checker.WITHDRAWAL_REVIEW_RELEASE
        docs = self.full_prelaunch_fixture(release)
        gtm_pin = self.bind_native_gtm(docs)
        _, pins = self.make_review(docs, scope="business", release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release, clicked_at=NEXT_DAY_PAID_CLICK)
        settings_name, groups_name = checker.SERVING_SCOPE_DOCUMENTS
        with patch.object(hosted_review, "GTM_CAPTURE_SHA256", gtm_pin):
            for original in (*checker.SERVING_SCOPE_DOCUMENTS, *checker.KEYWORD_STATE_DOCUMENTS,
                             checker.SERVING_KEYWORD_DOCUMENT, checker.AUTOMATION_DOCUMENT,
                             *checker.SERVING_AD_CAPTURES, checker.SERVING_INHERITED_ASSETS_DOCUMENT,
                             checker.SERVING_CAMPAIGN_DETAILS_DOCUMENT, checker.SERVING_SCHEDULE_SEARCH):
                with self.subTest(missing=original):
                    omitted = {name: data for name, data in docs.items() if name != original}
                    approved, _ = self.make_review(omitted, scope="business", release=release)
                    result = self.report(approved)
                    self.assertEqual(result["postlaunch"], {
                        "status": "HOLD", "reason": "REVIEWED_INPUT_REQUIRED", "missing": [original],
                    })
                    if original in (checker.SERVING_INHERITED_ASSETS_DOCUMENT, checker.SERVING_CAMPAIGN_DETAILS_DOCUMENT):
                        self.assertEqual(result["prelaunch"]["inherited_ad_assets"]["status"], "MATCHED")
                        self.assertEqual(result["prelaunch"]["paused_ads"]["status"], "MATCHED")
                    self.assert_no_authority(result)
            unapproved = deepcopy(docs)
            unapproved["authority"]["independent_review"]["independence_verified"] = False
            approval, _ = self.make_review(unapproved, scope="business", release=release)
            held = self.report(approval, now=NEXT_DAY_PAID_REVIEW)
            self.assertEqual(held["postlaunch"]["status"], "HOLD")
            self.assert_no_authority(held)

        legacy_enabled = deepcopy(docs)
        settings = legacy_enabled[settings_name]
        legacy_row = settings["campaigns"][5]
        self.assertEqual(legacy_row["campaign_state"], "Paused")
        legacy_row["campaign_state"] = "Enabled"
        settings["observed_campaign_states"] = dict(Counter(row["campaign_state"] for row in settings["campaigns"]))
        repinned = dict(pins, **{settings_name: self.write(settings_name, settings)})
        legacy_enabled["ads_serving"]["settings_capture_sha256"] = repinned[settings_name]
        with self.assertRaisesRegex(ValueError, "Paused or removed state drift"):
            checker.verify_serving_scope(legacy_enabled, repinned, checker.instant(utc("19:47:00")), self.now)

        resale_enabled = deepcopy(docs)
        children = resale_enabled[groups_name]
        resale_id = read_plan()[0]["resale_ad_group_keep_paused"]
        resale = next(row for row in children["AE"]["ad_groups"] if row["ad_group_id"] == resale_id)
        resale["explicit_status"] = "Enabled"
        repinned = dict(pins, **{groups_name: self.write(groups_name, children)})
        with self.assertRaises(ValueError):
            checker.verify_serving_scope(resale_enabled, repinned, checker.instant(utc("19:47:00")), self.now)

        substituted_stage = deepcopy(docs)
        staged_name = checker.STAGED_CHILDREN_DOCUMENT
        children = substituted_stage[staged_name]
        children["AE"]["ad_groups"].reverse()
        repinned = dict(pins, **{staged_name: self.write(staged_name, children)})
        with self.assertRaises(ValueError):
            checker.verify_serving_scope(substituted_stage, repinned, checker.instant(utc("19:47:00")), self.now)

    def test_serving_ad_destination_replay_rejects_rewritten_evidence(self):
        docs = staged_evidence("AE")
        _, pins = self.make_review(docs)
        self.add_keyword_urls(docs, pins)
        pins["provider_configuration"] = "a" * 64
        self.add_paid(docs, pins, checker.UAE, 1000)
        observed_at = checker.instant(utc("19:49:00"))
        checker.replay_serving_destinations(docs, pins, observed_at)
        serving_ads_name = checker.SERVING_AD_CAPTURES[1]
        altered = deepcopy(docs[serving_ads_name])
        view = altered["views"][0]
        ad = view["ads"][0]
        ad["final_mobile_urls"] = [checker.SITE + "/enquire/resale/"]
        repinned = dict(pins, **{serving_ads_name: self.write(serving_ads_name, altered)})
        with self.assertRaisesRegex(ValueError, "final URL differs"):
            checker.replay_serving_destinations(dict(docs, **{serving_ads_name: altered}), repinned, observed_at)

        ad["final_mobile_urls"] = []
        view["ads"].append(dict(ad, ad_id="990000000999"))
        view["view_total"] += 1
        repinned = dict(pins, **{serving_ads_name: self.write(serving_ads_name, altered)})
        with self.assertRaisesRegex(ValueError, "Unexpected enabled ad"):
            checker.replay_serving_destinations(dict(docs, **{serving_ads_name: altered}), repinned, observed_at)

        malformed = dict(docs["ads_serving_destinations"], actual_serving_verified=0)
        with self.assertRaises(ValueError):
            checker.replay_serving_destinations(dict(docs, ads_serving_destinations=malformed), pins, observed_at)

    def test_phone_archived_review_preserves_genuine_paid_boundary(self):
        release = checker.PHONE_RELEASE
        docs = self.full_prelaunch_fixture(release)
        _, pins = self.make_review(docs, release=release)
        self.add_paid(docs, pins, checker.UAE, 1000, release=release)
        pin, _ = self.make_review(docs, release=release)
        report = self.report(pin)
        self.assertEqual(report["postlaunch"], {"status": "SYNTHETIC_FIXTURE_ONLY",
                                                "genuine_paid_receipt_matched": False})
        self.assert_no_authority(report)
        paid = docs["provider_paid_evidence"]
        for field, value in (("archive_sha256", checker.FORWARD_SHA256),
                             ("page_id", checker.INDIA_PAGE_ID),
                             ("transaction_id_sha256", checker.EXCLUDED_TEST_TRANSACTION_SHA256)):
            with self.subTest(field=field):
                original = paid["receipt"][field]
                paid["receipt"][field] = value
                if field == "transaction_id_sha256":
                    paid["provider"][field] = value
                docs["provider_paid_receipt"]["paid_sha256"] = self.write("provider_paid_evidence", paid)
                pin, _ = self.make_review(docs, release=release)
                self.assertEqual(self.report(pin)["postlaunch"]["status"], "HOLD")
                paid["receipt"][field] = original
                if field == "transaction_id_sha256":
                    paid["provider"][field] = original

    def test_india_postlaunch_uses_frozen_scope_even_after_dubai_midnight(self):
        cases = (
            (("IN",), (checker.INDIA,), checker.R7_RELEASE),
            (("AE", "IN"), (checker.UAE, checker.INDIA), checker.R7_RELEASE),
            (("IN",), (checker.INDIA,), checker.PHONE_RELEASE),
        )
        for countries, routes, release in cases:
            with self.subTest(countries=countries, release=release.forward_version):
                docs = staged_evidence(*countries)
                _, pins = self.make_review(docs, release=release)
                self.add_keyword_urls(docs, pins, release=release)
                docs[checker.CONVERSION_GOAL_DOCUMENT] = goal_capture_fixture(docs["ads_scope"], pins["ads_scope"],
                                                                            utc("19:04:15"))
                docs[checker.GA4_IMPORT_DOCUMENT] = ga4_capture_fixture(docs["ads_scope"], pins["ads_scope"], utc("19:04:15"))
                hosted, _, _ = hosted_fixture(*routes, release=release)
                hosted = json.loads(json.dumps(hosted).replace("2026-11-29", "2026-11-27"))
                hosted_pin = self.bind_hosted(hosted, pins["ads_scope"])
                for name, receipt in (checker.MEASUREMENT_DOCUMENTS[1:], checker.INDIA_MEASUREMENT_DOCUMENTS):
                    if name in hosted:
                        pins[name] = self.write(name, hosted[name])
                        hosted[receipt]["configuration_sha256"] = pins[name]
                hosted["india_provider_configuration_receipt"].update(
                    route_path=checker.INDIA, scope_sha256=pins["ads_scope"], ads_staged_sha256=pins["ads_staged"],
                    ads_destination_review_sha256=pins["ads_destination_review"],
                    ads_destinations_sha256=pins["ads_destinations"],
                )
                hosted["hosted_measurement_checks"].update(
                    published_privacy_sha256=self.write("published_privacy", hosted["published_privacy"]),
                    provider_configuration_sha256=pins.get("provider_configuration"),
                    india_provider_configuration_sha256=pins["india_provider_configuration"],
                )
                for path in routes:
                    config_name = "provider_configuration" if path == checker.UAE else "india_provider_configuration"
                    observation = hosted["hosted_measurement_checks"]["routes"][path]["granted_ads_transport"]
                    observation["configuration_sha256"] = pins[config_name]
                docs.update(hosted)
                docs[checker.DISCOVERY_DOCUMENT] = public_discovery(
                    pins["ads_scope"], hosted_pin, hosted["hosted_route_receipt"]["public_routes"], release=release,
                )
                docs[checker.PROVIDER_HEALTH_DOCUMENT] = healthy_provider(
                    {"account_id": docs["ads_scope"]["account_id"], "scope_sha256": pins["ads_scope"]},
                    {path: pins["provider_configuration" if path == checker.UAE else "india_provider_configuration"]
                     for path in routes},
                )
                self.add_paid(docs, pins, checker.INDIA, 1500 if "AE" in countries else 500, release=release)
                pin, _ = self.make_review(docs, release=release)
                self.now = checker.instant("2026-11-28T01:00:00Z")
                result = self.report(pin)
                self.assertEqual(result["prelaunch"]["paused_ads"]["status"], "HOLD")
                self.assertEqual(result["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
                self.assertEqual(result["india_english_postlaunch"],
                                 {"status": "SYNTHETIC_FIXTURE_ONLY", "genuine_paid_receipt_matched": False})
                self.assert_no_authority(result)

                keyword_capture = docs[checker.KEYWORD_URL_DOCUMENTS[0]]
                completed_at = keyword_capture["completed_at_utc"]
                for response_time in ("19:47:00", "19:48:00"):
                    keyword_capture["completed_at_utc"] = utc(response_time)
                    pin, _ = self.make_review(docs, release=release)
                    self.assertEqual(self.report(pin)["india_english_postlaunch"]["status"], "HOLD")
                keyword_capture["completed_at_utc"] = completed_at

                discovery = docs[checker.DISCOVERY_DOCUMENT]
                for observed in ("2026-11-27T19:47:00Z", "2026-11-27T19:48:00Z"):
                    discovery["observed_at_utc"] = observed
                    pin, _ = self.make_review(docs, release=release)
                    self.assertEqual(self.report(pin)["india_english_postlaunch"]["status"], "HOLD")
                discovery["observed_at_utc"] = "2026-11-27T19:44:00Z"

                no_paid = {name: data for name, data in docs.items() if name not in checker.INDIA_POSTLAUNCH_DOCUMENTS[2:]}
                pin, _ = self.make_review(no_paid, release=release)
                waiting = self.report(pin)
                self.assertEqual(waiting["postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")
                self.assertEqual(waiting["india_english_postlaunch"]["status"], "AWAITING_GENUINE_PAID_EVIDENCE")

                health = docs.pop(checker.PROVIDER_HEALTH_DOCUMENT)
                pin, _ = self.make_review(docs, release=release)
                self.assertEqual(self.report(pin)["india_english_postlaunch"]["missing"],
                                 [checker.PROVIDER_HEALTH_DOCUMENT])
                docs[checker.PROVIDER_HEALTH_DOCUMENT] = health

                if "AE" in countries:
                    incomplete = {name: data for name, data in docs.items() if name != "provider_configuration_receipt"}
                    pin, _ = self.make_review(incomplete, release=release)
                    self.assertEqual(self.report(pin)["india_english_postlaunch"]["missing"],
                                     ["provider_configuration_receipt"])

                    both_paid = deepcopy(docs)
                    self.add_paid(both_paid, pins, checker.UAE, 1500, release=release)
                    pin, _ = self.make_review(both_paid, release=release)
                    report = self.report(pin)
                    for key in ("postlaunch", "india_english_postlaunch"):
                        self.assertEqual(report[key], {
                            "status": "HOLD", "reason": "SAME_TRANSACTION_ACROSS_PAID_ROUTES",
                        })

                    india_paid = both_paid["india_provider_paid_evidence"]
                    for key in ("paid_click", "receipt", "provider"):
                        india_paid[key]["click_id_sha256"] = "8" * 64
                    for key in ("receipt", "provider"):
                        india_paid[key]["transaction_id_sha256"] = "9" * 64
                    india_paid["receipt"]["source_evidence_sha256"] = "a" * 64
                    both_paid["india_provider_paid_receipt"]["paid_sha256"] = self.write(
                        "india_provider_paid_evidence", india_paid)
                    pin, _ = self.make_review(both_paid, release=release)
                    report = self.report(pin)
                    for key in ("postlaunch", "india_english_postlaunch"):
                        self.assertEqual(report[key], {
                            "status": "SYNTHETIC_FIXTURE_ONLY", "genuine_paid_receipt_matched": False,
                        })
                    self.assert_no_authority(report)

                receipt = docs["india_provider_paid_receipt"]
                receipt["ads_destination_review_sha256"] = "f" * 64
                pin, _ = self.make_review(docs, release=release)
                self.assertEqual(self.report(pin)["india_english_postlaunch"]["status"], "HOLD")
