"""Exercise exact configured ad destinations with synthetic Ads captures."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_offplan_ad_destinations as check
import test_offplan_activation_scope as staged_fixture


class AdDestinationReadbackTest(TestCase):
    def setUp(self):
        fixture = staged_fixture.OffplanActivationScopeTest()
        fixture.setUp()
        self.activation_fixture = fixture
        current = fixture.fixture("staged", "AE", "DE")
        self.scope = current[2]
        self.staged = fixture.verify("staged", current)
        self.start = staged_fixture.utc("19:00:00")
        self.now = check.timestamp(staged_fixture.utc("19:04:00"))
        self.review = {"schema": check.REVIEW_SCHEMA, "account_id": fixture.account,
                       "scope_sha256": staged_fixture.pin(self.scope), "ads": []}
        self.capture = {"schema": check.CAPTURE_SCHEMA, "account_id": fixture.account, "changes_made": False,
                        "staged_sha256": staged_fixture.pin(self.staged), "views": []}
        routes = (("AE", 0, "en-AE", "/enquire/off-plan/"),
                  ("DE", 0, "en-DE", "/off-plan-dubai-en-de/"),
                  ("DE", 1, "de-DE", "/off-plan-dubai-de-de/"))
        for index, (country, group, locale, path) in enumerate(routes):
            identity = {"ad_id": str(990000000050 + index), "campaign_id": fixture.pools[country]["id"],
                        "ad_group_id": fixture.groups[country][group]}
            url = check.SITE + path
            self.review["ads"].append({**identity, "country": country, "locale": locale, "final_url": url})
            self.capture["views"].append({
                "source": "AUTHENTICATED_GOOGLE_ADS_ADS_VIEW", "campaign_id": identity["campaign_id"],
                "ad_group_id": identity["ad_group_id"], "ad_statuses": check.AD_STATUSES.copy(),
                "other_filters": [], "captured_at_utc": staged_fixture.utc("19:02:00"), "view_total": 1,
                "ads": [{**identity, "explicit_status": "Paused", "final_urls": [url],
                         "final_mobile_urls": [url] if index else []}],
            })

    def verify(self, *, capture=None, review=None, scope=None, staged=None, start=None, now=None, **transition):
        capture = self.capture if capture is None else capture
        review = self.review if review is None else review
        scope = self.scope if scope is None else scope
        staged = self.staged if staged is None else staged
        pin = staged_fixture.pin
        return check.verify(capture, review, scope, staged, self.start if start is None else start,
                            capture_sha256=pin(capture), review_sha256=pin(review), scope_sha256=pin(scope),
                            staged_sha256=pin(staged), now=self.now if now is None else now, **transition)

    def transition(self, stage, *, oldest_child_at=None):
        baseline = deepcopy(self.capture)
        view = baseline["views"][0]
        for index, status in enumerate(("Paused", "Removed")):
            view["ads"].append(dict(view["ads"][0], ad_id=str(990000000080 + index), explicit_status=status,
                                    final_urls=None, final_mobile_urls=None))
        view["view_total"] = len(view["ads"])
        baseline_receipt = self.verify(capture=baseline)
        activation_inputs = self.activation_fixture.fixture(stage, "AE", "DE")
        if oldest_child_at is not None:
            activation_inputs[1]["AE"]["captured_at_utc"] = oldest_child_at
        activation = self.activation_fixture.verify(stage, activation_inputs, not_before=oldest_child_at)
        start, _, end = map(staged_fixture.utc, staged_fixture.WINDOWS[stage])
        pin = staged_fixture.pin
        capture = dict(deepcopy(baseline), stage=stage, activation_sha256=pin(activation),
                       staged_ad_receipt_sha256=pin(baseline_receipt))
        for view in capture["views"]:
            view["captured_at_utc"] = end
            if stage == "serving":
                view["ads"][0]["explicit_status"] = "Enabled"
        return dict(stage=stage, capture=capture, start=start, now=check.timestamp(end),
                    activation=activation, activation_sha256=pin(activation), staged_ad_capture=baseline,
                    staged_ad_capture_sha256=pin(baseline), staged_ad_receipt=baseline_receipt,
                    staged_ad_receipt_sha256=pin(baseline_receipt))

    def test_matches_only_reviewed_configured_destinations(self):
        view = self.capture["views"][0]
        for status, ad_id in (("Removed", "990000000080"), ("Paused", "990000000081")):
            view["ads"].append(dict(view["ads"][0], ad_id=ad_id, explicit_status=status,
                                    final_urls=None, final_mobile_urls=None))
            view["view_total"] += 1
        result = self.verify()
        self.assertIs(result["configured_ad_destinations_verified"], True)
        self.assertEqual(result["status"], "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS")
        self.assertEqual(result["account_id"], self.activation_fixture.account)
        self.assertEqual(result["not_before_utc"], self.start)
        self.assertEqual(result["latest_ad_readback_utc"], staged_fixture.utc("19:02:00"))
        self.assertEqual((result["selected_groups"], result["ad_rows_compared"], result["reviewed_ads_matched"]),
                         (3, 5, 3))
        for field in check.HELD_GATES:
            self.assertIs(result[field], False)
        for label, document in (("capture", self.capture), ("review", self.review),
                                ("scope", self.scope), ("staged", self.staged)):
            self.assertEqual(result[f"{label}_sha256"], staged_fixture.pin(document))
        self.assertNotIn(self.review["ads"][0]["ad_id"], json.dumps(result))

    def test_review_requires_every_group_and_english_for_each_country(self):
        review = deepcopy(self.review)
        review["ads"].pop()
        with self.assertRaisesRegex(ValueError, "group has no reviewed ad"):
            self.verify(review=review)
        row = self.review["ads"][1]
        row.update(locale="de-DE", final_url=check.SITE + "/off-plan-dubai-de-de/")
        with self.assertRaisesRegex(ValueError, "country has no reviewed English ad"):
            self.verify()

    def test_review_holds_invalid_country_locale_url_and_duplicate_ids(self):
        for key, value, reason in (
            ("country", "FR", "country, parent or group"),
            ("locale", "", "reviewed locale"),
            ("locale", "fr-FR", "reviewed locale"),
            ("final_url", check.SITE + "/enquire/resale/", "exact off-plan locale route"),
            ("ad_id", self.review["ads"][0]["ad_id"], "duplicate reviewed ad ID"),
        ):
            with self.subTest(key=key, value=value):
                review = deepcopy(self.review)
                review["ads"][1][key] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(review=review)

    def test_exact_url_is_required_for_each_desktop_and_mobile_value(self):
        url = self.review["ads"][0]["final_url"]
        for field, values in (
            ("final_urls", [url.removesuffix("/")]),
            ("final_urls", [url + "?to=redirect"]),
            ("final_urls", ["https://example.test/enquire/off-plan/"]),
            ("final_urls", [url, url]),
            ("final_urls", []),
            ("final_mobile_urls", [url + "#alternate"]),
            ("final_mobile_urls", None),
        ):
            with self.subTest(field=field, values=values):
                capture = deepcopy(self.capture)
                capture["views"][0]["ads"][0][field] = values
                with self.assertRaisesRegex(ValueError, "final URL differs"):
                    self.verify(capture=capture)

    def test_missing_incomplete_or_misbound_views_hold(self):
        capture = deepcopy(self.capture)
        capture["views"].pop()
        with self.assertRaisesRegex(ValueError, "Missing complete Ads readback"):
            self.verify(capture=capture)
        for field, value, reason in (
            ("view_total", 2, "view total"),
            ("view_total", True, "view total"),
            ("campaign_id", self.capture["views"][1]["campaign_id"], "selected group view"),
            ("ad_statuses", ["Paused"], "all-status Ads view"),
            ("other_filters", ["Responsive search ad"], "no extra filters"),
        ):
            with self.subTest(field=field, value=value):
                capture = deepcopy(self.capture)
                capture["views"][0][field] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(capture=capture)

    def test_missing_removed_misbound_duplicate_or_unexpected_enabled_ad_holds(self):
        for field, value, reason in (
            ("ad_id", "990000000080", "reviewed ad is missing"),
            ("ad_id", self.capture["views"][0]["ads"][0]["ad_id"], "duplicate ad readback identity"),
            ("ad_group_id", self.capture["views"][2]["ad_group_id"], "ad readback identity"),
            ("explicit_status", "Removed", "Reviewed ad must be paused"),
        ):
            with self.subTest(field=field, value=value):
                capture = deepcopy(self.capture)
                capture["views"][1]["ads"][0][field] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(capture=capture)
        view = self.capture["views"][1]
        view["ads"].append(dict(view["ads"][0], ad_id="990000000080", explicit_status="Enabled"))
        view["view_total"] += 1
        with self.assertRaisesRegex(ValueError, "Unexpected enabled ad"):
            self.verify()

    def test_wrong_account_or_scope_and_stale_receipt_hold(self):
        for document, field, value, reason in (
            ("review", "scope_sha256", "0" * 64, "review account or scope"),
            ("staged", "scope_sha256", "0" * 64, "exact reviewed scope"),
            ("staged", "stage", "rollback", "matched, paused staged receipt"),
            ("capture", "account_id", "000-000-0000", "readback account"),
            ("capture", "staged_sha256", "0" * 64, "staged binding"),
            ("capture", "changes_made", True, "read-only status"),
        ):
            with self.subTest(document=document, field=field):
                altered = dict(getattr(self, document), **{field: value})
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(**{document: altered})
        with self.assertRaisesRegex(ValueError, "Staged receipt must be current"):
            self.verify(start=staged_fixture.utc("19:02:00"))
        with self.assertRaisesRegex(ValueError, "current Dubai date"):
            self.verify(start="2026-11-26 19:00:00 UTC")
        self.capture["views"][0]["captured_at_utc"] = self.staged["latest_readback_utc"]
        with self.assertRaisesRegex(ValueError, "must follow the staged readbacks"):
            self.verify()

    def test_staged_receipt_rejects_a_child_capture_before_the_action_window(self):
        oldest_child_at = staged_fixture.utc("18:59:59")
        inputs = self.activation_fixture.fixture("staged", "AE", "DE")
        inputs[1]["AE"]["captured_at_utc"] = oldest_child_at
        staged = self.activation_fixture.verify("staged", inputs, not_before=oldest_child_at)
        capture = dict(self.capture, staged_sha256=staged_fixture.pin(staged))
        with self.assertRaisesRegex(ValueError, "Staged receipt must be current"):
            self.verify(capture=capture, staged=staged)

    def test_cli_verifies_file_pins_and_keeps_hold_gates_false(self):
        with TemporaryDirectory() as directory:
            arguments = ["check_offplan_ad_destinations.py"]
            for name in ("capture", "review", "scope", "staged"):
                path = Path(directory) / f"{name}.json"
                document = getattr(self, name)
                path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
                pin = staged_fixture.pin(document)
                if name == "capture":
                    arguments.extend([str(path), pin])
                else:
                    arguments.extend([f"--{name}", str(path), f"--{name}-sha256", pin])
            arguments.extend(["--not-before", self.start])
            output = StringIO()
            with patch("sys.argv", arguments), patch.object(check, "datetime") as clock, redirect_stdout(output):
                clock.now.return_value = self.now
                self.assertEqual(check.main(), 0)
            self.assertIs(json.loads(output.getvalue())["configured_ad_destinations_verified"], True)
            arguments[2] = "0" * 64
            output = StringIO()
            with patch("sys.argv", arguments), redirect_stdout(output):
                self.assertEqual(check.main(), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "HOLD")
            self.assertIs(result["configured_ad_destinations_verified"], False)
            for field in check.HELD_GATES:
                self.assertIs(result[field], False)

    def test_serving_and_rollback_match_exact_ad_roster_and_keep_authority_open(self):
        for stage, enabled in (("serving", 3), ("rollback", 0)):
            with self.subTest(stage=stage):
                transition = self.transition(stage)
                transition["capture"]["views"][0]["ads"].reverse()
                transition["capture"]["views"].reverse()
                result = self.verify(**transition)
                self.assertEqual(result["status"], "MATCHED_OFFPLAN_AD_STAGE_TRANSITION")
                self.assertEqual(result["stage"], stage)
                self.assertIs(result["ad_stage_transition_verified"], True)
                self.assertIs(result["configured_ad_destinations_verified"], True)
                self.assertIs(result["actual_serving_verified"], False)
                self.assertEqual((result["ad_rows_compared"], result["reviewed_ads_enabled"]), (5, enabled))
                self.assertEqual(result["latest_ad_readback_utc"], staged_fixture.utc(staged_fixture.WINDOWS[stage][2]))
                self.assertEqual(result["reference_sha256"], self.staged["reference_sha256"])
                self.assertEqual(result["staged_sha256"], staged_fixture.pin(self.staged))
                for field in ("activation_sha256", "staged_ad_capture_sha256", "staged_ad_receipt_sha256"):
                    self.assertEqual(result[field], transition[field])
                for field in check.HELD_GATES:
                    self.assertIs(result[field], False)

    def test_transition_accepts_exact_legacy_staged_receipt(self):
        transition = self.transition("serving")
        for field in ("account_id", "not_before_utc", "latest_ad_readback_utc"):
            del transition["staged_ad_receipt"][field]
        pin = staged_fixture.pin(transition["staged_ad_receipt"])
        transition["staged_ad_receipt_sha256"] = transition["capture"]["staged_ad_receipt_sha256"] = pin
        self.assertIs(self.verify(**transition)["ad_stage_transition_verified"], True)

    def test_serving_enables_only_reviewed_ads_and_rollback_restores_staged_statuses(self):
        for stage, index, status, reason in (
            ("serving", 0, "Paused", "Reviewed ad must be enabled"),
            ("serving", 1, "Enabled", "Unexpected enabled ad"),
            ("serving", 2, "Paused", "staged ad status was not preserved"),
            ("rollback", 0, "Enabled", "Unexpected enabled ad"),
            ("rollback", 1, "Removed", "staged ad status was not preserved"),
            ("rollback", 2, "Paused", "staged ad status was not preserved"),
        ):
            with self.subTest(stage=stage, index=index, status=status):
                transition = self.transition(stage)
                transition["capture"]["views"][0]["ads"][index]["explicit_status"] = status
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(**transition)

    def test_transitions_hold_added_omitted_and_moved_ids_with_consistent_totals(self):
        for change in ("added", "omitted", "moved"):
            with self.subTest(change=change):
                transition = self.transition("serving")
                first, second, _ = transition["capture"]["views"]
                row = first["ads"][1]
                if change == "added":
                    first["ads"].append(dict(row, ad_id="990000000082"))
                else:
                    first["ads"].pop(1)
                    if change == "moved":
                        second["ads"].append(dict(row, campaign_id=second["campaign_id"],
                                                  ad_group_id=second["ad_group_id"]))
                for view in (first, second):
                    view["view_total"] = len(view["ads"])
                reason = "changed its parent campaign or group" if change == "moved" else "new or missing staged ad IDs"
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(**transition)

    def test_transitions_hold_changed_url_evidence_for_reviewed_and_other_ads(self):
        url = self.review["ads"][0]["final_url"]
        for stage, index, field, value, reason in (
            ("serving", 0, "final_mobile_urls", [url], "final URL evidence changed"),
            ("serving", 0, "final_urls", [url + "?changed=1"], "final URL differs"),
            ("rollback", 0, "final_mobile_urls", [url], "final URL evidence changed"),
            ("rollback", 2, "final_urls", [], "final URL evidence changed"),
        ):
            with self.subTest(stage=stage, index=index, field=field):
                transition = self.transition(stage)
                transition["capture"]["views"][0]["ads"][index][field] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify(**transition)

    def test_transitions_hold_a_different_current_activation_scope_receipt(self):
        for key, replacement in (
            ("stage", "rollback"), ("account_id", "000-000-0000"), ("scope_sha256", "0" * 64),
            ("reference_sha256", "0" * 64), ("child_readback_markets", ["AE"]), ("scope_match", False),
            ("settings_capture_sha256", self.staged["settings_capture_sha256"]), ("enabled_daily_budget_aed", 0),
        ):
            with self.subTest(key=key):
                transition = self.transition("serving")
                transition["activation"][key] = replacement
                pin = staged_fixture.pin(transition["activation"])
                transition["activation_sha256"] = transition["capture"]["activation_sha256"] = pin
                with self.assertRaisesRegex(ValueError, "matched current activation receipt"):
                    self.verify(**transition)

    def test_transitions_hold_unbound_or_changed_staged_ad_evidence(self):
        transition = self.transition("serving")
        transition["staged_ad_capture"]["views"][0]["ads"][2]["final_urls"] = []
        transition["staged_ad_capture_sha256"] = staged_fixture.pin(transition["staged_ad_capture"])
        with self.assertRaisesRegex(ValueError, "staged ad receipt differs"):
            self.verify(**transition)
        transition = self.transition("rollback")
        transition["staged_ad_receipt"]["launch_authorized"] = 0
        pin = staged_fixture.pin(transition["staged_ad_receipt"])
        transition["staged_ad_receipt_sha256"] = transition["capture"]["staged_ad_receipt_sha256"] = pin
        with self.assertRaisesRegex(ValueError, "staged ad receipt differs"):
            self.verify(**transition)
        for key in ("staged_sha256", "activation_sha256", "staged_ad_receipt_sha256", "stage"):
            with self.subTest(key=key):
                transition = self.transition("serving")
                transition["capture"][key] = "0" * 64
                with self.assertRaisesRegex(ValueError, "readback account, staged binding"):
                    self.verify(**transition)

    def test_transitions_require_complete_ads_views_in_current_action_time_window(self):
        transition = self.transition("serving")
        transition["start"] = staged_fixture.utc("19:02:00")
        with self.assertRaisesRegex(ValueError, "must precede the action-time window"):
            self.verify(**transition)
        transition = self.transition("serving")
        transition["start"] = staged_fixture.utc("19:04:01")
        with self.assertRaisesRegex(ValueError, "activation receipt is outside the action-time window"):
            self.verify(**transition)
        for stage, oldest_child in (("serving", "19:02:59"), ("rollback", "19:05:59")):
            with self.subTest(stage=stage):
                transition = self.transition(stage, oldest_child_at=staged_fixture.utc(oldest_child))
                with self.assertRaisesRegex(ValueError, "activation receipt is outside the action-time window"):
                    self.verify(**transition)
        for stage in ("serving", "rollback"):
            for captured_at in ("19:00:00", staged_fixture.WINDOWS[stage][1], "19:09:00"):
                with self.subTest(stage=stage, captured_at=captured_at):
                    transition = self.transition(stage)
                    transition["capture"]["views"][0]["captured_at_utc"] = staged_fixture.utc(captured_at)
                    with self.assertRaisesRegex(ValueError, "Ad readback must follow the " + stage):
                        self.verify(**transition)
        transition = self.transition("rollback")
        transition["capture"]["views"].pop()
        with self.assertRaisesRegex(ValueError, "Missing complete Ads readback"):
            self.verify(**transition)

    def test_transition_cli_requires_all_pinned_artifacts(self):
        transition = self.transition("serving")
        with TemporaryDirectory() as directory:
            arguments = ["check_offplan_ad_destinations.py"]
            for name in ("capture", "review", "scope", "staged", "activation", "staged_ad_capture", "staged_ad_receipt"):
                path = Path(directory) / f"{name}.json"
                document = transition[name] if name in transition else getattr(self, name)
                path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
                pin = staged_fixture.pin(document)
                if name == "capture":
                    arguments.extend([str(path), pin, "--stage", "serving", "--not-before", transition["start"]])
                else:
                    flag = f"--{name.replace('_', '-')}"
                    arguments.extend([flag, str(path), f"{flag}-sha256", pin])
            for supplied, status in ((arguments, 0), (arguments[:-4], 1), (arguments[:-2], 1),
                                     ([*arguments[:-1], "0" * 64], 1)):
                with self.subTest(supplied=len(supplied), last=supplied[-1]):
                    output = StringIO()
                    with patch("sys.argv", supplied), patch.object(check, "datetime") as clock, redirect_stdout(output):
                        clock.now.return_value = transition["now"]
                        self.assertEqual(check.main(), status)
                    receipt = json.loads(output.getvalue())
                    self.assertIs(receipt["ad_stage_transition_verified"], status == 0)
                    self.assertIs(receipt["actual_serving_verified"], False)
                    self.assertIs(receipt["launch_authorized"], False)
