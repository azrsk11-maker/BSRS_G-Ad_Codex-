"""Replay synthetic Google Ads Search captures with no provider access."""

from copy import deepcopy
from unittest import TestCase

import official_ads_automation_inventory as inventory
from check_uae_activation_scope import timestamp


START = "2026-12-03 03:00:00 UTC"
NOW = timestamp("2026-12-03 03:05:00 UTC")
FIELD_MASK = (
    "recommendationSubscription.resourceName,recommendationSubscription.type,"
    "recommendationSubscription.status,customer.id"
)


def subscription(kind, status, identity):
    resource_name = f"customers/{inventory.CUSTOMER}/recommendationSubscriptions/{identity}"
    return {
        "recommendationSubscription": {"resourceName": resource_name, "type": kind, "status": status},
        "customer": {"id": inventory.CUSTOMER},
    }


def capture(*rows):
    request = inventory.prepare_request()
    return {
        "schema": inventory.SCHEMA, "source": inventory.SOURCE, "account_id": inventory.ACCOUNT,
        "changes_made": False, "observed_at_utc": "2026-12-03 03:04:00 UTC",
        "pages": [{"request": request, "http_status": 200, "response": {
            "fieldMask": FIELD_MASK, "results": list(rows), "totalResultsCount": str(len(rows)),
        }}],
    }


class RecommendationInventoryTests(TestCase):
    def verify(self, evidence):
        result = inventory.verify(evidence, "a" * 64, START, now=NOW)
        self.assertIs(result["activation_authorized"], False)
        self.assertIs(result["complete_account_automation_verified"], False)
        return result

    def test_reports_current_enabled_types_without_claiming_complete_automation(self):
        evidence = capture(subscription("KEYWORD", "ENABLED", "6"),
                           subscription("SEARCH_PARTNERS_OPT_IN", "PAUSED", "2"))
        result = self.verify(evidence)
        self.assertEqual(result["status"], "ENABLED_RECOMMENDATION_SUBSCRIPTIONS")
        self.assertEqual(result["enabled_recommendation_types"], ["KEYWORD"])
        self.assertEqual(result["subscriptions_observed"], 2)
        evidence["pages"][0]["response"]["results"][0]["recommendationSubscription"]["status"] = "PAUSED"
        self.assertEqual(self.verify(evidence)["status"], "NO_ENABLED_API_SUBSCRIPTIONS")

    def test_empty_provider_response_must_preserve_exact_field_mask(self):
        evidence = capture()
        evidence["pages"][0]["response"] = {"fieldMask": FIELD_MASK}
        self.assertEqual(self.verify(evidence)["subscriptions_observed"], 0)
        evidence["pages"][0]["response"] = {}
        with self.assertRaisesRegex(ValueError, "missing the requested field mask"):
            self.verify(evidence)

    def test_pagination_preserves_enabled_rows_after_first_page(self):
        evidence = capture(subscription("KEYWORD", "PAUSED", "6"))
        first = evidence["pages"][0]
        first["response"].update(totalResultsCount="2", nextPageToken="second")
        with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
            self.verify(evidence)
        second = deepcopy(first)
        second["request"]["body"]["pageToken"] = "second"
        second["response"] = {"fieldMask": FIELD_MASK, "totalResultsCount": "2",
                              "results": [subscription("SEARCH_PARTNERS_OPT_IN", "ENABLED", "2")]}
        evidence["pages"].append(second)
        self.assertEqual(self.verify(evidence)["enabled_recommendation_types"], ["SEARCH_PARTNERS_OPT_IN"])

    def test_rejects_filtered_request_wrong_account_wrong_status_and_duplicate(self):
        item = subscription("KEYWORD", "PAUSED", "6")
        with self.assertRaisesRegex(ValueError, "duplicate recommendation subscription"):
            self.verify(capture(item, item))
        item["recommendationSubscription"]["status"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "Unexpected or duplicate"):
            self.verify(capture(item))
        item["customer"]["id"] = "1234567890"
        with self.assertRaisesRegex(ValueError, "another customer"):
            self.verify(capture(item))
        evidence = capture()
        evidence["pages"][0]["request"]["body"]["query"] += " AND recommendation_subscription.status = 'PAUSED'"
        with self.assertRaisesRegex(ValueError, "differs from the expected request"):
            self.verify(evidence)

    def test_outdated_and_mutating_captures_are_held(self):
        evidence = capture()
        evidence["observed_at_utc"] = "2026-12-03 02:59:59 UTC"
        with self.assertRaisesRegex(ValueError, "current Dubai-day review window"):
            self.verify(evidence)
        evidence["changes_made"] = True
        with self.assertRaisesRegex(ValueError, "read-only Real Estate"):
            self.verify(evidence)
