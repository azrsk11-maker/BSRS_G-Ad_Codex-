"""Exercise the accepted-enquiry bidding guard with synthetic REST pages."""

from copy import deepcopy
import re
from unittest import TestCase

from check_official_ads_readback import ACTION, CUSTOMER
from check_offplan_ad_destinations import timestamp
from release_review_ads import verify_ads_evidence
from release_review_conversion_goals import DOCUMENT, SCHEMA, SOURCE, prepare, verify_conversion_goals
from test_release_review_ads import evidence, pin, utc


OWNER = f"customers/{CUSTOMER}"
ACCEPTED_ACTION = f"{OWNER}/conversionActions/{ACTION}"
OTHER_ACTION = f"{OWNER}/conversionActions/990000000001"
CUSTOM_GOAL = f"{OWNER}/customConversionGoals/990000000002"


def page(request, rows):
    select = request["body"]["query"].split(" FROM ", 1)[0].removeprefix("SELECT ")
    field_mask = re.sub(r"_([a-z])", lambda match: match[1].upper(), select).replace(" ", "")
    return {
        "request": request, "http_status": 200,
        "response": {"fieldMask": field_mask, "totalResultsCount": str(len(rows)), "results": rows},
    }


def goal_capture_fixture(scope, scope_pin, observed_at_utc):
    requests = prepare(scope)
    action = {
        "id": str(ACTION), "resourceName": ACCEPTED_ACTION, "ownerCustomer": OWNER,
        "name": "BSRE Accepted Enquiry (Secondary)", "status": "ENABLED", "type": "WEBPAGE",
        "origin": "WEBSITE", "primaryForGoal": False, "countingType": "ONE_PER_CLICK",
        "valueSettings": {"defaultValue": 0, "defaultCurrencyCode": "AED", "alwaysUseDefaultValue": False},
    }
    campaigns = [
        {"conversionGoalCampaignConfig": {
            "resourceName": f"{OWNER}/conversionGoalCampaignConfigs/{market['campaign_id']}",
            "campaign": f"{OWNER}/campaigns/{market['campaign_id']}",
            "goalConfigLevel": "CUSTOMER",
        }}
        for market in scope["markets"].values()
    ]
    return {
        "schema": SCHEMA, "source": SOURCE, "account_id": scope["account_id"],
        "scope_sha256": scope_pin, "observed_at_utc": observed_at_utc, "changes_made": False,
        "requests": {
            "accepted_action": [page(requests["accepted_action"], [{"conversionAction": action}])],
            "campaign_goals": [page(requests["campaign_goals"], campaigns)],
        },
    }


class ReleaseConversionGoalsTests(TestCase):
    def setUp(self):
        self.documents = evidence("AE", "DE")
        self.pins = {key: pin(value) for key, value in self.documents.items()}
        self.start = timestamp(utc("19:00:00"))
        self.now = timestamp(utc("19:04:00"))
        self.ads = verify_ads_evidence(self.documents, self.pins, not_before=self.start, now=self.now)
        self.capture = goal_capture_fixture(self.documents["ads_scope"], self.pins["ads_scope"], utc("19:03:45"))
        config = self.response(self.capture, "campaign_goals")["results"][1]["conversionGoalCampaignConfig"]
        config["goalConfigLevel"] = "CAMPAIGN"

    def response(self, capture, request):
        return capture["requests"][request][0]["response"]

    def attach_custom_goal(self, capture, actions):
        row = self.response(capture, "campaign_goals")["results"][1]
        row["conversionGoalCampaignConfig"]["customConversionGoal"] = CUSTOM_GOAL
        row["customConversionGoal"] = {
            "resourceName": CUSTOM_GOAL, "status": "ENABLED", "conversionActions": actions,
        }
        return row

    def verify(self, capture):
        return verify_conversion_goals(
            {**self.documents, DOCUMENT: capture}, {**self.pins, DOCUMENT: pin(capture)},
            self.ads, not_before=self.start, now=self.now,
        )

    def test_standard_customer_and_campaign_goals_pass_for_secondary_action(self):
        result = self.verify(self.capture)
        self.assertEqual(result["campaigns_checked"], 2)
        self.assertEqual(result["custom_goals_checked"], 0)
        self.assertIs(result["accepted_enquiry_biddable"], False)

    def test_complete_custom_goal_with_another_action_passes(self):
        self.attach_custom_goal(self.capture, [OTHER_ACTION])
        result = self.verify(self.capture)
        self.assertEqual(result["campaigns_checked"], 2)
        self.assertEqual(result["custom_goals_checked"], 1)
        self.assertIs(result["accepted_enquiry_biddable"], False)

    def test_custom_goal_with_accepted_action_holds_even_when_secondary(self):
        self.attach_custom_goal(self.capture, [OTHER_ACTION, ACCEPTED_ACTION])
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_primary_action_holds(self):
        action = self.response(self.capture, "accepted_action")["results"][0]["conversionAction"]
        action["primaryForGoal"] = True
        with self.assertRaisesRegex(ValueError, "primary_for_goal"):
            self.verify(self.capture)

    def test_missing_action_optimization_or_value_setting_holds(self):
        for field in ("primaryForGoal", "defaultValue", "defaultCurrencyCode", "alwaysUseDefaultValue"):
            with self.subTest(field=field):
                capture = deepcopy(self.capture)
                action = self.response(capture, "accepted_action")["results"][0]["conversionAction"]
                target = action if field == "primaryForGoal" else action["valueSettings"]
                del target[field]
                with self.assertRaises((KeyError, ValueError)):
                    self.verify(capture)

    def test_incomplete_roster_or_unknown_goal_level_holds(self):
        capture = deepcopy(self.capture)
        response = self.response(capture, "campaign_goals")
        response["results"].pop()
        response["totalResultsCount"] = "1"
        with self.assertRaises(ValueError):
            self.verify(capture)

        capture = deepcopy(self.capture)
        config = self.response(capture, "campaign_goals")["results"][0]["conversionGoalCampaignConfig"]
        config["goalConfigLevel"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            self.verify(capture)

    def test_missing_or_inconsistent_custom_goal_readback_holds(self):
        for missing in ("customConversionGoal", "conversionActions"):
            with self.subTest(missing=missing):
                capture = deepcopy(self.capture)
                row = self.attach_custom_goal(capture, [OTHER_ACTION])
                if missing == "customConversionGoal":
                    del row[missing]
                else:
                    del row["customConversionGoal"][missing]
                with self.assertRaises(ValueError):
                    self.verify(capture)

        row = self.attach_custom_goal(self.capture, [OTHER_ACTION])
        row["customConversionGoal"]["resourceName"] = f"{OWNER}/customConversionGoals/990000000003"
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_readback_older_than_selected_ads_evidence_holds(self):
        self.capture["observed_at_utc"] = utc("19:03:29")
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_field_mask_must_cover_the_custom_goal_pointer(self):
        response = self.response(self.capture, "campaign_goals")
        response["fieldMask"] = ",".join(
            field for field in response["fieldMask"].split(",")
            if field != "conversionGoalCampaignConfig.customConversionGoal"
        )
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_both_provider_search_requests_need_a_field_mask(self):
        for request in ("accepted_action", "campaign_goals"):
            with self.subTest(request=request):
                capture = deepcopy(self.capture)
                del self.response(capture, request)["fieldMask"]
                with self.assertRaises(ValueError):
                    self.verify(capture)
