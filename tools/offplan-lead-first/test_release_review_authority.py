"""Synthetic projections for the private off-plan authority evidence checker."""

from copy import deepcopy
from datetime import datetime, timezone
import json
import unittest

from check_staffed_schedules import DAYS, ZONE
from release_review_authority import (
    ADS_HOLD, AUTHORITY_DOCUMENTS, AUTHORITY_HOLD, AUTHORITY_SCHEMA, CAPACITY_HOLD, CAPACITY_SCHEMA,
    DAILY_ENQUIRY_TARGET, FIRST_CONTACT_MINUTES, INDEPENDENT_HOLD, ISSUER_HOLD,
    MARKET_HOLD, MATCHED, OWNER_HOLD, SCOPE_HOLD, STAFFING_HOLD, TIME_HOLD, verify_authority_evidence,
)
from release_review_common import FORWARD_SHA256, PHONE_RELEASE, RECOVERY_SHA256, R7_RELEASE


AE_PATH = "/enquire/off-plan/"
DE_EN_PATH = "/off-plan-dubai-en-de/"
DE_LOCAL_PATH = "/off-plan-dubai-de-de/"
NOT_BEFORE = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)
NOW = datetime(2026, 11, 30, 7, tzinfo=timezone.utc)


def shift(start="10:00", end="19:00", responder="private:synthetic-responder"):
    return {"start": start, "end": end, "responder_ref": responder, "coverage_ref": "private:synthetic-coverage"}


def capacity_fixture(authority, authority_sha256):
    staffing = authority["staffing"]
    return {
        **{key: authority[key] for key in ("account_id", "scope_sha256", "selected_average_daily_budget_aed",
                                         "observed_at_utc", "valid_until_utc")},
        "schema": CAPACITY_SCHEMA,
        "authority_sha256": authority_sha256,
        "schedule_receipt_sha256": staffing["schedule_receipt_sha256"],
        "daily_enquiry_target": DAILY_ENQUIRY_TARGET,
        "first_contact_target_minutes": FIRST_CONTACT_MINUTES,
        "review_ref": staffing["capacity_review_ref"],
        "staff": {"source": "OBSERVED_STAFF_REHEARSAL", "evidence_ref": "private:synthetic-staff-workload",
                  "supported_daily_enquiries": 350},
        "receiver": {"source": "AUTHENTICATED_MARKETING_RECEIVER", "evidence_ref": "private:synthetic-receiver-quota",
                     "supported_daily_enquiries": 345},
    }


