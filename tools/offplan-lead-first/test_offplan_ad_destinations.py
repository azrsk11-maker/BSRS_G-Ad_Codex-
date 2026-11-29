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

    def verify(self, *, capture=None, review=None, scope=None, staged=None, start=None):
        capture = self.capture if capture is None else capture
        review = self.review if review is None else review
        scope = self.scope if scope is None else scope
        staged = self.staged if staged is None else staged
        pin = staged_fixture.pin
        return check.verify(capture, review, scope, staged, self.start if start is None else start,
                            capture_sha256=pin(capture), review_sha256=pin(review), scope_sha256=pin(scope),
                            staged_sha256=pin(staged), now=self.now)

    def test_matches_only_reviewed_configured_destinations(self):
        view = self.capture["views"][0]
        for status, ad_id in (("Removed", "990000000080"), ("Paused", "990000000081")):
            view["ads"].append(dict(view["ads"][0], ad_id=ad_id, explicit_status=status,
                                    final_urls=None, final_mobile_urls=None))
            view["view_total"] += 1
        result = self.verify()
        self.assertIs(result["configured_ad_destinations_verified"], True)
        self.assertEqual(result["status"], "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS")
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
