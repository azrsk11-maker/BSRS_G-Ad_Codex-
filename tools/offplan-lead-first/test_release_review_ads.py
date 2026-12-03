"""Check the staged Ads join using the existing synthetic receipt producers."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

import check_offplan_ad_destinations as destinations
import check_staffed_schedules as schedules
import test_offplan_activation_scope as activation_fixture
from release_review_ads import (
    ADS_RECEIPT_DOCUMENTS, BUDGET_SCHEMA, BUDGET_SOURCE, EXCLUSIONS_VIEW_SOURCE, LOCATIONS_VIEW_SOURCE,
    SERVING_CAMPAIGN_DETAILS_DOCUMENT, check_staged, verify_ads_evidence, verify_serving_campaign_details,
)
from release_review_budget_search import PAUSED_BUDGET_SEARCH, SCHEMA, SOURCE, prepare_budget_request


pin = activation_fixture.pin
utc = activation_fixture.utc


def native_budget_fixture(summary, *, enabled_ids=()):
    customer = summary["account_id"].replace("-", "")
    result_rows = []
    for row in summary["assignments"].values():
        resource = row["budget_resource_name"]
        campaign = row["nonremoved_attached_campaign_ids"][0]
        result_rows.append({
            "campaign": {"id": campaign, "status": "ENABLED" if campaign in enabled_ids else "PAUSED",
                         "campaignBudget": resource},
            "campaignBudget": {"resourceName": resource, "amountMicros": str(row["amount_micros"]),
                               "period": row["period"]},
            "customer": {"id": customer, "currencyCode": summary["currency_code"]},
        })
    capture = {
        "schema": SCHEMA, "source": SOURCE, "changes_made": False,
        **{key: summary[key] for key in ("account_id", "scope_sha256", "settings_capture_sha256", "observed_at_utc")},
        "pages": [{"request": prepare_budget_request(summary["assignments"]), "http_status": 200,
                   "response": {"fieldMask": "campaign.id,campaign.status,campaign.campaignBudget,"
                                "campaignBudget.resourceName,campaignBudget.amountMicros,campaignBudget.period,"
                                "customer.id,customer.currencyCode",
                                "results": result_rows, "totalResultsCount": "5"}}],
    }
    summary["source_evidence_sha256"] = pin(capture)
    return capture


def location_view_fixture(account, source, rows):
    return {"source": source, "account_id": account, "campaign_filter": "All", "campaign_status": "All",
            "ad_group_status": "All", "other_filters": [], "captured_at_utc": utc("19:03:30"),
            "view_total": len(rows), "rows": rows}


def evidence(*countries, protected_child_at=None, include_ad_capture=False):
    fixture = activation_fixture.OffplanActivationScopeTest()
    fixture.setUp()
    settings, children, scope = fixture.fixture("staged", *countries)
    selected = scope["markets"]
    selected_campaigns = {row["campaign_id"] for row in selected.values()}
    for row in settings["campaigns"][:5]:
        row["language_display"] = "-"
        row["serving_status_display"] = "Paused"
        row["schedule_display"] = "All days, 10:00 AM - 7:00 PM" if row["campaign_id"] in selected_campaigns else "All day"
    start = utc("19:00:00")
    staged_start = start
    if protected_child_at is not None:
        children["AE"]["captured_at_utc"] = protected_child_at
        staged_start = min(start, protected_child_at)
    staged = fixture.verify("staged", (settings, children, scope), not_before=staged_start)
    now = destinations.timestamp(utc("19:04:00"))
    review = {"schema": destinations.REVIEW_SCHEMA, "account_id": fixture.account, "scope_sha256": pin(scope), "ads": []}
    ads = {"schema": destinations.CAPTURE_SCHEMA, "account_id": fixture.account, "changes_made": False,
           "staged_sha256": pin(staged), "views": []}
    ad_id = 990000000050
    for country, market in selected.items():
        for index, group in enumerate(market["offplan_ad_group_ids"]):
            locale = destinations.LOCALES[country][index]
            path = "/enquire/off-plan/" if locale == "en-AE" else f"/off-plan-dubai-{locale.lower()}/"
            url = destinations.SITE + path
            parent = market["campaign_id"]
            identity = {"ad_id": str(ad_id), "campaign_id": parent, "ad_group_id": group}
            review["ads"].append({**identity, "country": country, "locale": locale, "final_url": url})
            ads["views"].append({
                "source": "AUTHENTICATED_GOOGLE_ADS_ADS_VIEW", "campaign_id": parent, "ad_group_id": group,
                "ad_statuses": list(destinations.AD_STATUSES), "other_filters": [], "captured_at_utc": utc("19:02:00"),
                "view_total": 1, "ads": [{**identity, "explicit_status": "Paused", "final_urls": [url], "final_mobile_urls": []}],
            })
            ad_id += 1
    ad_receipt = destinations.verify(ads, review, scope, staged, staged_start, capture_sha256=pin(ads),
                                     review_sha256=pin(review), scope_sha256=pin(scope), staged_sha256=pin(staged), now=now)
    weekly = [{"day": day, "start": "10:00", "end": "19:00", "bid_adjustment_percent": 0} for day in schedules.DAYS]
    detail = {"format": schedules.DETAIL_FORMAT, "account_id": fixture.account, "account_time_zone": schedules.ZONE,
              "settings_sha256": pin(settings), "readback_sources": schedules.SOURCES.copy(),
              "original_source_sha256": "b" * 64, "captured_at_utc": utc("19:03:00"),
              "campaigns": [{"campaign_id": pool["id"], "schedule": deepcopy(weekly) if country in countries else []}
                            for country, pool in fixture.pools.items()]}
    schedule = schedules.build(settings, fixture.reference, pin(settings), pin(fixture.reference), detail=detail,
                               evidence={"detail_sha256": pin(detail), "original_source_sha256": "b" * 64,
                                         "not_before_utc": start}, now=now)
    customer = fixture.account.replace("-", "")
    budgets = {
        "schema": BUDGET_SCHEMA, "provenance": BUDGET_SOURCE, "account_id": fixture.account,
        "currency_code": "AED", "observed_at_utc": utc("19:03:00"),
        "scope_sha256": pin(scope), "settings_capture_sha256": pin(settings), "source_evidence_sha256": "a" * 64,
        "assignments": {
            country: {"budget_resource_name": f"customers/{customer}/campaignBudgets/{9000000 + index}",
                      "amount_micros": pool["average_daily_budget_AED"] * 1_000_000,
                      "period": "DAILY", "nonremoved_attached_campaign_ids": [pool["id"]]}
            for index, (country, pool) in enumerate(fixture.pools.items())
        },
    }
    documents = dict(zip(ADS_RECEIPT_DOCUMENTS, (scope, staged, review, ad_receipt, schedule, budgets), strict=True))
    if include_ad_capture:
        documents["ads_staged_ad_capture"] = ads
    detail_by_parent = {
        row["campaign_id"]: row for row in settings["campaigns"] if row["campaign_id"] in selected_campaigns
    }
    locations = [{"campaign_name": row["campaign_name"], "name": row["location_display"]}
                 for row in settings["campaigns"][:5]]
    exclusions = [{"campaign_name": row["campaign_name"], "name": name}
                  for row in detail_by_parent.values() for name in ("Bangladesh", "Pakistan")]
    campaign_details = {"schema": "bsre.offplan.campaign-detail-readback.v2", "account_id": fixture.account,
                        "scope_sha256": pin(scope), "settings_capture_sha256": pin(settings), "campaigns": {},
                        "geography": {
                            "locations": location_view_fixture(fixture.account, LOCATIONS_VIEW_SOURCE, locations),
                            "exclusions": location_view_fixture(fixture.account, EXCLUSIONS_VIEW_SOURCE, exclusions),
                        }}
    for country, market in selected.items():
        row = detail_by_parent[market["campaign_id"]]
        campaign_details["campaigns"][country] = {
            "captured_at_utc": utc("19:03:30"), "account_id": fixture.account,
            "capture_method": "Authenticated Google Ads Campaigns > Settings, individual Search campaign; direct UI observation",
            "campaign_id": row["campaign_id"], "campaign_name": row["campaign_name"], "campaign_type": "Search",
            "status_display": "Paused", "no_ads_running_banner": True, "provider_config_writes": 0,
            "average_daily_budget_aed": fixture.pools[country]["average_daily_budget_AED"],
            "bidding": {"strategy": "Maximize clicks", "maximum_cpc_enabled": True, "maximum_cpc_aed": 20},
            "geography": {"location": row["location_display"],
                          "target_option": "Presence: People in or regularly in your included locations"},
        }
    return {**documents, "ads_account_settings": settings, "ads_account_reference": fixture.reference,
            "ads_campaign_details": campaign_details}


def repin_account_captures(documents):
    settings_pin = pin(documents["ads_account_settings"])
    reference_pin = pin(documents["ads_account_reference"])
    documents["ads_staged"].update(settings_capture_sha256=settings_pin, reference_sha256=reference_pin)
    documents["ads_destinations"]["staged_sha256"] = pin(documents["ads_staged"])
    documents["ads_schedule"].update(capture_sha256=settings_pin, reference_sha256=reference_pin)
    documents["ads_budget_assignments"]["settings_capture_sha256"] = settings_pin
    documents["ads_campaign_details"]["settings_capture_sha256"] = settings_pin
    return {name: pin(document) for name, document in documents.items()}


class RollbackBudgetProofTests(TestCase):
    def setUp(self):
        self.check = activation_fixture.check
        countries = ("AE", "DE")
        staged = evidence(*countries)
        fixture = activation_fixture.OffplanActivationScopeTest()
        fixture.setUp()
        self.current, self.children, self.scope = inputs = fixture.fixture("rollback", *countries)
        self.reference = staged["ads_account_reference"]
        self.prior = fixture.verify("serving", fixture.fixture("serving", *countries), prior=staged["ads_staged"])
        self.rollback = fixture.verify("rollback", inputs, prior=self.prior)
        staged_budgets = staged["ads_budget_assignments"]
        rollback_budgets = dict(deepcopy(staged_budgets), observed_at_utc=utc("19:07:30"),
                                settings_capture_sha256=pin(self.current))
        self.documents = {
            "staged_receipt": staged["ads_staged"], "staged_settings": staged["ads_account_settings"],
            "staged_budget_assignments": staged_budgets, "staged_budget_search": native_budget_fixture(staged_budgets),
            "rollback_budget_assignments": rollback_budgets, "rollback_budget_search": native_budget_fixture(rollback_budgets),
        }

    def verify(self, documents):
        return self.check.verify_rollback_budgets(
            self.rollback, self.prior, self.current, self.reference, documents,
            {name: pin(document) for name, document in documents.items()},
            not_before=utc("19:06:00"), now=self.check.timestamp(utc("19:08:00")),
        )

    def test_rollback_proves_all_budget_resources_for_two_selected_markets(self):
        result = self.verify(self.documents)
        self.assertEqual(result["status"], "MATCHED_OFFPLAN_ROLLBACK_BUDGET_RESTORATION")
        self.assertEqual(result["budgets_compared"], 5)
        self.assertEqual(self.rollback["selected_markets"], ["AE", "DE"])
        self.assertEqual(self.rollback["enabled_daily_budget_aed"], 0)
        for name, document in self.documents.items():
            self.assertEqual(result[f"{name}_sha256"], pin(document))

    def test_rollback_holds_a_reassigned_equal_amount_budget(self):
        documents = deepcopy(self.documents)
        budgets = documents["rollback_budget_assignments"]
        germany, taiwan = (budgets["assignments"][country] for country in ("DE", "TW"))
        germany["budget_resource_name"], taiwan["budget_resource_name"] = (
            taiwan["budget_resource_name"], germany["budget_resource_name"],
        )
        documents["rollback_budget_search"] = native_budget_fixture(budgets)
        with self.assertRaisesRegex(ValueError, "resources or assignments differ"):
            self.verify(documents)

    def test_rollback_holds_native_legacy_attachment_omission_enabled_or_amount_drift(self):
        for change in ("extra_attachment", "omitted", "enabled", "amount"):
            with self.subTest(change=change):
                documents = deepcopy(self.documents)
                native = documents["rollback_budget_search"]
                response = native["pages"][0]["response"]
                rows = response["results"]
                if change == "extra_attachment":
                    assigned_ids = {row["campaign"]["id"] for row in rows}
                    legacy = next(row for row in self.current["campaigns"] if row["campaign_id"] not in assigned_ids
                                  and row["campaign_state"] == "Paused")
                    extra = deepcopy(rows[0])
                    extra["campaign"]["id"] = legacy["campaign_id"]
                    rows.append(extra)
                elif change == "omitted":
                    rows.pop()
                elif change == "enabled":
                    rows[0]["campaign"]["status"] = "ENABLED"
                else:
                    rows[0]["campaignBudget"]["amountMicros"] = "50000000"
                response["totalResultsCount"] = str(len(rows))
                documents["rollback_budget_assignments"]["source_evidence_sha256"] = pin(native)
                with self.assertRaisesRegex(ValueError, "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"):
                    self.verify(documents)

    def test_rollback_holds_proof_bound_to_other_settings_or_stale_source(self):
        documents = deepcopy(self.documents)
        documents["staged_settings"]["captured_at_utc"] = utc("19:01:01")
        with self.assertRaisesRegex(ValueError, "original staged activation and Settings captures"):
            self.verify(documents)
        for stage, observed_at, reason in (("staged", "19:04:00", "must precede the next stage"),
                                            ("rollback", "19:06:59", "ADS_READBACK_WINDOW_INVALID")):
            with self.subTest(stage=stage):
                documents = deepcopy(self.documents)
                budgets = documents[f"{stage}_budget_assignments"]
                budgets["observed_at_utc"] = utc(observed_at)
                documents[f"{stage}_budget_search"] = native_budget_fixture(budgets)
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(documents)

    def test_rollback_holds_search_bound_to_a_different_activation_scope(self):
        for stage in ("staged", "rollback"):
            with self.subTest(stage=stage):
                documents = deepcopy(self.documents)
                native = documents[f"{stage}_budget_search"]
                native["scope_sha256"] = "e" * 64
                documents[f"{stage}_budget_assignments"]["source_evidence_sha256"] = pin(native)
                with self.assertRaisesRegex(ValueError, "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"):
                    self.verify(documents)

    def test_cli_reports_containment_with_and_without_complete_budget_proof(self):
        with TemporaryDirectory() as directory:
            def saved(name, document):
                path = Path(directory) / f"{name}.json"
                path.write_bytes(json.dumps(document, sort_keys=True).encode("utf-8"))
                return str(path), pin(document)

            args = [sys.executable, "-B", self.check.__file__, "rollback", *saved("settings", self.current),
                    "--reference", saved("reference", self.reference)[0], "--reference-sha256", pin(self.reference),
                    "--scope", saved("scope", self.scope)[0], "--scope-sha256", pin(self.scope),
                    "--prior", saved("prior", self.prior)[0], "--prior-sha256", pin(self.prior),
                    "--not-before", utc("19:06:00")]
            for market, child in self.children.items():
                args += ["--children", market, *saved(market, child)]
            fixture = activation_fixture.OffplanActivationScopeTest()
            fixture.setUp()
            _, staged_children, _ = fixture.fixture("staged", *self.scope["markets"])
            keyword_documents = activation_fixture.rollback_keyword_documents(
                self.documents["staged_settings"], staged_children, self.scope, self.documents["staged_receipt"],
            )
            for name, document in keyword_documents.items():
                args += ["--" + name.replace("_", "-"), *saved(name, document)]
            budget_args = []
            for name, document in self.documents.items():
                if name not in keyword_documents:
                    budget_args += ["--" + name.replace("_", "-"), *saved(name, document)]
            for options, code, status in (
                ([], 0, "AWAITING_NATIVE_BUDGET_READBACK"),
                (budget_args, 0, "MATCHED_OFFPLAN_ROLLBACK_BUDGET_RESTORATION"),
                (budget_args[:-3], 1, "HOLD"),
            ):
                with self.subTest(budget_status=status):
                    result = subprocess.run(args + options, capture_output=True, text=True, check=False, timeout=10)
                    self.assertEqual(result.returncode, code, result.stderr)
                    receipt = json.loads(result.stdout)
                    self.assertTrue(receipt["scope_match"])
                    self.assertEqual(receipt["enabled_daily_budget_aed"], 0)
                    self.assertEqual(receipt["budget_restoration"]["status"], status)


class ReleaseAdsTests(TestCase):
    def test_dated_prelaunch_receipt_can_omit_both_child_digests(self):
        docs = evidence("DE")
        staged = docs["ads_staged"]
        selected = {"DE": set(docs["ads_scope"]["markets"]["DE"]["offplan_ad_group_ids"])}
        args = (staged["scope_sha256"], staged["account_id"], selected, 2500)
        without_capture = dict(staged)
        del without_capture[activation_fixture.check.STAGED_CHILD_CAPTURE]
        with self.assertRaisesRegex(ValueError, "ADS_STAGED_RECEIPT_INVALID"):
            check_staged(without_capture, *args)
        del without_capture[activation_fixture.check.PROTECTED_CHILD_STATES]
        self.assertEqual(check_staged(without_capture, *args), check_staged(staged, *args))

    def setUp(self):
        self.documents = evidence("AE", "DE")
        self.pins = {key: pin(value) for key, value in self.documents.items()}
        self.start = destinations.timestamp(utc("19:00:00"))
        self.now = destinations.timestamp(utc("19:04:00"))

    def verify(self, documents=None, pins=None, *, now=None):
        return verify_ads_evidence(self.documents if documents is None else documents,
                                   self.pins if pins is None else pins,
                                   not_before=self.start, now=self.now if now is None else now)

    def test_partial_scope_preserves_all_pools_and_returns_exact_routes(self):
        result = self.verify()
        self.assertEqual(result["selected_markets"], ["AE", "DE"])
        self.assertEqual(result["selected_average_daily_budget_aed"], 1350)
        self.assertEqual(result["configured_average_daily_budget_aed"], 2500)
        self.assertEqual(result["enabled_average_daily_budget_aed"], 0)
        self.assertIs(result["account_roster_verified"], True)
        self.assertEqual(result["routes"], {
            "/enquire/off-plan/": {"country": "AE", "locale": "en-AE"},
            "/off-plan-dubai-en-de/": {"country": "DE", "locale": "en-DE"},
            "/off-plan-dubai-de-de/": {"country": "DE", "locale": "de-DE"},
        })
        self.assertEqual(result["scope_sha256"], self.pins["ads_scope"])
        self.assertEqual(result["staged_sha256"], self.pins["ads_staged"])
        self.assertEqual(result["schedule_receipt_sha256"], self.pins["ads_schedule"])
        self.assertEqual(result["budget_assignments_sha256"], self.pins["ads_budget_assignments"])
        self.assertEqual(result["settings_capture_sha256"], self.documents["ads_schedule"]["capture_sha256"])
        self.assertEqual(result["latest_readback_utc"], utc("19:03:30"))

    def test_equal_visible_amounts_do_not_prove_independent_budget_resources(self):
        docs = deepcopy(self.documents)
        assignments = docs["ads_budget_assignments"]["assignments"]
        self.assertEqual(assignments["DE"]["amount_micros"], assignments["TW"]["amount_micros"])
        assignments["TW"]["budget_resource_name"] = assignments["DE"]["budget_resource_name"]
        pins = {**self.pins, "ads_budget_assignments": pin(docs["ads_budget_assignments"])}
        with self.assertRaisesRegex(ValueError, "ADS_BUDGET_ASSIGNMENTS_INVALID"):
            self.verify(docs, pins)

    def test_native_budget_search_required_and_bound_to_claims(self):
        with self.assertRaisesRegex(ValueError, "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"):
            verify_ads_evidence(self.documents, self.pins, not_before=self.start, now=self.now,
                                require_native_budget=True)
        summary = self.documents["ads_budget_assignments"]
        capture = native_budget_fixture(summary)
        self.documents[PAUSED_BUDGET_SEARCH] = capture
        self.pins = {name: pin(value) for name, value in self.documents.items()}
        result = verify_ads_evidence(self.documents, self.pins, not_before=self.start, now=self.now,
                                     require_native_budget=True)
        self.assertEqual(result["budget_assignment_search_sha256"], pin(capture))

        # Re-pin both copies to exercise the source fields rather than their old digests.
        actions = (
            lambda page: page["response"]["results"][0]["campaignBudget"].update(amountMicros="1000000001"),
            lambda page: page["response"]["results"][0]["campaignBudget"].update(period="CUSTOM_PERIOD"),
            lambda page: page["response"]["results"][0]["campaign"].update(status="ENABLED"),
            lambda page: page["response"]["results"][0]["campaign"].update(id="9876543210"),
            lambda page: page["response"]["results"][0]["customer"].update(currencyCode="USD"),
            lambda page: page["response"]["results"].__setitem__(1, deepcopy(page["response"]["results"][0])),
            lambda page: page["response"].update(nextPageToken="missing-second-page"),
            lambda page: page["request"]["body"].update(query=page["request"]["body"]["query"] + " LIMIT 5"),
        )
        for mutate in actions:
            with self.subTest(mutate=mutate):
                documents = deepcopy(self.documents)
                source = documents[PAUSED_BUDGET_SEARCH]
                mutate(source["pages"][0])
                documents["ads_budget_assignments"]["source_evidence_sha256"] = pin(source)
                pins = {name: pin(value) for name, value in documents.items()}
                with self.assertRaisesRegex(ValueError, "ADS_NATIVE_BUDGET_ASSIGNMENTS_INVALID"):
                    self.verify(documents, pins)

    def test_budget_must_cover_every_fixed_pool_and_only_its_own_campaign(self):
        for changes in (
            {"nonremoved_attached_campaign_ids": ["1234567890"]},
            {"nonremoved_attached_campaign_ids": [
                self.documents["ads_scope"]["markets"]["AE"]["campaign_id"], "1234567890",
            ]},
            {"period": "CUSTOM_PERIOD"}, {"amount_micros": 1000},
            {"budget_resource_name": "customers/1234567890/campaignBudgets/99999"},
        ):
            with self.subTest(changes=changes):
                docs = deepcopy(self.documents)
                docs["ads_budget_assignments"]["assignments"]["AE"].update(changes)
                pins = {**self.pins, "ads_budget_assignments": pin(docs["ads_budget_assignments"])}
                with self.assertRaisesRegex(ValueError, "ADS_BUDGET_ASSIGNMENTS_INVALID"):
                    self.verify(docs, pins)
        docs = deepcopy(self.documents)
        del docs["ads_budget_assignments"]["assignments"]["TW"]
        pins = {**self.pins, "ads_budget_assignments": pin(docs["ads_budget_assignments"])}
        with self.assertRaisesRegex(ValueError, "ADS_BUDGET_ASSIGNMENTS_INVALID"):
            self.verify(docs, pins)

    def test_budget_document_cannot_be_reused_with_another_grid_or_window(self):
        for fields, error in (
            ({"settings_capture_sha256": "f" * 64}, "ADS_BUDGET_ASSIGNMENTS_INVALID"),
            ({"observed_at_utc": utc("18:59:59")}, "ADS_READBACK_WINDOW_INVALID"),
            ({"observed_at_utc": utc("19:05:00")}, "ADS_READBACK_WINDOW_INVALID"),
        ):
            with self.subTest(fields=fields):
                docs = deepcopy(self.documents)
                docs["ads_budget_assignments"].update(fields)
                pins = {**self.pins, "ads_budget_assignments": pin(docs["ads_budget_assignments"])}
                with self.assertRaisesRegex(ValueError, error):
                    self.verify(docs, pins)

    def test_all_markets_keep_the_exact_budget_and_url_families(self):
        documents = evidence("TW", "IN", "FR", "DE", "AE")
        result = self.verify(documents, {key: pin(value) for key, value in documents.items()})
        self.assertEqual(result["selected_markets"], ["AE", "DE", "FR", "IN", "TW"])
        self.assertEqual(result["selected_average_daily_budget_aed"], 2500)
        self.assertEqual({path for path, row in result["routes"].items() if row["locale"].startswith("en-")},
                         {"/enquire/off-plan/", "/off-plan-dubai-en-de/", "/off-plan-dubai-en-fr/",
                          "/off-plan-dubai-en-in/", "/off-plan-dubai-en-tw/"})

    def test_selected_subset_excluding_uae_still_requires_its_protected_child_readback(self):
        documents = evidence("IN")
        pins = {key: pin(value) for key, value in documents.items()}
        valid = self.verify(documents, pins)
        self.assertEqual(valid["selected_average_daily_budget_aed"], 500)
        self.assertEqual(valid["selected_markets"], ["IN"])
        documents["ads_staged"]["child_readback_markets"] = ["IN"]
        with self.assertRaisesRegex(ValueError, "^ADS_STAGED_RECEIPT_INVALID$"):
            self.verify(documents, pins)

    def test_selected_subset_rejects_staging_with_an_older_protected_child_capture(self):
        stale_time = utc("18:59:59")
        documents = evidence("IN", protected_child_at=stale_time)
        staged = documents["ads_staged"]
        self.assertEqual(staged["earliest_readback_utc"], stale_time)
        self.assertEqual(staged["latest_readback_utc"], utc("19:01:00"))
        # Keep the other join inputs aligned with the requested window.
        documents["ads_destinations"]["not_before_utc"] = utc("19:00:00")
        pins = {key: pin(value) for key, value in documents.items()}
        with self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
            self.verify(documents, pins)

        del staged["earliest_readback_utc"]
        pins["ads_staged"] = pin(staged)
        with self.assertRaisesRegex(ValueError, "^ADS_STAGED_RECEIPT_INVALID$"):
            self.verify(documents, pins)

    def test_staged_receipt_cannot_be_serving_unpaused_resale_or_reallocated(self):
        for field, value in (("stage", "serving"), ("uae_resale_ad_group_state", "Enabled"),
                             ("enabled_daily_budget_aed", False), ("configured_daily_budget_aed", 1350)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^ADS_STAGED_RECEIPT_INVALID$"):
                documents = deepcopy(self.documents)
                documents["ads_staged"][field] = value
                self.verify(documents)

    def test_reviewed_scope_cannot_select_resale_or_conflicting_market_child(self):
        for country, group in (("AE", "204397706314"), ("DE", "204397706154")):
            with self.subTest(country=country), self.assertRaisesRegex(ValueError, "^ADS_REVIEWED_SCOPE_INVALID$"):
                documents = deepcopy(self.documents)
                documents["ads_scope"]["markets"][country]["offplan_ad_group_ids"] = [group]
                self.verify(documents)

    def test_crossed_scope_review_and_stage_pins_or_inherited_claims_hold(self):
        for field, changed in (("scope_sha256", "a" * 64), ("review_sha256", "a" * 64), ("staged_sha256", "a" * 64),
                               ("inherited_assets_and_url_overrides_verified", True), ("reviewed_ads_matched", 1)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^ADS_DESTINATION_RECEIPT_INVALID$"):
                documents = deepcopy(self.documents)
                documents["ads_destinations"][field] = changed
                self.verify(documents)

    def test_review_binds_ads_to_exact_selected_groups_and_public_urls(self):
        for field, changed in (("final_url", destinations.SITE + "/different/"), ("ad_group_id", "999999999990")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^ADS_DESTINATION_REVIEW_INVALID$"):
                documents = deepcopy(self.documents)
                documents["ads_destination_review"]["ads"][0][field] = changed
                self.verify(documents)

    def test_schedule_requires_same_settings_and_reference_and_detail(self):
        for field, changed in (("capture_sha256", "a" * 64), ("reference_sha256", "b" * 64),
                               ("weekly_detail_supplied", False), ("weekly_detail_evidence", None)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^ADS_SCHEDULE_RECEIPT_INVALID$"):
                documents = deepcopy(self.documents)
                documents["ads_schedule"][field] = changed
                self.verify(documents)
        documents = deepcopy(self.documents)
        selected = next(row for row in documents["ads_schedule"]["campaigns"] if row["country"] == "AE")
        selected["state"] = "GRID_OR_WEEKLY_DETAIL_DIFFERS"
        with self.assertRaisesRegex(ValueError, "^ADS_SELECTED_SCHEDULE_NOT_MATCHED$"):
            self.verify(documents)

    def test_window_rejects_stale_future_or_unsequenced_readbacks(self):
        for document, field, changed in (("ads_staged", "latest_readback_utc", utc("18:59:00")),
                                         ("ads_destinations", "latest_ad_readback_utc", utc("19:01:00")),
                                         ("ads_destinations", "latest_ad_readback_utc", utc("19:05:00")),
                                         ("ads_schedule", "captured_at_utc", utc("19:02:00")),
                                         ("ads_destinations", "not_before_utc", utc("19:00:01"))):
            with self.subTest(document=document, field=field), self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
                documents = deepcopy(self.documents)
                documents[document][field] = changed
                self.verify(documents)
        with self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
            self.verify(now=self.now.replace(tzinfo=None))

    def test_missing_pins_or_document_hold(self):
        for name in ADS_RECEIPT_DOCUMENTS:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "^ADS_REVIEWED_DOCUMENTS_REQUIRED$"):
                self.verify(pins={key: value for key, value in self.pins.items() if key != name})
        with self.assertRaisesRegex(ValueError, "^ADS_REVIEWED_DOCUMENTS_REQUIRED$"):
            self.verify(documents={})

    def test_account_captures_require_exact_original_document_pins(self):
        for name in ("ads_account_settings", "ads_account_reference"):
            with self.subTest(document=name), self.assertRaisesRegex(ValueError, "^ADS_ACCOUNT_ROSTER_INVALID$"):
                self.verify(pins={**self.pins, name: "f" * 64})

    def test_rechecks_legacy_states_even_when_repinning_the_normalized_receipts(self):
        documents = deepcopy(self.documents)
        settings = documents["ads_account_settings"]
        settings["campaigns"][5]["campaign_state"] = "Enabled"
        settings["observed_campaign_states"] = {"Paused": 20, "Removed": 3, "Enabled": 1}
        with self.assertRaisesRegex(ValueError, "^ADS_ACCOUNT_ROSTER_INVALID$"):
            self.verify(documents, repin_account_captures(documents))

    def test_same_counts_cannot_hide_changed_legacy_identity_or_state(self):
        for changed in ("identity", "status"):
            documents = deepcopy(self.documents)
            rows = documents["ads_account_settings"]["campaigns"]
            if changed == "identity":
                rows[5]["campaign_id"] = "999999999999"
            else:
                rows[5]["campaign_state"] = "Removed"
                rows[-1]["campaign_state"] = "Paused"
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "^ADS_ACCOUNT_ROSTER_INVALID$"):
                self.verify(documents, repin_account_captures(documents))

    def test_current_and_reference_capture_times_must_match_their_roles(self):
        for name, time in (("ads_account_settings", "19:01:01"), ("ads_account_reference", "19:00:00")):
            documents = deepcopy(self.documents)
            documents[name]["captured_at_utc"] = utc(time)
            with self.subTest(document=name), self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
                self.verify(documents, repin_account_captures(documents))

    def test_search_detail_must_cover_the_exact_selected_parents(self):
        for field, altered in (
            ("scope_sha256", "a" * 64),
            ("settings_capture_sha256", "a" * 64),
            ("campaigns", {"AE": self.documents["ads_campaign_details"]["campaigns"]["AE"]}),
        ):
            with self.subTest(field=field):
                documents = deepcopy(self.documents)
                details = documents["ads_campaign_details"]
                details[field] = altered
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
                    self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})

    def test_search_detail_must_prove_native_presence_and_cpc_controls(self):
        for section, field, altered in (
            (None, "campaign_id", "999999999999"),
            (None, "provider_config_writes", 1),
            (None, "capture_method", "Settings grid only"),
            (None, "average_daily_budget_aed", 320),
            ("bidding", "maximum_cpc_enabled", False),
            ("bidding", "maximum_cpc_aed", 21),
            ("geography", "target_option", "Presence or interest"),
            ("geography", "location", "Germany"),
        ):
            with self.subTest(field=field):
                documents = deepcopy(self.documents)
                details = documents["ads_campaign_details"]
                ae = details["campaigns"]["AE"]
                (ae[section] if section else ae)[field] = altered
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
                    self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})

    def test_search_detail_must_be_within_the_current_action_window(self):
        for changed in ("18:59:59", "19:04:01"):
            with self.subTest(time=changed):
                documents = deepcopy(self.documents)
                details = documents["ads_campaign_details"]
                details["campaigns"]["DE"]["captured_at_utc"] = utc(changed)
                with self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
                    self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})

    def test_complete_native_location_views_preserve_legacy_rows_outside_selected_scope(self):
        documents = evidence("AE", "DE", "FR", "IN", "TW")
        details = documents["ads_campaign_details"]
        locations, exclusions = details["geography"].values()
        legacy = documents["ads_account_settings"]["campaigns"][-1]["campaign_name"]
        locations["rows"].extend([{"campaign_name": legacy, "name": "Dubai"}] * 2)
        taiwan = next(row for row in locations["rows"] if row["name"] == "Taiwan")
        taiwan.update(target_type="Region", criterion_id="2158")
        exclusions["rows"].extend([{"campaign_name": legacy, "name": "Dubai"}] * 2)
        for view in (locations, exclusions):
            view["view_total"] = len(view["rows"])
        result = self.verify(documents, {name: pin(value) for name, value in documents.items()})
        self.assertEqual(result["selected_markets"], ["AE", "DE", "FR", "IN", "TW"])

    def test_location_inventory_must_match_each_selected_campaign(self):
        for table, update in (
            ("locations", {"name": "France"}),
            ("locations", {"criterion_id": "2250"}),
            ("locations", {"target_type": "City"}),
            ("locations", {"campaign_name": "Unobserved campaign"}),
            ("locations", {"campaign_name": self.documents["ads_campaign_details"]["campaigns"]["DE"]["campaign_name"]}),
            ("exclusions", {"name": "France"}),
            ("exclusions", {"criterion_id": "2250"}),
        ):
            with self.subTest(table=table, update=update):
                documents = deepcopy(self.documents)
                details = documents["ads_campaign_details"]
                details["geography"][table]["rows"][0].update(update)
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_GEOGRAPHY_INVALID$"):
                    self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})

    def test_location_inventory_rejects_any_extra_selected_location_or_exclusion(self):
        for table, name in (("locations", "Bangladesh"), ("locations", "United Arab Emirates"),
                            ("exclusions", "Bangladesh"), ("exclusions", "Dubai")):
            with self.subTest(table=table, location=name):
                documents = deepcopy(self.documents)
                details = documents["ads_campaign_details"]
                view = details["geography"][table]
                view["rows"].append({"campaign_name": details["campaigns"]["AE"]["campaign_name"], "name": name})
                view["view_total"] = len(view["rows"])
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_GEOGRAPHY_INVALID$"):
                    self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})

    def test_both_location_views_must_be_complete_unfiltered_and_current(self):
        for table in ("locations", "exclusions"):
            for field, value, expected in (
                ("view_total", 100, "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("account_id", "000-000-0000", "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("campaign_filter", "Current campaign", "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("campaign_status", "Enabled", "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("ad_group_status", "Enabled", "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("other_filters", ["contains"], "ADS_CAMPAIGN_GEOGRAPHY_INVALID"),
                ("captured_at_utc", utc("18:59:59"), "ADS_READBACK_WINDOW_INVALID"),
                ("captured_at_utc", utc("19:04:01"), "ADS_READBACK_WINDOW_INVALID"),
            ):
                with self.subTest(table=table, field=field, expected=expected):
                    documents = deepcopy(self.documents)
                    details = documents["ads_campaign_details"]
                    details["geography"][table][field] = value
                    with self.assertRaisesRegex(ValueError, f"^{expected}$"):
                        self.verify(documents, {**self.pins, "ads_campaign_details": pin(details)})


def serving_geography_evidence(*countries):
    documents = evidence(*countries)
    fixture = activation_fixture.OffplanActivationScopeTest()
    fixture.setUp()
    settings, children, scope = fixture.fixture("serving", *countries)
    serving = fixture.verify("serving", (settings, children, scope))
    details = deepcopy(documents["ads_campaign_details"])
    details["settings_capture_sha256"] = pin(settings)
    for row in details["campaigns"].values():
        row.update(status_display="Enabled", no_ads_running_banner=False, captured_at_utc="2026-11-27T19:04:01.299Z")
    details["geography"]["locations"]["captured_at_utc"] = "2026-11-27T19:04:02.699Z"
    details["geography"]["exclusions"]["captured_at_utc"] = "2026-11-27T19:04:03.757Z"
    return {**documents, "ads_serving": serving, "ads_serving_account_settings": settings,
            SERVING_CAMPAIGN_DETAILS_DOCUMENT: details}


class ServingCampaignDetailsTests(TestCase):
    def verify(self, documents, *, start="19:04:00", end="19:04:05"):
        return verify_serving_campaign_details(documents, {name: pin(value) for name, value in documents.items()},
                                               not_before=destinations.timestamp(utc(start)),
                                               now=destinations.timestamp(utc(end)))

    def test_five_exact_serving_targets_exclusions_and_presence_match(self):
        documents = serving_geography_evidence("AE", "DE", "FR", "IN", "TW")
        views = documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]["geography"]
        taiwan = next(row for row in views["locations"]["rows"] if row["name"] == "Taiwan")
        taiwan.update(target_type="Region", criterion_id="2158")
        legacy = documents["ads_serving_account_settings"]["campaigns"][-1]["campaign_name"]
        views["exclusions"]["rows"].append({"campaign_name": legacy, "name": "Dubai"})
        views["exclusions"]["view_total"] += 1
        latest = self.verify(documents)
        self.assertEqual(latest.isoformat(), "2026-11-27T19:04:03.757000+00:00")

    def test_cannot_reuse_staged_details_or_mismatched_serving_settings(self):
        documents = serving_geography_evidence("AE")
        missing = {name: value for name, value in documents.items() if name != SERVING_CAMPAIGN_DETAILS_DOCUMENT}
        with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
            self.verify(missing)
        documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]["settings_capture_sha256"] = pin(documents["ads_account_settings"])
        with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
            self.verify(documents)
        documents = serving_geography_evidence("AE")
        documents["ads_serving_account_settings"]["no_ads_running"] = False
        with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
            self.verify(documents)

    def test_serving_settings_must_show_the_selected_enabled_parent(self):
        documents = serving_geography_evidence("AE")
        serving, capture = documents["ads_serving"], documents["ads_serving_account_settings"]
        selected = documents["ads_scope"]["markets"]["AE"]["campaign_id"]
        row = next(row for row in capture["campaigns"] if row["campaign_id"] == selected)
        row["campaign_state"] = "Paused"
        serving["settings_capture_sha256"] = pin(capture)
        documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]["settings_capture_sha256"] = pin(capture)
        with self.assertRaisesRegex(ValueError, "^ADS_ACCOUNT_ROSTER_INVALID$"):
            self.verify(documents)

    def test_serving_rejects_missing_extra_or_mismatched_native_targets_and_exclusions(self):
        for table, rows in (("exclusions", []), ("exclusions", ["Bangladesh"]),
                            ("exclusions", ["Bangladesh", "Dubai"]),
                            ("exclusions", ["Bangladesh", "Pakistan", "Dubai"]),
                            ("locations", ["Germany"]), ("locations", ["United Arab Emirates", "Dubai"])):
            with self.subTest(table=table, rows=rows):
                documents = serving_geography_evidence("AE")
                details = documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]
                exact_parent = details["campaigns"]["AE"]["campaign_name"]
                details["geography"][table].update(view_total=len(rows),
                                                   rows=[{"name": name, "campaign_name": exact_parent} for name in rows])
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_GEOGRAPHY_INVALID$"):
                    self.verify(documents)

    def test_serving_requires_exact_presence_cap_status_and_observed_provider_banner(self):
        for section, key, value in (("geography", "target_option", "Presence or interest"),
                                    ("bidding", "maximum_cpc_aed", 21),
                                    (None, "status_display", "Paused"), (None, "no_ads_running_banner", None)):
            with self.subTest(key=key):
                documents = serving_geography_evidence("AE")
                campaign = documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]["campaigns"]["AE"]
                (campaign[section] if section else campaign)[key] = value
                with self.assertRaisesRegex(ValueError, "^ADS_CAMPAIGN_DETAIL_INVALID$"):
                    self.verify(documents)
        documents = serving_geography_evidence("AE")
        documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]["campaigns"]["AE"]["no_ads_running_banner"] = True
        self.verify(documents)

    def test_every_serving_detail_must_follow_settings_and_remain_in_the_action_window(self):
        for kind in ("campaigns", "locations", "exclusions"):
            for observed, start in ((utc("19:04:00"), "19:04:00"), ("2026-11-27T19:04:00.999Z", "19:04:01"),
                                    ("2026-11-27T19:04:05.001Z", "19:04:00")):
                with self.subTest(kind=kind, observed=observed, start=start):
                    documents = serving_geography_evidence("AE")
                    details = documents[SERVING_CAMPAIGN_DETAILS_DOCUMENT]
                    row = details["campaigns"]["AE"] if kind == "campaigns" else details["geography"][kind]
                    row["captured_at_utc"] = observed
                    with self.assertRaisesRegex(ValueError, "^ADS_READBACK_WINDOW_INVALID$"):
                        self.verify(documents, start=start)
