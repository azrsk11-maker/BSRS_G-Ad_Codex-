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


MANAGER_MASK = (
    "customerManagerLink.resourceName,customerManagerLink.managerCustomer,"
    "customerManagerLink.managerLinkId,customerManagerLink.status,customer.id"
)


def manager_link(manager, identity, status):
    return {
        "customerManagerLink": {
            "resourceName": f"customers/{inventory.CUSTOMER}/customerManagerLinks/{manager}~{identity}",
            "managerCustomer": f"customers/{manager}", "managerLinkId": identity, "status": status,
        },
        "customer": {"id": inventory.CUSTOMER},
    }


def manager_capture(*rows):
    evidence = capture(*rows)
    evidence.update(schema=inventory.MANAGER_SCHEMA, source=inventory.MANAGER_SOURCE)
    page = evidence["pages"][0]
    page["request"] = inventory.prepare_manager_links_request()
    page["response"]["fieldMask"] = MANAGER_MASK
    return evidence


class DirectManagerLinksTests(TestCase):
    def verify(self, evidence):
        result = inventory.verify_manager_links(evidence, "a" * 64, START, now=NOW)
        self.assertIs(result["activation_authorized"], False)
        self.assertIs(result["manager_ancestry_verified"], False)
        self.assertIs(result["complete_account_automation_verified"], False)
        return result

    def test_active_and_pending_links_are_distinct_from_history(self):
        result = self.verify(manager_capture(
            manager_link("1234567890", "1", "ACTIVE"), manager_link("1234567891", "2", "PENDING"),
            manager_link("1234567890", "3", "INACTIVE"), manager_link("1234567892", "4", "CANCELED"),
            manager_link("1234567893", "5", "REFUSED"),
        ))
        self.assertEqual(result["links_observed"], 5)
        self.assertEqual(result["active_direct_manager_ids"], ["1234567890"])
        self.assertEqual(result["pending_direct_manager_ids"], ["1234567891"])

    def test_empty_page_is_observation_only(self):
        evidence = manager_capture()
        evidence["pages"][0]["response"] = {"fieldMask": MANAGER_MASK}
        result = self.verify(evidence)
        self.assertEqual(result["status"], "DIRECT_MANAGER_LINKS_OBSERVED")
        self.assertEqual(result["links_observed"], 0)
        self.assertEqual(result["active_direct_manager_ids"], [])

    def test_second_page_cannot_be_omitted(self):
        evidence = manager_capture(manager_link("1234567890", "1", "INACTIVE"))
        first = evidence["pages"][0]
        first["response"].update(totalResultsCount="2", nextPageToken="second")
        with self.assertRaisesRegex(ValueError, "pagination is incomplete"):
            self.verify(evidence)
        second = deepcopy(first)
        second["request"]["body"]["pageToken"] = "second"
        second["response"] = {"fieldMask": MANAGER_MASK, "totalResultsCount": "2",
                              "results": [manager_link("1234567891", "2", "ACTIVE")]}
        evidence["pages"].append(second)
        self.assertEqual(self.verify(evidence)["active_direct_manager_ids"], ["1234567891"])

    def test_mismatched_duplicate_and_unknown_links_are_rejected(self):
        row = manager_link("1234567890", "1", "ACTIVE")
        with self.assertRaisesRegex(ValueError, "duplicate manager link"):
            self.verify(manager_capture(row, deepcopy(row)))
        row["customerManagerLink"]["managerCustomer"] = "customers/1234567891"
        with self.assertRaisesRegex(ValueError, "Mismatched or duplicate"):
            self.verify(manager_capture(row))
        row["customerManagerLink"]["status"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "Unexpected manager link identity or status"):
            self.verify(manager_capture(row))
        row["customer"]["id"] = "1234567892"
        with self.assertRaisesRegex(ValueError, "another customer"):
            self.verify(manager_capture(row))

    def test_requires_current_unfiltered_real_estate_capture(self):
        evidence = manager_capture()
        evidence["observed_at_utc"] = "2026-12-03 02:59:59 UTC"
        with self.assertRaisesRegex(ValueError, "current Dubai-day review window"):
            self.verify(evidence)
        evidence["observed_at_utc"] = "2026-12-03 03:04:00 UTC"
        evidence["pages"][0]["request"]["body"]["query"] += " AND customer_manager_link.status = 'ACTIVE'"
        with self.assertRaisesRegex(ValueError, "differs from the expected request"):
            self.verify(evidence)
