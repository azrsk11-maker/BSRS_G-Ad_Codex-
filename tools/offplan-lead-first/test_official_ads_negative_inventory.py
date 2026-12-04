"""Exercise the read-only query pack and assembly with synthetic provider responses."""

from copy import deepcopy
from unittest import TestCase

import official_ads_negative_inventory as loader
from check_offplan_ad_destinations import capture_time
from release_review_ads import planned_scope
from release_review_negatives import DOCUMENT, SCHEMA, SOURCE, verify_effective_negatives
from test_release_review_ads import evidence, pin


FIRST_REQUESTS = {"account_lists", "campaign_criteria", "group_criteria", "campaign_links", "shared_sets"}
MANAGER = "1111111111"
ACCOUNT_SET, CAMPAIGN_SET, UNUSED_SET = "710001", "710002", "710003"
ACCOUNT_KEYWORD, CAMPAIGN_KEYWORD, DIRECT_KEYWORD = "720001", "720002", "720003"


def provider_page(request, rows):
    query = request["body"]["query"]
    fields = query.split("SELECT ", 1)[1].split(" FROM ", 1)[0]
    return {"request": deepcopy(request), "http_status": 200, "response": {
        "fieldMask": ",".join(field.strip() for field in fields.split(",")),
        "totalResultsCount": str(len(rows)), "results": rows,
    }}


