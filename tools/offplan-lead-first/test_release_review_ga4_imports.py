"""Exercise the owned GA4 duplicate-import guard with synthetic Ads Search pages."""

from copy import deepcopy
from unittest import TestCase

from check_offplan_ad_destinations import timestamp
from ga4_event_rules import requests as event_rule_requests
from release_review_ads import verify_ads_evidence
from release_review_ga4_imports import DOCUMENT, SCHEMA, SOURCE, OWNED_PROPERTY_ID, prepare, verify_ga4_imports
from test_release_review_ads import evidence, pin, utc
from test_release_review_conversion_goals import page as search_page


OTHER_OWNER = "customers/9900000000"


def page(request, rows):
    capture = search_page(request, rows)
    fields = capture["response"]["fieldMask"]
    capture["response"]["fieldMask"] = fields.replace("googleAnalytics_4Settings", "googleAnalytics4Settings")
    return capture


def ga4_capture_fixture(scope, scope_pin, observed_at_utc):
    requests = prepare(scope)
    customer_id = scope["account_id"].replace("-", "")
    owner = f"customers/{customer_id}"
    customer = {
        "id": customer_id, "resourceName": owner,
        "conversionTrackingSetting": {
            "googleAdsConversionCustomer": owner,
            "conversionTrackingStatus": "CONVERSION_TRACKING_MANAGED_BY_SELF",
        },
    }
    return {
        "schema": SCHEMA, "source": SOURCE, "account_id": scope["account_id"],
        "scope_sha256": scope_pin, "observed_at_utc": observed_at_utc, "changes_made": False,
        "requests": {
            "conversion_owner": [page(requests["conversion_owner"], [{"customer": customer}])],
            "ga4_import_actions": [page(requests["ga4_import_actions"], [])],
        },
    }