def fixture(*, release=R7_RELEASE):
    ads = {
        "account_id": "synthetic-account",
        "scope_sha256": "a" * 64,
        "selected_markets": ["AE", "DE"],
        "routes": {
            AE_PATH: {"country": "AE", "locale": "en-AE"},
            DE_EN_PATH: {"country": "DE", "locale": "en-DE"},
            DE_LOCAL_PATH: {"country": "DE", "locale": "de-DE"},
        },
        "selected_average_daily_budget_aed": 1350,
    }
    pins = {"authority": "b" * 64, "staffing_capacity": "7" * 64, "ads_staged": "c" * 64,
            "ads_destinations": "d" * 64, "ads_schedule": "f" * 64, "ads_campaign_details": "8" * 64,
            "ads_keyword_enablement": "1" * 64, "ads_keyword_review": "2" * 64,
            "ads_staged_keywords": "3" * 64}
    authority = {
        **deepcopy(ads),
        "schema": AUTHORITY_SCHEMA,
        "forward_sha256": release.forward_sha256,
        "recovery_sha256": release.recovery_sha256,
        "observed_at_utc": "2026-11-30 06:30:00 UTC",
        "valid_until_utc": "2026-11-30T08:00:00Z",
        "owner": {
            "decision_ref": "private:synthetic-owner-decision",
            "identity_ref": "private:synthetic-owner",
            "decision": "CONDITIONAL_OFFPLAN_LAUNCH",
        },
        "independent_review": {
            "review_ref": "private:synthetic-review",
            "reviewer_ref": "private:synthetic-reviewer",
            "decision": "APPROVED",
            "independence_verified": True,
        },
        "staffing": {
            "coverage_by_route": {
                path: {
                    "locale": route["locale"],
                    "weekly_coverage": {day: [shift()] for day in DAYS},
                }
                for path, route in ads["routes"].items()
            },
            "time_zone": ZONE,
            "schedule_receipt_sha256": pins["ads_schedule"],
            "rehearsal_ref": "private:synthetic-rehearsal",
            "rehearsal_passed": True,
            "capacity_review_ref": "private:synthetic-capacity",
            "launch_coverage_verified": True,
        },
        "market_reviews": {
            market: {
                "factual_review_ref": "private:synthetic-facts",
                "regulatory_review_ref": "private:synthetic-applicability",
                "disclosure_review_ref": "private:synthetic-disclosure",
                "approved": True,
            }
            for market in ads["selected_markets"]
        },
        "ads_review": {
            "staged_receipt_sha256": pins["ads_staged"],
            "settings_capture_sha256": "e" * 64,
            "destination_receipt_sha256": pins["ads_destinations"],
            "campaign_details_sha256": pins["ads_campaign_details"],
            "keyword_enablement_sha256": pins["ads_keyword_enablement"],
            "keyword_review_sha256": pins["ads_keyword_review"],
            "staged_keyword_state_sha256": pins["ads_staged_keywords"],
            "inherited_assets_review_ref": "private:synthetic-assets",
            "negative_scope_review_ref": "private:synthetic-negatives",
            "url_override_review_ref": "private:synthetic-overrides",
            "effective_scope_verified": True,
        },
    }
    authority["market_reviews"]["AE"]["issuer"] = {
        "basis": "ISSUED_PERMIT",
        "evidence_ref": "private:synthetic-permit",
        "rsa_and_destination_format_verified": True,
    }
    ads["schedule_receipt_sha256"] = pins["ads_schedule"]
    ads["campaign_details_sha256"] = pins["ads_campaign_details"]
    ads["campaign_details_observed_at_utc"] = "2026-11-30T06:29:59.999Z"
    documents = {
        "authority": authority,
        "staffing_capacity": capacity_fixture(authority, pins["authority"]),
        "ads_staged": {"settings_capture_sha256": "e" * 64, "latest_readback_utc": "2026-11-30 06:15:00 UTC"},
        "ads_destinations": {"latest_ad_readback_utc": "2026-11-30 06:20:00 UTC"},
        "ads_schedule": {"weekly_detail_evidence": {"captured_at_utc": "2026-11-30 06:25:00 UTC"}},
        "ads_staged_keywords": {"captured_at_utc": "2026-11-30T06:29:59.999Z"},
    }
    return documents, pins, ads


class AuthorityEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.documents, self.pins, self.ads = fixture()
        self.authority = self.documents["authority"]

    def verify(self, *, now=NOW, not_before=NOT_BEFORE):
        return verify_authority_evidence(self.documents, self.pins, self.ads, not_before=not_before, now=now)

    def held(self, reason):
        with self.assertRaises(ValueError) as error:
            self.verify()
        self.assertEqual(str(error.exception), reason)

    def test_matches_exact_scope_and_returns_no_private_records_or_authority(self):
        self.assertEqual(AUTHORITY_DOCUMENTS, ("authority", "staffing_capacity"))
        result = self.verify()
        self.assertEqual(result, {
            "status": MATCHED,
            "authority_sha256": self.pins["authority"],
            "capacity_evidence_sha256": self.pins["staffing_capacity"],
            "supported_daily_enquiries": 345,
            "reviewed_markets": 2,
            "covered_routes": 3,
            "independently_authenticated_here": False,
            "activation_authorized": False,
        })
        self.assertNotIn("synthetic", json.dumps(result))

    def test_phone_authority_matches_only_its_exact_pair_without_authorizing_activation(self):
        documents, pins, ads = fixture(release=PHONE_RELEASE)

        def verify():
            return verify_authority_evidence(documents, pins, ads, not_before=NOT_BEFORE, now=NOW,
                                             release=PHONE_RELEASE)

        result = verify()
        self.assertEqual(result["status"], MATCHED)
        self.assertEqual(result["reviewed_markets"], 2)
        self.assertEqual(result["covered_routes"], 3)
        self.assertIs(result["independently_authenticated_here"], False)
        self.assertIs(result["activation_authorized"], False)
        for field, stale in (("forward_sha256", FORWARD_SHA256), ("recovery_sha256", RECOVERY_SHA256)):
            authority = documents["authority"]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, SCOPE_HOLD):
                old = authority[field]
                try:
                    authority[field] = stale
                    verify()
                finally:
                    authority[field] = old

    def test_requires_a_pinned_projection(self):
        del self.pins["authority"]
        self.held(AUTHORITY_HOLD)

    def test_printable_reference_cannot_replace_pinned_capacity_evidence(self):
        data = self.documents.pop("staffing_capacity")
        self.authority["staffing"]["capacity_review_ref"] = "private:synthetic-344-no-review-artifact"
        self.held(CAPACITY_HOLD)
        self.documents["staffing_capacity"] = data
        self.held(CAPACITY_HOLD)
        self.authority["staffing"]["capacity_review_ref"] = data["review_ref"]
        del self.pins["staffing_capacity"]
        self.held(CAPACITY_HOLD)

    def test_each_lane_requires_actual_typed_support_at_the_daily_target(self):
        capacity = self.documents["staffing_capacity"]
        for lane in ("staff", "receiver"):
            accepted = capacity[lane]["supported_daily_enquiries"]
            for value in (344, "345", True):
                with self.subTest(lane=lane, value=value):
                    capacity[lane]["supported_daily_enquiries"] = value
                    self.held(CAPACITY_HOLD)
            capacity[lane]["supported_daily_enquiries"] = accepted
        self.assertEqual(self.verify()["supported_daily_enquiries"], 345)
        capacity["receiver"]["supported_daily_enquiries"] = 400
        self.assertEqual(self.verify()["supported_daily_enquiries"], 350)

    def test_capacity_must_be_bound_to_this_authority_account_scope_schedule_and_budget(self):
        capacity = self.documents["staffing_capacity"]
        for key, value in (("authority_sha256", "c" * 64), ("account_id", "synthetic-unrelated"),
                           ("scope_sha256", "c" * 64), ("schedule_receipt_sha256", "c" * 64),
                           ("selected_average_daily_budget_aed", 1351), ("daily_enquiry_target", 344),
                           ("first_contact_target_minutes", 31)):
            with self.subTest(key=key):
                old = capacity[key]
                capacity[key] = value
                self.held(CAPACITY_HOLD)
                capacity[key] = old

    def test_only_distinct_reviewed_actual_staff_and_receiver_sources_match(self):
        capacity = self.documents["staffing_capacity"]
        staff_source = capacity["staff"]["source"]
        capacity["staff"]["source"] = "SYNTHETIC_STAFF_MODEL"
        self.held(CAPACITY_HOLD)
        capacity["staff"]["source"] = staff_source
        receiver_source = capacity["receiver"]["source"]
        capacity["receiver"]["source"] = "OBSERVED_TRIGGER_CADENCE_ONLY"
        self.held(CAPACITY_HOLD)
        capacity["receiver"]["source"] = receiver_source
        capacity["receiver"]["evidence_ref"] = capacity["staff"]["evidence_ref"]
        self.held(CAPACITY_HOLD)

    def test_capacity_projection_must_be_current(self):
        self.documents["staffing_capacity"]["valid_until_utc"] = "2026-11-30T07:00:00Z"
        self.held(TIME_HOLD)

    def test_scope_and_package_drift_hold(self):
        for field, changed in (("scope_sha256", "f" * 64), ("account_id", "synthetic-unrelated"),
                               ("selected_markets", ["AE"]), ("selected_average_daily_budget_aed", 1351),
                               ("forward_sha256", RECOVERY_SHA256), ("recovery_sha256", FORWARD_SHA256)):
            with self.subTest(field=field):
                old = self.authority[field]
                self.authority[field] = changed
                self.held(SCOPE_HOLD)
                self.authority[field] = old
        self.authority["routes"][DE_EN_PATH]["locale"] = "de-DE"
        self.held(SCOPE_HOLD)

    def test_authority_projection_must_be_in_current_action_time_window(self):
        for field, changed in (("observed_at_utc", "2026-11-30 05:59:59 UTC"),
                               ("observed_at_utc", "2026-11-30 07:00:01 UTC"),
                               ("valid_until_utc", "2026-11-30T07:00:00Z"),
                               ("observed_at_utc", "2026-11-31 06:30:00 UTC")):
            with self.subTest(field=field, changed=changed):
                old = self.authority[field]
                self.authority[field] = changed
                self.held(TIME_HOLD)
                self.authority[field] = old

    def test_authority_projection_cannot_predate_directly_bound_ads_receipts(self):
        cases = (
            (self.documents["ads_staged"], "latest_readback_utc"),
            (self.documents["ads_destinations"], "latest_ad_readback_utc"),
            (self.documents["ads_schedule"]["weekly_detail_evidence"], "captured_at_utc"),
            (self.ads, "schedule_search_observed_at_utc"),
            (self.ads, "campaign_details_observed_at_utc"),
        )
        self.ads["schedule_search_observed_at_utc"] = self.authority["observed_at_utc"]
        self.ads["latest_readback_utc"] = "2026-11-30 06:45:00 UTC"
        for receipt, time_key in cases:
            with self.subTest(receipt=time_key):
                original = receipt[time_key]
                receipt[time_key] = "2026-11-30 06:30:01 UTC"
                self.held(TIME_HOLD)
                receipt[time_key] = self.authority["observed_at_utc"]
                self.assertEqual(self.verify()["status"], MATCHED)
                receipt[time_key] = original

    def test_owner_and_actual_independent_review_require_distinct_evidence(self):
        self.authority["owner"]["decision"] = "DRAFT"
        self.held(OWNER_HOLD)
        self.authority["owner"]["decision"] = "CONDITIONAL_OFFPLAN_LAUNCH"
        self.authority["independent_review"]["reviewer_ref"] = self.authority["owner"]["identity_ref"]
        self.held(INDEPENDENT_HOLD)

    def test_each_route_needs_coverage_and_passed_rehearsal(self):
        self.authority["staffing"]["rehearsal_passed"] = False
        self.held(STAFFING_HOLD)
        self.authority["staffing"]["rehearsal_passed"] = True
        del self.authority["staffing"]["coverage_by_route"][DE_LOCAL_PATH]
        self.held(STAFFING_HOLD)

    def test_stale_schedule_or_wrong_time_zone_holds(self):
        staffing = self.authority["staffing"]
        staffing["schedule_receipt_sha256"] = "0" * 64
        self.held(STAFFING_HOLD)
        staffing["schedule_receipt_sha256"] = self.pins["ads_schedule"]
        staffing["time_zone"] = "Europe/Berlin"
        self.held(STAFFING_HOLD)

    def test_v1_does_not_supply_current_staff_evidence(self):
        self.authority["schema"] = "bsre.offplan.current-release-authority.v1"
        self.held(AUTHORITY_HOLD)

    def test_route_coverage_must_use_the_reviewed_locale_and_cover_all_days(self):
        coverage = self.authority["staffing"]["coverage_by_route"][DE_LOCAL_PATH]
        coverage["locale"] = "en-DE"
        self.held(STAFFING_HOLD)
        coverage["locale"] = "de-DE"
        del coverage["weekly_coverage"]["Sunday"]
        self.held(STAFFING_HOLD)

    def test_gaps_or_invalid_shifts_hold(self):
        week = self.authority["staffing"]["coverage_by_route"][DE_LOCAL_PATH]["weekly_coverage"]
        for shifts in ([shift(end="10:15")],
                       [shift("10:00", "14:00"), shift("14:01", "19:00")],
                       [shift(start="9:45")],
                       [shift(responder="")]):
            with self.subTest(shifts=shifts):
                week["Monday"] = shifts
                self.held(STAFFING_HOLD)

    def test_split_shifts_can_cover_full_day(self):
        week = self.authority["staffing"]["coverage_by_route"][DE_LOCAL_PATH]["weekly_coverage"]
        week["Sunday"] = [shift("14:00", "20:00", "private:synthetic-afternoon"), shift("09:00", "14:00")]
        self.assertEqual(self.verify()["status"], MATCHED)

    def test_reviewed_market_disclosure_and_issuer_display_are_required(self):
        issuer = self.authority["market_reviews"]["AE"]["issuer"]
        issuer["basis"] = "WRITTEN_APPLICABILITY"
        self.assertEqual(self.verify()["status"], MATCHED)
        issuer["rsa_and_destination_format_verified"] = False
        self.held(ISSUER_HOLD)
        issuer["rsa_and_destination_format_verified"] = True
        del self.authority["market_reviews"]["DE"]["disclosure_review_ref"]
        self.held(MARKET_HOLD)

    def test_ads_effective_review_must_bind_the_receipts_and_underlying_settings(self):
        for field in ("staged_receipt_sha256", "settings_capture_sha256", "destination_receipt_sha256",
                      "campaign_details_sha256", "keyword_enablement_sha256", "keyword_review_sha256",
                      "staged_keyword_state_sha256"):
            with self.subTest(field=field):
                old = self.authority["ads_review"][field]
                self.authority["ads_review"][field] = "f" * 64
                self.held(ADS_HOLD)
                self.authority["ads_review"][field] = old
        self.authority["ads_review"]["negative_scope_review_ref"] = ""
        self.held(ADS_HOLD)

    def test_ads_review_cannot_use_other_campaign_details_or_predate_milliseconds(self):
        self.ads["campaign_details_sha256"] = "9" * 64
        self.held(ADS_HOLD)
        self.ads["campaign_details_sha256"] = self.pins["ads_campaign_details"]
        self.ads["campaign_details_observed_at_utc"] = "2026-11-30T06:30:00.001Z"
        self.held(TIME_HOLD)

    def test_ads_review_cannot_predate_frozen_keyword_state(self):
        self.documents["ads_staged_keywords"]["captured_at_utc"] = "2026-11-30T06:30:00.001Z"
        self.held(TIME_HOLD)

    def test_ads_review_orders_native_asset_evidence_to_the_millisecond(self):
        self.authority["ads_review"]["inherited_assets_sha256"] = "5" * 64
        assets = {"inherited_assets_sha256": "5" * 64, "latest_readback_utc": "2026-11-30T06:29:59.999Z"}
        result = verify_authority_evidence(self.documents, self.pins, self.ads, not_before=NOT_BEFORE, now=NOW,
                                           asset_evidence=assets)
        self.assertEqual(result["status"], MATCHED)
        assets["latest_readback_utc"] = "2026-11-30T06:30:00.001Z"
        with self.assertRaisesRegex(ValueError, TIME_HOLD):
            verify_authority_evidence(self.documents, self.pins, self.ads, not_before=NOT_BEFORE, now=NOW,
                                      asset_evidence=assets)


if __name__ == "__main__":
    unittest.main()
