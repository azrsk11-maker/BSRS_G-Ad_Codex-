"""Exercise the paused schedule review against synthetic original Search and validation captures."""

from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_paused_schedule_validation as preview
import official_ads_schedule_change_inventory as change_inventory
import official_ads_schedule_inventory as staffed_inventory


MARKETS = ("AE", "DE", "FR", "IN", "TW")
TARGETS = ("DE", "FR", "IN", "TW")
WEEK = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
IDS = dict(zip(MARKETS, (str(910000000 + n) for n in range(5)), strict=True))
BUDGETS = dict(zip(MARKETS, (1000, 350, 300, 500, 350), strict=True))
ACCOUNT = preview.ACCOUNT
CUSTOMER = preview.CUSTOMER
OWNER = f"customers/{CUSTOMER}"
START = "2026-12-04 06:00:00 UTC"
BEFORE_AT = "2026-12-04 06:01:00 UTC"
VALIDATE_START = "2026-12-04 06:02:00 UTC"
VALIDATE_END = "2026-12-04 06:03:00 UTC"
AFTER_AT = "2026-12-04 06:04:00 UTC"
NOW = datetime(2026, 12, 4, 6, 5, tzinfo=timezone.utc)
ROSTER_PIN, SCHEDULE_PIN, BEFORE_PIN, VALIDATION_PIN, AFTER_PIN = (digit * 64 for digit in "abcde")
MASKS = {
    "customer": "customer.id,customer.timeZone,customer.currencyCode",
    "roster": "campaign.id,campaign.name,campaign.status,campaign.campaignBudget,customer.id,"
              "campaignBudget.resourceName,campaignBudget.amountMicros,campaignBudget.totalAmountMicros,"
              "campaignBudget.period",
    "schedule": "campaignCriterion.resourceName,campaignCriterion.criterionId,campaignCriterion.campaign,"
                "campaignCriterion.type,campaignCriterion.status,campaignCriterion.negative,"
                "campaignCriterion.bidModifier,campaignCriterion.adSchedule.dayOfWeek,"
                "campaignCriterion.adSchedule.startHour,campaignCriterion.adSchedule.startMinute,"
                "campaignCriterion.adSchedule.endHour,campaignCriterion.adSchedule.endMinute,"
                "customer.id,campaign.id,campaign.status",
}


def slot(day):
    return {"dayOfWeek": day, "startHour": 10, "startMinute": "ZERO", "endHour": 19, "endMinute": "ZERO"}


def schedule_row(parent, day, criterion_id, status="ENABLED"):
    campaign_id = parent["id"]
    return {
        "customer": {"id": CUSTOMER},
        "campaign": {"id": campaign_id, "status": parent["status"]},
        "campaignCriterion": {
            "resourceName": f"{OWNER}/campaignCriteria/{campaign_id}~{criterion_id}",
            "criterionId": str(criterion_id),
            "campaign": f"{OWNER}/campaigns/{campaign_id}",
            "type": "AD_SCHEDULE",
            "status": status,
            "bidModifier": 1,
            "negative": False,
            "adSchedule": slot(day),
        },
    }


def page(name, rows, request, *, total=None, token=None):
    response = {"fieldMask": MASKS[name], "totalResultsCount": str(len(rows) if total is None else total),
                "results": rows}
    if token is not None:
        response["nextPageToken"] = token
    return {"request": request, "http_status": 200, "response": response}


