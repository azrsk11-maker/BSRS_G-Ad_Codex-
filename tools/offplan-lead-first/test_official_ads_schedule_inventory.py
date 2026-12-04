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


def row(country, day, identity, status="ENABLED", *, parent_status="PAUSED"):
    campaign = IDS[country]
    return {"customer": dict(CUSTOMER), "campaign": {"id": campaign, "status": parent_status}, "campaignCriterion": {
        "resourceName": f"{OWNER}/campaignCriteria/{campaign}~{identity}",
        "criterionId": str(identity), "campaign": f"{OWNER}/campaigns/{campaign}", "type": "AD_SCHEDULE",
        "status": status, "bidModifier": 1, "adSchedule": {"dayOfWeek": day.upper(), "startHour": 10,
            "startMinute": "ZERO", "endHour": 19, "endMinute": "ZERO"},
    }}


def evidence(*rows, serving=False):
    requests = inventory.prepare_requests(serving=serving)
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
    def verify(self, capture, **options):
        result = inventory.verify(capture, "a" * 64, START, now=NOW, **options)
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

    def test_serving_search_explicitly_covers_all_statuses_for_the_five_parents(self):
        staged = inventory.prepare_requests()
        serving = inventory.prepare_requests(serving=True)
        self.assertEqual(serving["time_zone"], staged["time_zone"])
        self.assertEqual(serving["schedule"]["url"], staged["schedule"]["url"])
        query = serving["schedule"]["body"]["query"]
        selected = ", ".join(sorted(IDS.values()))
        self.assertEqual(
            query.split(" WHERE ", 1)[1],
            f"customer.id = {inventory.CUSTOMER} AND campaign.id IN ({selected})"
            " AND campaign_criterion.type = 'AD_SCHEDULE'"
            " AND campaign_criterion.status IN ('ENABLED', 'PAUSED', 'REMOVED')",
        )
        self.assertIs(serving["schedule"]["body"]["searchSettings"]["returnTotalResultsCount"], True)
        with self.assertRaisesRegex(ValueError, "request differs"):
            self.verify(evidence(), enabled_ids={IDS["AE"]})

    def test_serving_requires_expected_parent_state_even_for_inactive_criteria(self):
        rows = [row(country, day, n, parent_status="ENABLED")
                for country in ("AE", "IN") for n, day in enumerate(DAYS, 1)]
        removed = row("AE", "Monday", 8, status="REMOVED", parent_status="ENABLED")
        removed["campaignCriterion"]["adSchedule"]["endHour"] = 20
        paused = row("DE", "Sunday", 1, status="PAUSED")
        enabled_ids = {IDS["AE"], IDS["IN"]}
        capture = evidence(*rows, removed, paused, serving=True)
        result = self.verify(capture, enabled_ids=enabled_ids)
        self.assertEqual({country for country, state in result.items() if state == "EXACT_WEEK_MATCHED"},
                         {"AE", "IN"})
        self.assertEqual(result["DE"], "NO_ENABLED_SCHEDULE_ROWS")
        for index, parent_status in ((0, "PAUSED"), (-1, "ENABLED"), (-1, "REMOVED")):
            with self.subTest(index=index, parent_status=parent_status), self.assertRaises(ValueError):
                wrong = deepcopy(capture)
                wrong["pages"]["schedule"][0]["response"]["results"][index]["campaign"]["status"] = parent_status
                self.verify(wrong, enabled_ids=enabled_ids)

    def test_serving_inactive_criteria_do_not_fill_an_authored_slot(self):
        for status in ("PAUSED", "REMOVED"):
            with self.subTest(status=status):
                rows = [row("AE", day, n, parent_status="ENABLED") for n, day in enumerate(DAYS, 1)]
                rows[0]["campaignCriterion"]["status"] = status
                result = self.verify(evidence(*rows, serving=True), enabled_ids={IDS["AE"]})
                self.assertEqual(result["AE"], "WEEKLY_DETAIL_DIFFERS")