class ReleaseGA4ImportsTests(TestCase):
    def setUp(self):
        self.documents = evidence("AE")
        self.pins = {name: pin(document) for name, document in self.documents.items()}
        self.start = timestamp(utc("19:00:00"))
        self.now = timestamp(utc("19:04:00"))
        self.ads = verify_ads_evidence(self.documents, self.pins, not_before=self.start, now=self.now)
        self.scope = self.documents["ads_scope"]
        self.owner = f"customers/{self.scope['account_id'].replace('-', '')}"
        self.capture = ga4_capture_fixture(self.scope, self.pins["ads_scope"], utc("19:03:45"))

    def verify(self, capture, *, capture_pin=None):
        return verify_ga4_imports(
            {**self.documents, DOCUMENT: capture},
            {**self.pins, DOCUMENT: pin(capture) if capture_pin is None else capture_pin},
            self.ads, not_before=self.start, now=self.now,
        )

    def action(self, event="generate_lead", *, kind="CUSTOM", status="ENABLED", action_id="990000000001"):
        return {"conversionAction": {
            "id": action_id, "resourceName": f"{self.owner}/conversionActions/{action_id}",
            "ownerCustomer": self.owner, "type": f"GOOGLE_ANALYTICS_4_{kind}", "status": status,
            "googleAnalytics4Settings": {"propertyId": OWNED_PROPERTY_ID, "eventName": event},
        }}

    def set_actions(self, capture, *rows):
        request = capture["requests"]["ga4_import_actions"][0]["request"]
        capture["requests"]["ga4_import_actions"] = [page(request, list(rows))]

    def set_admin(self, *, edits=(), creates=(), audiences=()):
        inventories = dict(zip(event_rule_requests(), (edits, creates, audiences)))
        admin = {"source": "AUTHENTICATED_GOOGLE_ANALYTICS_ADMIN_REST", "observed_at_utc": utc("19:03:50"),
                 "requests": {}}
        for kind, request in event_rule_requests().items():
            prefix = request["url"].split("/v1alpha/", 1)[1]
            rows = [{"name": f"{prefix}/{i}", **row} for i, row in enumerate(inventories[kind], 1)]
            admin["requests"][kind] = [{"request": request, "response": {kind: rows} if rows else {}}]
        self.capture["analytics_admin"] = admin
        return admin

    def condition(self, event, *, operator="EQUALS", field="event_name", **extra):
        return {"field": field, "comparisonType": operator, "value": event, **extra}

    def edit(self, condition, destination, order):
        return {"eventConditions": [condition], "processingOrder": str(order),
                "parameterMutations": [{"parameter": "event_name", "parameterValue": destination}]}

    def test_complete_empty_inventory_passes(self):
        self.assertEqual(OWNED_PROPERTY_ID, "559502861")
        mask = self.capture["requests"]["ga4_import_actions"][0]["response"]["fieldMask"]
        self.assertIn("conversionAction.googleAnalytics4Settings.eventName", mask.split(","))
        result = self.verify(self.capture)
        self.assertEqual(result["actions_checked"], 0)
        self.assertEqual(result["active_duplicate_imports"], 0)
        self.assertIs(result["launch_authorized"], False)

    def test_empty_inventory_accepts_omitted_protojson_defaults(self):
        response = self.capture["requests"]["ga4_import_actions"][0]["response"]
        del response["results"]
        del response["totalResultsCount"]
        self.assertEqual(self.verify(self.capture)["actions_checked"], 0)

    def test_active_receipt_import_holds_for_both_native_and_custom_ga4_types(self):
        for kind in ("GENERATE_LEAD", "CUSTOM"):
            with self.subTest(kind=kind):
                self.set_actions(self.capture, self.action(kind=kind))
                with self.assertRaisesRegex(ValueError, "enabled GA4 import duplicates"):
                    self.verify(self.capture)

    def test_inactive_receipt_imports_and_other_ga4_events_pass(self):
        cases = (
            ("generate_lead", "GENERATE_LEAD", "REMOVED"), ("generate_lead", "CUSTOM", "HIDDEN"),
            ("purchase", "PURCHASE", "ENABLED"), ("qualify_lead", "QUALIFY_LEAD", "ENABLED"),
            ("close_convert_lead", "CLOSE_CONVERT_LEAD", "ENABLED"), ("form_start", "CUSTOM", "ENABLED"),
        )
        rows = [self.action(event, kind=kind, status=status, action_id=str(990000000001 + index))
                for index, (event, kind, status) in enumerate(cases)]
        self.set_actions(self.capture, *rows)
        self.set_admin()
        result = self.verify(self.capture)
        self.assertEqual(result["actions_checked"], len(rows))
        self.assertEqual(result["active_duplicate_imports"], 0)

    def test_enabled_alternative_needs_current_complete_admin_inventory(self):
        self.set_actions(self.capture, self.action("accepted_copy"))
        with self.assertRaisesRegex(ValueError, "Analytics Admin rule evidence"):
            self.verify(self.capture)
        admin = self.set_admin()
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["create_rules_checked"], 0)
        admin["observed_at_utc"] = utc("19:03:44")
        with self.assertRaisesRegex(ValueError, "Analytics Admin rule evidence"):
            self.verify(self.capture)

    def test_ordered_edits_can_feed_independent_create_rules(self):
        self.set_actions(self.capture, self.action("accepted_copy"))
        edits = [self.edit(self.condition("intermediate"), "source_name", 10),
                 self.edit(self.condition("generate_lead"), "intermediate", 2)]
        creates = [{"eventConditions": [self.condition("source_name")], "destinationEvent": "accepted_copy"}]
        self.set_admin(edits=edits, creates=creates)
        with self.assertRaisesRegex(ValueError, "derived event"):
            self.verify(self.capture)
        edits[0]["processingOrder"] = "1"
        self.set_admin(edits=edits, creates=creates)
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["edit_rules_checked"], 2)

    def test_create_is_not_recursive_and_event_names_stay_case_sensitive(self):
        creates = [
            {"eventConditions": [self.condition("generate_lead")], "destinationEvent": "intermediate"},
            {"eventConditions": [self.condition("intermediate")], "destinationEvent": "accepted_copy"},
        ]
        self.set_actions(self.capture, self.action("accepted_copy"))
        self.set_admin(creates=creates)
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["create_rules_checked"], 2)
        creates[0]["destinationEvent"] = "Accepted_copy"
        self.set_admin(creates=creates)
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["create_rules_checked"], 2)

    def test_localized_event_alias_is_matched_exactly(self):
        self.set_actions(self.capture, self.action("demande_acceptée"))
        self.set_admin(creates=[{"eventConditions": [self.condition("generate_lead")],
                                 "destinationEvent": "demande_acceptée"}])
        with self.assertRaisesRegex(ValueError, "derived event"):
            self.verify(self.capture)

    def test_unknown_predicate_holds_unless_exact_name_excludes_receipt(self):
        self.set_actions(self.capture, self.action("accepted_copy"))
        rule = {"eventConditions": [self.condition(".*lead", operator="REGULAR_EXPRESSION")],
                "destinationEvent": "accepted_copy"}
        self.set_admin(creates=[rule])
        with self.assertRaisesRegex(ValueError, "derived event"):
            self.verify(self.capture)
        rule["eventConditions"].append(self.condition("GENERATE_LEAD", operator="EQUALS_CASE_INSENSITIVE",
                                                       negated=True))
        self.set_admin(creates=[rule])
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["create_rules_checked"], 1)

    def test_possible_dynamic_rename_and_audience_import_hold(self):
        self.set_actions(self.capture, self.action("accepted_copy"))
        self.set_admin(edits=[self.edit(self.condition("generate_lead"), "[[dynamic_name]]", 0)])
        with self.assertRaisesRegex(ValueError, "Runtime event rename"):
            self.verify(self.capture)
        self.set_admin(audiences=[{"eventTrigger": {"eventName": "accepted_copy", "logCondition": "AUDIENCE_JOINED"}}])
        with self.assertRaisesRegex(ValueError, "audience trigger"):
            self.verify(self.capture)

    def test_complete_pagination_and_exact_stream_binding(self):
        self.set_actions(self.capture, self.action("accepted_copy"))
        pages = self.set_admin()["requests"]["eventCreateRules"]
        first = pages[0]
        first["response"]["nextPageToken"] = "next"
        with self.assertRaisesRegex(ValueError, "Incomplete or repeated"):
            self.verify(self.capture)
        second_request = deepcopy(first["request"])
        second_request["query"]["pageToken"] = "next"
        pages.append({"request": second_request, "response": {}})
        self.assertEqual(self.verify(self.capture)["analytics_rules"]["create_rules_checked"], 0)
        second_request["url"] = second_request["url"].replace("16159906474", "999")
        with self.assertRaisesRegex(ValueError, "Unexpected Analytics Admin request"):
            self.verify(self.capture)

    def test_inactive_import_may_omit_owner_but_foreign_owner_holds(self):
        cases = (("HIDDEN", None), ("REMOVED", ""))
        for status, owner in cases:
            with self.subTest(status=status):
                row = self.action(status=status)
                action = row["conversionAction"]
                if owner is None:
                    del action["ownerCustomer"]
                else:
                    action["ownerCustomer"] = owner
                self.set_actions(self.capture, row)
                self.assertEqual(self.verify(self.capture)["actions_checked"], 1)
                action["ownerCustomer"] = OTHER_OWNER
                with self.assertRaises(ValueError):
                    self.verify(self.capture)

    def test_wrong_property_and_incomplete_action_identity_hold(self):
        for field, value in (("propertyId", "9900000000"), ("eventName", "")):
            with self.subTest(field=field):
                row = self.action("form_start")
                row["conversionAction"]["googleAnalytics4Settings"][field] = value
                self.set_actions(self.capture, row)
                with self.assertRaises(ValueError):
                    self.verify(self.capture)
        for field in ("ownerCustomer", "googleAnalytics4Settings"):
            with self.subTest(missing=field):
                row = self.action("form_start")
                del row["conversionAction"][field]
                self.set_actions(self.capture, row)
                with self.assertRaises((KeyError, ValueError)):
                    self.verify(self.capture)

    def test_unresolved_or_different_conversion_owner_holds(self):
        for changes in (
            {"googleAdsConversionCustomer": OTHER_OWNER, "conversionTrackingStatus":
             "CONVERSION_TRACKING_MANAGED_BY_ANOTHER_MANAGER"},
            {"googleAdsConversionCustomer": OTHER_OWNER},
            {"conversionTrackingStatus": "UNKNOWN"},
            {"googleAdsConversionCustomer": ""},
        ):
            with self.subTest(changes=changes):
                capture = deepcopy(self.capture)
                result = capture["requests"]["conversion_owner"][0]["response"]["results"][0]
                result["customer"]["conversionTrackingSetting"].update(changes)
                with self.assertRaises(ValueError):
                    self.verify(capture)

    def test_missing_action_search_page_or_mask_holds(self):
        for field, value in (("nextPageToken", "remaining-actions"), ("totalResultsCount", "1")):
            with self.subTest(field=field):
                capture = deepcopy(self.capture)
                capture["requests"]["ga4_import_actions"][0]["response"][field] = value
                with self.assertRaises(ValueError):
                    self.verify(capture)
        del self.capture["requests"]["ga4_import_actions"][0]["response"]["fieldMask"]
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_active_duplicate_on_later_search_page_holds(self):
        self.set_actions(self.capture, self.action("form_start"))
        pages = self.capture["requests"]["ga4_import_actions"]
        first = pages[0]
        first["response"].update(totalResultsCount="2", nextPageToken="remaining-actions")
        next_request = deepcopy(first["request"])
        next_request["body"]["pageToken"] = first["response"]["nextPageToken"]
        second = page(next_request, [self.action(action_id="990000000002")])
        second["response"]["totalResultsCount"] = "2"
        pages.append(second)
        with self.assertRaisesRegex(ValueError, "duplicates"):
            self.verify(self.capture)

    def test_changed_property_request_holds_even_when_response_is_empty(self):
        body = self.capture["requests"]["ga4_import_actions"][0]["request"]["body"]
        body["query"] = body["query"].replace(OWNED_PROPERTY_ID, "9900000000")
        with self.assertRaises(ValueError):
            self.verify(self.capture)

    def test_missing_request_scope_mismatch_and_invalid_capture_digest_hold(self):
        capture = deepcopy(self.capture)
        del capture["requests"]["ga4_import_actions"]
        with self.assertRaises(ValueError):
            self.verify(capture)
        capture = deepcopy(self.capture)
        capture["scope_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.verify(capture)
        with self.assertRaises(ValueError):
            self.verify(self.capture, capture_pin="unverified")

    def test_capture_must_follow_selected_ads_readback_and_not_be_future_dated(self):
        for observed_time in ("19:03:29", "19:04:01"):
            with self.subTest(observed_time=observed_time):
                self.capture["observed_at_utc"] = utc(observed_time)
                with self.assertRaises(ValueError):
                    self.verify(self.capture)
