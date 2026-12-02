"""Exercise saved group reconciliation with synthetic child rows and IDs only."""

from contextlib import redirect_stdout
from copy import deepcopy
import csv
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_native_paused_child_apply as reconcile
import check_native_paused_children as preflight
from check_offplan_activation_scope import CHILD_SCHEMA
from check_uae_activation_scope import AD_GROUP_STATUSES


START = "2026-11-30 07:00:00 UTC"
BEFORE = "2026-11-30 07:01:00 UTC"
AFTER_START = "2026-11-30 07:03:00 UTC"
AFTER = "2026-11-30 07:04:00 UTC"
NOW = "2026-11-30 07:05:00 UTC"
LOCALES = {"DE": ("en-DE", "de-DE"), "FR": ("en-FR", "fr-FR"), "IN": ("en-IN",),
           "TW": ("en-TW", "zh-Hant-TW")}


def encode_csv(kind, rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, preflight.HEADERS[kind])
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def group_row(parent, identity, name, status="Paused"):
    return {"campaign_id": parent, "ad_group_id": identity, "ad_group_name": name, "explicit_status": status}


class PausedGroupCreationDeltaTest(TestCase):
    def setUp(self):
        plan, applied = reconcile.read_plan()
        self.account = plan["account_id"]
        self.parents = {row["country"]: row["id"] for row in applied["campaigns"]}
        self.protected_id = plan["resale_ad_group_keep_paused"]
        self.before, self.after = {}, {}
        self.scope = {"schema": preflight.SCHEMA, "account_id": self.account, "groups": []}
        self.saved = []
        for number, (market, locales) in enumerate(LOCALES.items(), 1):
            parent = self.parents[market]
            prior = [group_row(parent, str(990000010000 + number), f"Synthetic prior {market}", "Removed")]
            self.before[market] = self.capture(parent, prior, BEFORE)
            after_rows = deepcopy(prior)
            for index, locale in enumerate(locales, 1):
                name = f"Synthetic off-plan {locale}"
                identity = str(990000010100 + number * 10 + index)
                row = {"country": market, "locale": locale, "campaign_id": parent,
                       "ad_group_name": name, "ad_group_id": None}
                self.scope["groups"].append(row)
                self.saved.append(dict(row, ad_group_id=identity))
                after_rows.insert(0, group_row(parent, identity, name))
            self.after[market] = self.capture(parent, after_rows, AFTER)
        self.before_pins = {market: sha256(json.dumps(capture).encode()).hexdigest()
                            for market, capture in self.before.items()}
        self.after_pins = {market: sha256(json.dumps(capture).encode()).hexdigest()
                           for market, capture in self.after.items()}
        self.scope_pin = sha256(json.dumps(self.scope).encode()).hexdigest()

    def capture(self, parent, rows, captured_at):
        return {"schema": CHILD_SCHEMA, "account_id": self.account, "campaign_or_ad_group_changes": False,
                "campaign_state": "Paused", "captured_at_utc": captured_at, "view_total": len(rows),
                "view": {"campaign_id": parent, "ad_group_statuses": list(AD_GROUP_STATUSES), "other_filters": []},
                "ad_groups": rows}

    def group_csv(self, scope):
        return encode_csv("groups", [{"Action": "Add", "Customer ID": self.account, "Campaign ID": row["campaign_id"],
                                      "Ad group": row["ad_group_name"], "Status": "Paused"}
                                     for row in scope["groups"]])

    def verify(self, *, scope=None, **overrides):
        scope = self.scope if scope is None else scope
        options = {"scope_sha256": self.scope_pin, "before": self.before, "before_sha256": self.before_pins,
                   "after": self.after, "after_sha256": self.after_pins, "not_before": START,
                   "after_not_before": AFTER_START, "now": reconcile.capture_time(NOW)}
        return reconcile.verify(self.group_csv(scope), scope, **(options | overrides))

    def test_matches_seven_exact_changes_and_passes_saved_scope_to_keyword_preflight(self):
        receipt, scope = self.verify()
        self.assertEqual(scope, dict(self.scope, groups=self.saved))
        self.assertTrue(all(row["ad_group_id"] is None for row in self.scope["groups"]))
        self.assertEqual(receipt["status"], reconcile.MATCHED)
        self.assertEqual(receipt["groups_added"], 7)
        self.assertEqual(receipt["before_sha256"], self.before_pins)
        self.assertEqual(receipt["after_sha256"], self.after_pins)
        self.assertEqual((receipt["latest_before_utc"], receipt["earliest_after_utc"]), (BEFORE, AFTER))
        self.assertEqual(receipt["import_readiness"], "HOLD")
        self.assertFalse(receipt["provider_preview_verified"])
        self.assertFalse(receipt["apply_authorized"])
        keywords = encode_csv("keywords", [{"Action": "Add", "Keyword status": "Paused", "Customer ID": self.account,
                                           "Ad group ID": row["ad_group_id"], "Keyword": "synthetic keyword",
                                           "Match Type": "Exact match"} for row in scope["groups"]])
        result = preflight.verify(keywords, scope, "keywords", scope_sha256=sha256(json.dumps(scope).encode()).hexdigest(),
                                  children=self.after, children_sha256=self.after_pins,
                                  not_before=AFTER_START, now=reconcile.capture_time(NOW))
        self.assertEqual(result["status"], preflight.NATIVE_MATCHED)
        self.assertFalse(result["apply_authorized"])

    def test_only_the_reviewed_markets_and_english_group_are_required(self):
        scope = dict(self.scope, groups=[row for row in self.scope["groups"] if row["country"] == "IN"])
        options = {key: {"IN": values["IN"]} for key, values in (("before", self.before), ("after", self.after),
                   ("before_sha256", self.before_pins), ("after_sha256", self.after_pins))}
        receipt, saved_scope = self.verify(scope=scope, **options)
        self.assertEqual(receipt["groups_added"], 1)
        self.assertEqual(saved_scope["groups"], [row for row in self.saved if row["country"] == "IN"])

    def test_holds_unreviewed_missing_renamed_or_unpaused_additions(self):
        market = "DE"
        rows = self.after[market]["ad_groups"]
        for replacement in (rows[1:], [dict(rows[0], ad_group_name=rows[0]["ad_group_name"].lower()), *rows[1:]],
                            [dict(rows[0], explicit_status="Removed"), *rows[1:]],
                            [dict(rows[0], ad_group_name=rows[1]["ad_group_name"]), *rows[1:]],
                            [*rows, group_row(self.parents[market], "990000010501", "Synthetic extra", "Removed")]):
            with self.subTest(replacement=replacement):
                after = self.after | {market: self.capture(self.parents[market], replacement, AFTER)}
                with self.assertRaisesRegex(ValueError, "exact reviewed paused additions"):
                    self.verify(after=after)
        enabled = [dict(rows[0], explicit_status="Enabled"), *rows[1:]]
        after = self.after | {market: self.capture(self.parents[market], enabled, AFTER)}
        with self.assertRaisesRegex(ValueError, "Unexpected enabled group"):
            self.verify(after=after)

    def test_holds_if_a_prior_row_is_missing_or_changed(self):
        market = "TW"
        added, prior = self.after[market]["ad_groups"][:-1], self.after[market]["ad_groups"][-1]
        for replacement in (added, [*added, dict(prior, explicit_status="Paused")],
                            [*added, dict(prior, ad_group_name="Synthetic renamed prior")]):
            with self.subTest(replacement=replacement):
                after = self.after | {market: self.capture(self.parents[market], replacement, AFTER)}
                with self.assertRaisesRegex(ValueError, "prior native ad-group row is missing or changed"):
                    self.verify(after=after)

    def test_holds_incomplete_wrong_parent_or_wrong_account_readbacks(self):
        market = "IN"
        capture = self.after[market]
        for changes, error in (({"view_total": capture["view_total"] + 1}, "Incomplete or duplicate"),
                               ({"view": dict(capture["view"], campaign_id=self.parents["DE"])}, "exact market parent"),
                               ({"view": dict(capture["view"], other_filters=["Paused"])}, "all-status ad-group view"),
                               ({"account_id": "wrong-account"}, "Wrong child readback account"),
                               ({"campaign_or_ad_group_changes": True}, "write recorded"),
                               ({"campaign_state": "Enabled"}, "parent must remain explicitly Paused")):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, error):
                    self.verify(after=self.after | {market: capture | changes})
        with self.assertRaisesRegex(ValueError, "one pinned after"):
            self.verify(after={country: row for country, row in self.after.items() if country != market})

    def test_holds_group_ids_that_are_duplicate_moved_or_protected(self):
        market = "FR"
        rows = self.after[market]["ad_groups"]
        for identity, error in ((rows[1]["ad_group_id"], "Incomplete or duplicate"),
                                (self.after["DE"]["ad_groups"][0]["ad_group_id"], "multiple or protected"),
                                (self.protected_id, "multiple or protected"),
                                (self.before["DE"]["ad_groups"][0]["ad_group_id"], "multiple or protected")):
            with self.subTest(error=error, identity=identity):
                replacement = [dict(rows[0], ad_group_id=identity), *rows[1:]]
                after = self.after | {market: self.capture(self.parents[market], replacement, AFTER)}
                with self.assertRaisesRegex(ValueError, error):
                    self.verify(after=after)

    def test_keeps_before_and_after_windows_distinct_across_markets(self):
        with self.assertRaisesRegex(ValueError, "after all before readbacks"):
            self.verify(before=self.before | {"TW": dict(self.before["TW"], captured_at_utc=AFTER_START)})
        for captured_at in (BEFORE, "2026-11-30 07:06:00 UTC"):
            with self.subTest(captured_at=captured_at):
                with self.assertRaisesRegex(ValueError, "after readback is outside"):
                    self.verify(after=self.after | {"DE": dict(self.after["DE"], captured_at_utc=captured_at)})

    def test_cli_pins_original_bytes_and_only_writes_private_scope_after_a_match(self):
        with TemporaryDirectory() as folder, patch.object(reconcile, "datetime", wraps=datetime) as clock:
            clock.now.return_value = reconcile.capture_time(NOW)
            root = Path(folder)
            batch, scope, output = (root / name for name in ("groups.csv", "scope.json", "saved.private.json"))
            batch.write_bytes(self.group_csv(self.scope))
            scope.write_bytes(json.dumps(self.scope).encode())
            arguments = ["check", str(batch), sha256(batch.read_bytes()).hexdigest(), str(scope), self.scope_pin,
                         "--not-before", START, "--after-not-before", AFTER_START, "--saved-scope-output", str(output)]
            inputs = [batch, scope]
            for stage, captures, pins in (("before", self.before, self.before_pins), ("after", self.after, self.after_pins)):
                for market, capture in captures.items():
                    path = root / f"{stage}-{market}.json"
                    path.write_bytes(json.dumps(capture).encode())
                    inputs.append(path)
                    arguments.extend([f"--{stage}", market, str(path), pins[market]])
            for index in (0, 1, 2, -1):
                path = inputs[index]
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with patch("sys.argv", arguments), redirect_stdout(StringIO()) as stdout:
                    self.assertEqual(reconcile.main(), 1)
                self.assertIn("SHA-256 mismatch", json.loads(stdout.getvalue())["reason"])
                self.assertFalse(output.exists())
                path.write_bytes(original)
            with patch("sys.argv", arguments), redirect_stdout(StringIO()) as stdout:
                self.assertEqual(reconcile.main(), 0)
            receipt = json.loads(stdout.getvalue())
            saved_bytes = output.read_bytes()
            self.assertEqual(receipt["saved_scope_sha256"], sha256(saved_bytes).hexdigest())
            self.assertEqual(json.loads(saved_bytes)["groups"], self.saved)
            self.assertNotIn(self.saved[0]["ad_group_id"], stdout.getvalue())
            with patch("sys.argv", arguments), redirect_stdout(StringIO()):
                self.assertEqual(reconcile.main(), 1)
            self.assertEqual(output.read_bytes(), saved_bytes)