class PausedScheduleValidationTests(TestCase):
    def setUp(self):
        plan = {"account_id": ACCOUNT,
                "markets": [{"country_code": country, "schedule_timezone": "Asia/Dubai",
                             "schedule": "10:00-19:00 daily"} for country in MARKETS]}
        applied = {"account_id": ACCOUNT, "campaigns": [
            {"country": country, "id": IDS[country], "average_daily_budget_AED": BUDGETS[country]}
            for country in MARKETS
        ]}
        self.enterContext(patch.object(staffed_inventory, "read_plan", return_value=(plan, applied)))
        self.enterContext(patch.multiple(preview, ROSTER_REFERENCE_SHA256=ROSTER_PIN,
                                         SCHEDULE_REFERENCE_SHA256=SCHEDULE_PIN))
        self.enterContext(patch.object(preview, "read_plan", return_value=(plan, applied)))
        self.roster = {"account": {"id": ACCOUNT}, "status_counts": {"paused": 21, "removed": 3, "enabled": 0},
                       "campaigns": []}
        self.review = {"account_id": ACCOUNT, "observed_at_utc": "2026-12-04T05:55:00+00:00", "provider_view": {
            "complete_displayed_range": "1 - 28 of 28", "displayed_named_schedule_campaign_count": 4,
        }}
        self.parents = []
        self.roster_rows = []
        for index in range(24):
            name = f"Synthetic campaign {index + 1}"
            campaign_id = str(910000000 + index)
            state = "Paused" if index < 21 else "Removed"
            self.roster["campaigns"].append({"campaign_id": campaign_id, "campaign": name, "state": state})
            budget = f"{OWNER}/campaignBudgets/{920000000 + index}"
            amount = BUDGETS[MARKETS[index]] if index < len(MARKETS) else 55
            parent = {"id": campaign_id, "name": name, "status": state.upper(),
                      "resourceName": f"{OWNER}/campaigns/{campaign_id}", "campaignBudget": budget}
            self.parents.append(parent)
            self.roster_rows.append({"customer": {"id": CUSTOMER}, "campaign": parent, "campaignBudget": {
                "resourceName": budget, "amountMicros": str(amount * 1_000_000), "period": "DAILY",
            }})
        self.original_rows = [schedule_row(self.parents[index], day, 1000 + n)
                              for index in (0, 5, 6, 7) for n, day in enumerate(WEEK)]
        self.original_rows.append(schedule_row(self.parents[-1], WEEK[0], 999, status="REMOVED"))
        self.added_rows = [schedule_row(self.parents[index], day, 2000 + n)
                           for index in (1, 2, 3, 4) for n, day in enumerate(WEEK)]
        self.before = self.inventory_capture(self.original_rows, BEFORE_AT)

    def inventory_capture(self, schedule_rows, observed):
        requests = change_inventory.prepare_requests()
        customer_rows = [{"customer": {"id": CUSTOMER, "timeZone": "Asia/Dubai", "currencyCode": "AED"}}]
        return {"schema": change_inventory.SCHEMA, "source": change_inventory.SOURCE, "account_id": ACCOUNT,
                "observed_at_utc": observed, "changes_made": False, "pages": {
                    "customer": [page("customer", customer_rows, requests["customer"])],
                    "roster": [page("roster", deepcopy(self.roster_rows), requests["roster"])],
                    "schedule": [page("schedule", deepcopy(schedule_rows), requests["schedule"])],
                }}

    def validation_capture(self, response=None):
        return {"schema": preview.SCHEMA, "source": preview.SOURCE, "account_id": ACCOUNT, "changes_made": False,
                "started_at_utc": VALIDATE_START, "completed_at_utc": VALIDATE_END, "http_status": 200,
                "request": self.build()["request"], "response": {} if response is None else response}

    def build(self, *, roster=None, schedule=None, before=None, **overrides):
        options = {"roster_sha256": ROSTER_PIN, "schedule_sha256": SCHEDULE_PIN, "before_sha256": BEFORE_PIN,
                   "not_before": START, "now": NOW}
        return preview.build(self.roster if roster is None else roster, self.review if schedule is None else schedule,
                             self.before if before is None else before, **(options | overrides))

    def reconcile_after(self, after, **overrides):
        inputs = {"validation": self.validation_capture(), "validation_sha256": VALIDATION_PIN,
                  "after": after, "after_sha256": AFTER_PIN}
        return self.build(**(inputs | overrides))

    def assert_holds(self, result):
        self.assertIs(result["apply_authorized"], False)
        self.assertIs(result["activation_authorized"], False)
        self.assertIs(result["provider_preview_verified"], False)
        self.assertIs(result["staff_capacity_verified"], False)
        self.assertIs(result["provider_provenance_verified_here"], False)
        self.assertEqual(result["provider_requests_executed"], 0)
        self.assertEqual(result["import_readiness"], "HOLD")

    def test_held_request_creates_exactly_the_four_staffed_weeks(self):
        result = self.build()
        expected_operations = [
            {"create": {"campaign": f"{OWNER}/campaigns/{IDS[country]}", "adSchedule": slot(day)}}
            for country in TARGETS for day in WEEK
        ]
        self.assertEqual(result["status"], "HELD_LOCAL_VALIDATE_ONLY")
        self.assertIs(result["provider_validation_capture_matched"], False)
        self.assertEqual(result["protected_uae_campaign_id"], IDS["AE"])
        self.assertEqual(result["configured_preimage_rows"], 28)
        self.assertEqual(result["selected_markets"], list(TARGETS))
        self.assertEqual(result["proposed_intervals"], 28)
        self.assertEqual(result["request"], {
            "method": "POST", "url": f"https://googleads.googleapis.com/v26/{OWNER}/campaignCriteria:mutate",
            "body": {"validateOnly": True, "partialFailure": False, "operations": expected_operations},
        })
        self.assertIs(result["request"]["body"]["validateOnly"], True)
        self.assertIs(result["request"]["body"]["partialFailure"], False)
        self.assert_holds(result)

    def test_requires_exact_reference_pins_and_complete_original_search(self):
        for kwargs, message in (
            ({"roster_sha256": "0" * 64}, "exact reviewed account roster and schedule"),
            ({"schedule_sha256": "0" * 64}, "exact reviewed account roster and schedule"),
            ({"before_sha256": "bad"}, "pinned capture SHA-256"),
            ({"before": {}}, "Complete schedule change capture"),
            ({"before": self.before | {"pages": {}}}, "Expected customer, roster and account schedule"),
            ({"roster": self.roster | {"campaigns": []}}, "complete paused and removed"),
            ({"not_before": "2026-12-04 05:54:59 UTC"}, "must use a new current window"),
            ({"before": self.inventory_capture([], BEFORE_AT)}, "configured schedule count changed"),
            ({"before": self.before | {"observed_at_utc": "2026-12-04 05:59:59 UTC"}}, "current Dubai-day"),
        ):
            with self.subTest(fields=tuple(kwargs), message=message), self.assertRaisesRegex(ValueError, message):
                self.build(**kwargs)

        short = deepcopy(self.before)
        request = short["pages"]["schedule"][0]["request"]
        first_rows, rest = self.original_rows[:19], self.original_rows[19:]
        short["pages"]["schedule"] = [page("schedule", first_rows, request, total=29, token="synthetic-next")]
        with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
            self.build(before=short)
        second_request = {**request, "body": {**request["body"], "pageToken": "synthetic-next"}}
        short["pages"]["schedule"].append(page("schedule", rest, second_request, total=29))
        self.assertEqual(self.build(before=short)["request"], self.build()["request"])

    def test_held_on_zone_customer_parent_or_budget_binding_drift(self):
        for document, index, entity, field, value, message in (
            ("customer", 0, "customer", "timeZone", "Europe/Berlin", "Advertiser time zone or currency"),
            ("customer", 0, "customer", "currencyCode", "USD", "Advertiser time zone or currency"),
            ("customer", 0, "customer", "id", "1112223333", "another customer"),
            ("roster", 1, "campaign", "status", "ENABLED", "paused/removed state"),
            ("roster", 1, "campaign", "name", "Unexpected renamed campaign", "campaign name differs"),
            ("roster", 1, "campaignBudget", "amountMicros", "1", "budget pools"),
            ("roster", 1, "campaignBudget", "period", "CUSTOM_PERIOD", "budget pools"),
            ("roster", 1, "campaignBudget", "resourceName", f"{OWNER}/campaignBudgets/123", "assignment differs"),
            ("schedule", 0, "campaign", "status", "ENABLED", "Schedule parent differs"),
            ("schedule", 0, "campaignCriterion", "campaign", f"{OWNER}/campaigns/{IDS['DE']}",
             "criterion identity"),
            ("schedule", 0, "campaignCriterion", "negative", True, "polarity differs"),
        ):
            with self.subTest(document=document, field=field), self.assertRaisesRegex(ValueError, message):
                wrong = deepcopy(self.before)
                wrong["pages"][document][0]["response"]["results"][index][entity][field] = value
                self.build(before=wrong)
        shared = deepcopy(self.before)
        rows = shared["pages"]["roster"][0]["response"]["results"]
        rows[8]["campaign"]["campaignBudget"] = rows[1]["campaign"]["campaignBudget"]
        rows[8]["campaignBudget"] = rows[1]["campaignBudget"]
        with self.assertRaisesRegex(ValueError, "Five separate paused daily budget pools"):
            self.build(before=shared)

    def test_holds_an_existing_target_or_altered_uae_week(self):
        for status in ("ENABLED", "PAUSED"):
            rows = self.original_rows[:7] + [schedule_row(self.parents[1], day, 1250 + i, status=status)
                                            for i, day in enumerate(WEEK)] + self.original_rows[14:]
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "target already has"):
                self.build(before=self.inventory_capture(rows, BEFORE_AT))

        for change, message in (
            ({"adSchedule": slot(WEEK[1])}, "Preserved UAE week differs"),
            ({"status": "PAUSED"}, "Preserved UAE week differs"),
            ({"bidModifier": 1.25}, "protected UAE week"),
        ):
            rows = deepcopy(self.original_rows)
            rows[0]["campaignCriterion"].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                self.build(before=self.inventory_capture(rows, BEFORE_AT))

    def test_matches_saved_validate_only_and_exact_after_search(self):
        for response in ({}, {"results": []}):
            validation = self.validation_capture(response)
            result = self.build(validation=validation, validation_sha256=VALIDATION_PIN)
            with self.subTest(response=response):
                self.assertEqual(result["status"], "MATCHED_VALIDATE_ONLY_RESPONSE")
                self.assertEqual(result["validation_sha256"], VALIDATION_PIN)
                self.assertEqual(result["validation_completed_utc"], VALIDATE_END)
                self.assertIs(result["provider_validation_capture_matched"], True)
                self.assert_holds(result)

        after = self.inventory_capture(list(reversed(self.original_rows + self.added_rows)), AFTER_AT)
        result = self.reconcile_after(after)
        self.assertEqual(result["status"], "MATCHED_PAUSED_SCHEDULE_DELTA")
        self.assertEqual(result["configured_after_rows"], 56)
        self.assertEqual(result["after_sha256"], AFTER_PIN)
        self.assertEqual(result["added_criterion_resources"],
                         sorted(row["campaignCriterion"]["resourceName"] for row in self.added_rows))
        self.assertEqual(result["protected_uae_campaign_id"], IDS["AE"])
        self.assert_holds(result)

    def test_holds_validate_only_flag_or_operation_changes(self):
        request_changes = ({"validateOnly": False}, {"validateOnly": 1}, {"partialFailure": True},
                           {"partialFailure": 0}, {"operations": []})
        for change in request_changes:
            validation = self.validation_capture()
            validation["request"]["body"].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Captured request differs"):
                self.build(validation=validation, validation_sha256=VALIDATION_PIN)
        validation = self.validation_capture()
        validation["request"]["body"]["operations"][0]["create"]["campaign"] = f"{OWNER}/campaigns/{IDS['AE']}"
        with self.assertRaisesRegex(ValueError, "Captured request differs"):
            self.build(validation=validation, validation_sha256=VALIDATION_PIN)

    def test_holds_response_errors_writes_and_invalid_validation_chronology(self):
        for changes, message in (
            ({"response": {"error": {"code": 400}}}, "must contain no mutation results or errors"),
            ({"response": {"partialFailureError": {}}}, "must contain no mutation results or errors"),
            ({"response": {"results": [{"resourceName": f"{OWNER}/campaignCriteria/{IDS['DE']}~12"}]}},
             "must contain no mutation results or errors"),
            ({"http_status": 401}, "did not succeed"),
            ({"changes_made": True}, "Invalid validate-only capture scope"),
            ({"started_at_utc": BEFORE_AT}, "must follow the complete original baseline"),
            ({"completed_at_utc": BEFORE_AT}, "must follow the complete original baseline"),
            ({"completed_at_utc": "2026-12-04 06:06:00 UTC"}, "must follow the complete original baseline"),
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                self.build(validation=self.validation_capture() | changes, validation_sha256=VALIDATION_PIN)

    def test_holds_missing_or_collateral_after_rows_and_nonexact_weeks(self):
        for rows, message in (
            (self.original_rows[:-1] + self.added_rows, "An original schedule criterion changed or disappeared"),
            (self.original_rows + self.added_rows[:-1], "additions differ from the four"),
            (self.original_rows + self.added_rows + [schedule_row(self.parents[8], WEEK[0], 3000)],
             "additions differ from the four"),
        ):
            with self.subTest(row_count=len(rows), message=message), self.assertRaisesRegex(ValueError, message):
                self.reconcile_after(self.inventory_capture(rows, AFTER_AT))

        for index, changes, message in (
            (0, {"bidModifier": 1.1}, "An original schedule criterion changed or disappeared"),
            (7, {"adSchedule": slot(WEEK[1])}, "An original schedule criterion changed or disappeared"),
            (28, {"status": "PAUSED"}, "An original schedule criterion changed or disappeared"),
            (29, {"bidModifier": 1.1}, "Added week must have seven enabled"),
            (29, {"adSchedule": slot(WEEK[0]) | {"endMinute": "FIFTEEN"}}, "Added week must have seven enabled"),
            (29, {"adSchedule": slot(WEEK[1])}, "Added week must have seven enabled"),
            (29, {"status": "PAUSED"}, "Added week must have seven enabled"),
        ):
            rows = deepcopy(self.original_rows + self.added_rows)
            rows[index]["campaignCriterion"].update(changes)
            with self.subTest(row=index, changes=changes), self.assertRaisesRegex(ValueError, message):
                self.reconcile_after(self.inventory_capture(rows, AFTER_AT))

    def test_holds_after_without_own_pin_a_later_window_or_unchanged_roster(self):
        after = self.inventory_capture(self.original_rows + self.added_rows, AFTER_AT)
        with self.assertRaisesRegex(ValueError, "requires its own SHA-256"):
            self.build(after=after, after_sha256=AFTER_PIN)
        with self.assertRaisesRegex(ValueError, "requires its own SHA-256"):
            self.reconcile_after(after, after_sha256=None)
        with self.assertRaisesRegex(ValueError, "follow the completed validation"):
            self.reconcile_after(after | {"observed_at_utc": VALIDATE_END})
        with self.assertRaisesRegex(ValueError, "current Dubai-day"):
            self.reconcile_after(after | {"observed_at_utc": "2026-12-04 06:06:00 UTC"})

        row = after["pages"]["roster"][0]["response"]["results"][8]
        replacement = f"{OWNER}/campaignBudgets/987654321"
        row["campaign"]["campaignBudget"] = replacement
        row["campaignBudget"]["resourceName"] = replacement
        with self.assertRaisesRegex(ValueError, "After Search changed a campaign state or its budget assignment"):
            self.reconcile_after(after)

    def test_cli_holds_a_changed_capture_with_its_original_pin(self):
        with TemporaryDirectory() as folder:
            arguments, pins = [], {}
            for label, value in (("roster", self.roster), ("schedule", self.review), ("before", self.before)):
                path = Path(folder, f"{label}.json")
                raw = json.dumps(value).encode("utf-8")
                pins[label] = sha256(raw).hexdigest()
                path.write_bytes(raw if label != "before" else b"{}")
                arguments.extend((f"--{label}", str(path), pins[label]))
            output = StringIO()
            with patch.multiple(preview, ROSTER_REFERENCE_SHA256=pins["roster"],
                                SCHEDULE_REFERENCE_SHA256=pins["schedule"]):
                with patch("sys.argv", ["build_paused_schedule_validation.py", *arguments, "--not-before", START]):
                    with redirect_stdout(output):
                        self.assertEqual(preview.main(), 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "HOLD")
        self.assertIn("SHA-256", result["reason"])
        self.assert_holds(result)
