"""Test read-only schedule replay with synthetic provider responses."""

from copy import deepcopy
from unittest import TestCase

from check_uae_activation_scope import timestamp
from check_staffed_schedules import DAYS
import official_ads_schedule_inventory as inventory


CUSTOMER = {"id": inventory.CUSTOMER}
OWNER = f"customers/{inventory.CUSTOMER}"
START = "2026-12-03 03:00:00 UTC"
NOW = timestamp("2026-12-03 03:05:00 UTC")
SCHEDULE_MASK = (
    "campaignCriterion.resourceName,campaignCriterion.criterionId,campaignCriterion.campaign,"
    "campaignCriterion.type,campaignCriterion.status,campaignCriterion.negative,campaignCriterion.bidModifier,"
    "campaignCriterion.adSchedule.dayOfWeek,campaignCriterion.adSchedule.startHour,"
    "campaignCriterion.adSchedule.startMinute,campaignCriterion.adSchedule.endHour,"
    "campaignCriterion.adSchedule.endMinute,customer.id,campaign.id,campaign.status"
)
IDS = inventory.campaign_ids()


def row(country, day, identity, status="ENABLED"):
    campaign = IDS[country]
    return {"customer": dict(CUSTOMER), "campaign": {"id": campaign, "status": "PAUSED"}, "campaignCriterion": {
        "resourceName": f"{OWNER}/campaignCriteria/{campaign}~{identity}",
        "criterionId": str(identity), "campaign": f"{OWNER}/campaigns/{campaign}", "type": "AD_SCHEDULE",
        "status": status, "bidModifier": 1, "adSchedule": {"dayOfWeek": day.upper(), "startHour": 10,
            "startMinute": "ZERO", "endHour": 19, "endMinute": "ZERO"},
    }}


def evidence(*rows):
    requests = inventory.prepare_requests()
    return {"schema": inventory.SCHEMA, "source": inventory.SOURCE, "account_id": inventory.ACCOUNT,
        "observed_at_utc": "2026-12-03 03:04:00 UTC", "changes_made": False, "pages": {
            "time_zone": [{"request": requests["time_zone"], "http_status": 200, "response": {
                "fieldMask": "customer.id,customer.timeZone", "totalResultsCount": "1",
                "results": [{"customer": {**CUSTOMER, "timeZone": "Asia/Dubai"}}],
            }}],
            "schedule": [{"request": requests["schedule"], "http_status": 200, "response": {
                "fieldMask": SCHEDULE_MASK, "totalResultsCount": str(len(rows)), "results": list(rows),
            }}],
        }}


class OriginalScheduleEvidenceTests(TestCase):
    def verify(self, capture):
        result = inventory.verify(capture, "a" * 64, START, now=NOW)
        self.assertIs(result["activation_authorized"], False)
        self.assertIs(result["staff_capacity_verified"], False)
        return {market["country"]: market["state"] for market in result["markets"]}

    def test_exact_week_for_all_five_and_historical_rows(self):
        rows = [row(country, day, n) for country in IDS for n, day in enumerate(DAYS, 1)]
        history = row("AE", "Monday", 8, status="REMOVED")
        history["campaignCriterion"]["adSchedule"]["endHour"] = 20
        result = self.verify(evidence(*rows, history))
        self.assertEqual(set(result.values()), {"EXACT_WEEK_MATCHED"})

    def test_zero_rows_are_unconfigured_but_time_zone_stays_required(self):
        capture = evidence()
        capture["pages"]["schedule"][0]["response"] = {"fieldMask": SCHEDULE_MASK}
        result = self.verify(capture)
        self.assertEqual(set(result.values()), {"NO_ENABLED_SCHEDULE_ROWS"})
        capture["pages"]["time_zone"][0]["response"]["results"][0]["customer"]["timeZone"] = "Europe/Berlin"
        with self.assertRaisesRegex(ValueError, "Advertiser time zone"):
            self.verify(capture)

    def test_does_not_accept_wrong_day_end_minutes_or_missing_neutral_bid(self):
        rows = [row("AE", day, n) for n, day in enumerate(DAYS, 1)]
        self.assertEqual(self.verify(evidence(*rows))["AE"], "EXACT_WEEK_MATCHED")
        rows[0]["campaignCriterion"]["adSchedule"]["endMinute"] = "FIFTEEN"
        self.assertEqual(self.verify(evidence(*rows))["AE"], "WEEKLY_DETAIL_DIFFERS")
        rows[0]["campaignCriterion"]["adSchedule"]["endMinute"] = "ZERO"
        rows[0]["campaignCriterion"].pop("bidModifier")
        self.assertEqual(self.verify(evidence(*rows))["AE"], "WEEKLY_DETAIL_DIFFERS")
        rows[0]["campaignCriterion"]["bidModifier"] = 1.2
        self.assertEqual(self.verify(evidence(*rows))["AE"], "WEEKLY_DETAIL_DIFFERS")
        rows[0]["campaignCriterion"]["bidModifier"] = 1
        rows[0]["campaignCriterion"]["adSchedule"]["dayOfWeek"] = "TUESDAY"
        self.assertEqual(self.verify(evidence(*rows))["AE"], "WEEKLY_DETAIL_DIFFERS")

    def test_extra_enabled_row_on_later_page_cannot_be_omitted(self):
        capture = evidence(*(row("AE", day, n) for n, day in enumerate(DAYS, 1)))
        first = capture["pages"]["schedule"][0]
        first["response"].update(nextPageToken="next", totalResultsCount="8")
        with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
            self.verify(capture)
        second = deepcopy(first)
        second["request"]["body"]["pageToken"] = "next"
        second["response"] = {"fieldMask": SCHEDULE_MASK, "totalResultsCount": "8",
                              "results": [row("AE", "Friday", 8)]}
        capture["pages"]["schedule"].append(second)
        self.assertEqual(self.verify(capture)["AE"], "WEEKLY_DETAIL_DIFFERS")

    def test_rejects_wrong_parent_criterion_and_duplicate_identity(self):
        original = row("AE", "Monday", 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.verify(evidence(original, deepcopy(original)))
        original["campaignCriterion"]["negative"] = True
        with self.assertRaisesRegex(ValueError, "negative schedule"):
            self.verify(evidence(original))
        original["campaign"]["status"] = "ENABLED"
        with self.assertRaisesRegex(ValueError, "non-paused parent"):
            self.verify(evidence(original))
        original["customer"]["id"] = "1234567890"
        with self.assertRaisesRegex(ValueError, "advertiser"):
            self.verify(evidence(original))

    def test_requires_current_capture_and_original_time_zone_search(self):
        capture = evidence()
        capture["observed_at_utc"] = "2026-12-02 03:04:00 UTC"
        with self.assertRaisesRegex(ValueError, "current Dubai-day review window"):
            self.verify(capture)
        capture["observed_at_utc"] = "2026-12-03 03:04:00 UTC"
        del capture["pages"]["time_zone"]
        with self.assertRaisesRegex(ValueError, "separate complete"):
            self.verify(capture)