class OfficialAdsNegativeInventoryTests(TestCase):
    def setUp(self):
        self.scope = evidence("AE")["ads_scope"]
        account, pools, selected, _ = planned_scope(self.scope)
        self.customer = account.replace("-", "")
        self.campaign = pools["AE"]["id"]
        self.group, = selected["AE"]
        self.scope_pin = pin(self.scope)
        self.keyword_pin = "b" * 64
        self.url_pin = "c" * 64
        self.plan = loader.prepare(self.scope)
        self.capture = {
            "schema": loader.CAPTURE_SCHEMA, "account_id": loader.ACCOUNT, "scope_sha256": self.scope_pin,
            "observed_at_utc": "2026-11-27 19:04:15 UTC", "requests": {},
        }
        self.set_page("account_lists", [{"customerNegativeCriterion": {
            "resourceName": self.resource("customerNegativeCriteria", "700001"),
            "id": "700001", "type": "NEGATIVE_KEYWORD_LIST",
            "negativeKeywordList": {"sharedSet": self.resource("sharedSets", ACCOUNT_SET)},
        }}])
        self.set_page("campaign_criteria", [self.direct(DIRECT_KEYWORD, "ENABLED", "real estate careers"),
                                             self.direct("720004", "PAUSED", "buy dubai apartments")])
        self.set_page("group_criteria", [])
        self.set_page("campaign_links", [self.link(CAMPAIGN_SET)])
        self.set_page("shared_sets", [
            self.shared_set(ACCOUNT_SET, "ACCOUNT_LEVEL_NEGATIVE_KEYWORDS"),
            self.shared_set(CAMPAIGN_SET, "NEGATIVE_KEYWORDS"),
            self.shared_set(UNUSED_SET, "NEGATIVE_KEYWORDS", member_count=1),
        ])

    def resource(self, collection, identifier, owner=None):
        return f"customers/{owner or self.customer}/{collection}/{identifier}"

    def direct(self, identifier, status, text):
        return {"campaignCriterion": {
            "resourceName": self.resource("campaignCriteria", f"{self.campaign}~{identifier}"),
            "campaign": self.resource("campaigns", self.campaign), "criterionId": identifier,
            "negative": True, "type": "KEYWORD", "status": status,
            "keyword": {"text": text, "matchType": "PHRASE"},
        }}

    def link(self, identifier, *, owner=None, status="ENABLED"):
        return {"campaignSharedSet": {
            "resourceName": self.resource("campaignSharedSets", f"{self.campaign}~{identifier}"),
            "campaign": self.resource("campaigns", self.campaign),
            "sharedSet": self.resource("sharedSets", identifier, owner), "status": status,
        }}

    def shared_set(self, identifier, kind, *, status="ENABLED", member_count=1):
        return {"sharedSet": {
            "resourceName": self.resource("sharedSets", identifier), "id": identifier,
            "type": kind, "status": status, "memberCount": str(member_count),
        }}

    def member(self, shared_set, identifier, text):
        return {"sharedCriterion": {
            "resourceName": self.resource("sharedCriteria", f"{shared_set}~{identifier}"),
            "sharedSet": self.resource("sharedSets", shared_set), "criterionId": identifier,
            "type": "KEYWORD", "keyword": {"text": text, "matchType": "EXACT"},
        }}

    def set_page(self, name, rows, plan=None):
        request = (self.plan if plan is None else plan)["requests"][name]
        self.capture["requests"][name] = [provider_page(request, rows)]

    def complete_members(self):
        followup = loader.prepare(self.scope, capture=self.capture)
        name = f"members:{self.customer}"
        self.set_page(name, [self.member(ACCOUNT_SET, ACCOUNT_KEYWORD, "employment visa"),
                             self.member(CAMPAIGN_SET, CAMPAIGN_KEYWORD, "market report")], followup)
        return name

    def assemble(self, *, authorized_owners=()):
        return loader.assemble(self.scope, self.scope_pin, self.keyword_pin, self.url_pin,
                               self.capture, authorized_owners=authorized_owners)

    def test_prepares_only_counted_search_requests_for_the_reviewed_account(self):
        self.assertEqual(set(self.plan["requests"]), FIRST_REQUESTS)
        self.assertEqual(self.plan["unresolved_manager_ids"], [])
        for name, request in self.plan["requests"].items():
            with self.subTest(name=name):
                self.assertEqual(request["method"], "POST")
                self.assertTrue(request["url"].endswith(f"/customers/{self.customer}/googleAds:search"))
                self.assertTrue(request["body"]["searchSettings"]["returnTotalResultsCount"])
                self.assertTrue(request["body"]["query"].startswith("SELECT "))
                self.assertNotIn(" LIMIT ", request["body"]["query"])

    def test_assembles_account_list_active_campaign_negatives_and_empty_group(self):
        self.complete_members()
        inventory = self.assemble()
        self.assertEqual((inventory["schema"], inventory["source"], inventory["account_id"]),
                         (SCHEMA, SOURCE, loader.ACCOUNT))
        self.assertEqual(inventory["scope_sha256"], self.scope_pin)
        self.assertEqual(inventory["keyword_review_sha256"], self.keyword_pin)
        self.assertEqual(inventory["keyword_url_capture_sha256"], self.url_pin)
        self.assertIs(inventory["changes_made"], False)
        self.assertEqual(inventory["account"]["rows"], {
            ACCOUNT_KEYWORD: {"text": "employment visa", "match_type": "EXACT"},
        })
        self.assertEqual(inventory["campaigns"][self.campaign]["rows"], {
            DIRECT_KEYWORD: {"text": "real estate careers", "match_type": "PHRASE"},
        })
        self.assertEqual(inventory["ad_groups"], {self.group: {"total": 0, "other_filters": [], "rows": {}}})
        self.assertEqual(set(inventory["shared_lists"]["rows"]), {CAMPAIGN_SET, UNUSED_SET})
        self.assertEqual(inventory["shared_lists"]["rows"][UNUSED_SET], {
            "attachment_total": 0, "campaign_ids": [], "criteria": None,
        })
        shared = inventory["shared_lists"]["rows"][CAMPAIGN_SET]
        self.assertEqual(shared["campaign_ids"], [self.campaign])
        self.assertEqual(shared["criteria"]["rows"], {
            CAMPAIGN_KEYWORD: {"text": "market report", "match_type": "EXACT"},
        })

    def test_manager_owned_set_requires_explicit_owner_authority(self):
        self.set_page("campaign_links", [self.link("710010", owner=MANAGER)])
        blocked = loader.prepare(self.scope, capture=self.capture)
        self.assertEqual(blocked["unresolved_manager_ids"], [MANAGER])
        self.assertNotIn(f"sets:{MANAGER}", blocked["requests"])
        self.assertNotIn(f"members:{MANAGER}", blocked["requests"])
        with self.assertRaises(ValueError):
            self.assemble()
        allowed = loader.prepare(self.scope, capture=self.capture, authorized_owners=(MANAGER,))
        self.assertEqual(allowed["unresolved_manager_ids"], [])
        self.assertTrue(allowed["requests"][f"sets:{MANAGER}"]["url"].endswith(
            f"/customers/{MANAGER}/googleAds:search"))

        foreign_set = self.shared_set("710010", "NEGATIVE_KEYWORDS")["sharedSet"]
        foreign_set["resourceName"] = self.resource("sharedSets", "710010", MANAGER)
        foreign_member = self.member("710010", "720010", "unrelated service")["sharedCriterion"]
        foreign_member["resourceName"] = self.resource("sharedCriteria", "710010~720010", MANAGER)
        foreign_member["sharedSet"] = foreign_set["resourceName"]
        self.set_page(f"sets:{MANAGER}", [{"sharedSet": foreign_set}], allowed)
        self.set_page(f"members:{MANAGER}", [{"sharedCriterion": foreign_member}], allowed)
        self.set_page(f"members:{self.customer}", [self.member(ACCOUNT_SET, ACCOUNT_KEYWORD, "employment visa")],
                      allowed)
        inventory = self.assemble(authorized_owners=(MANAGER,))
        self.assertEqual(inventory["shared_lists"]["rows"]["710010"]["criteria"]["total"], 1)

    def test_assembled_inventory_feeds_the_existing_release_gate(self):
        self.complete_members()
        inventory = self.assemble()
        positive = {"account_id": loader.ACCOUNT, "groups": {self.group: {"campaign_id": self.campaign,
            "criteria": {"730001": {"text": "buy dubai apartments", "match_type": "EXACT", "status": "Paused"}}}}}
        documents = {DOCUMENT: inventory, "ads_keyword_review": positive,
                     "ads_url_options_capture": {"completed_at_utc": "2026-11-27 19:04:00 UTC"}}
        pins = {DOCUMENT: pin(inventory), "ads_scope": self.scope_pin, "ads_keyword_review": self.keyword_pin,
                "ads_url_options_capture": self.url_pin}
        result = verify_effective_negatives(documents, pins, not_before=capture_time("2026-11-27 19:00:00 UTC"),
                                            now=capture_time("2026-11-27 19:05:00 UTC"))
        self.assertEqual(result["comparisons"], 3)
        self.assertIs(result["launch_authorized"], False)

    def test_rejects_an_inactive_shared_list_returned_by_an_enabled_alone_query(self):
        self.complete_members()
        rows = self.capture["requests"]["shared_sets"][0]["response"]["results"]
        rows[1]["sharedSet"]["status"] = "REMOVED"
        with self.assertRaises(ValueError):
            self.assemble()
        rows[1]["sharedSet"]["status"] = "ENABLED"
        self.set_page("campaign_links", [self.link(CAMPAIGN_SET, status="REMOVED")])
        with self.assertRaises(ValueError):
            self.assemble()

    def test_rejects_wrong_tenant_or_missing_and_duplicate_criterion_ids(self):
        self.complete_members()
        row = self.direct(DIRECT_KEYWORD, "ENABLED", "real estate careers")
        wrong_owner = deepcopy(row)
        wrong_owner["campaignCriterion"]["resourceName"] = self.resource(
            "campaignCriteria", f"{self.campaign}~{DIRECT_KEYWORD}", MANAGER)
        missing_id = deepcopy(row)
        del missing_id["campaignCriterion"]["criterionId"]
        for label, rows in (("wrong owner", [wrong_owner]), ("missing ID", [missing_id]),
                            ("duplicate ID", [row, deepcopy(row)])):
            with self.subTest(label=label):
                self.set_page("campaign_criteria", rows)
                with self.assertRaises((KeyError, ValueError)):
                    self.assemble()

    def test_holds_missing_or_truncated_shared_criteria(self):
        with self.assertRaises(ValueError):
            self.assemble()
        name = self.complete_members()
        response = self.capture["requests"][name][0]["response"]
        response["results"].pop()
        with self.assertRaises(ValueError):
            self.assemble()
        response["totalResultsCount"] = "1"
        with self.assertRaises(ValueError):
            self.assemble()
