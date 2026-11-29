"""Run provider-shaped paused-child checks on synthetic CSV rows only."""

from contextlib import redirect_stdout
from copy import deepcopy
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_native_paused_children as check


class PausedChildPreflightTest(TestCase):
    def setUp(self):
        plan, applied = check.read_plan()
        self.account = plan["account_id"]
        self.parent = next(row["id"] for row in applied["campaigns"] if row["country"] == "DE")

    def fixture(self, kind):
        scope = {"schema": check.SCHEMA, "account_id": self.account, "groups": []}
        rows = []
        for n, locale in enumerate(("en-DE", "de-DE"), 1):
            name, identity = f"TEST off-plan {locale}", str(990000003400 + n)
            scope["groups"].append({"country": "DE", "locale": locale, "campaign_id": self.parent,
                                    "ad_group_name": name, "ad_group_id": None if kind == "groups" else identity})
            row = {**dict.fromkeys(check.HEADERS[kind], ""), "Action": "Add",
                   check.STATUS_FIELDS[kind]: "Paused", "Customer ID": self.account}
            if kind == "groups":
                row.update({"Campaign ID": self.parent, "Ad group": name})
            elif kind == "ads":
                row.update({"Ad group ID": identity, "Ad type": "Responsive search ad",
                            "Headline 1": "Synthetic headline one", "Headline 2": "Synthetic headline two",
                            "Headline 3": "Synthetic headline three", "Description": "Synthetic first description",
                            "Description 2": "Synthetic second description",
                            "Final URL": f"{check.SITE}/off-plan-dubai-{locale.lower()}/"})
            else:
                row.update({"Ad group ID": identity, "Keyword": "synthetic property term",
                            "Match Type": "Exact match"})
            rows.append(row)
        return scope, rows

    def encode(self, kind, rows):
        output = StringIO(newline="")
        writer = csv.DictWriter(output, check.HEADERS[kind])
        writer.writeheader()
        writer.writerows(rows)
        return output.getvalue().encode()

    def verify(self, kind, scope, rows):
        return check.verify(self.encode(kind, rows), scope, kind, scope_sha256="a" * 64)

    def test_each_supported_entity_checks_every_explicit_pause(self):
        for kind in check.HEADERS:
            with self.subTest(kind=kind):
                scope, rows = self.fixture(kind)
                result = self.verify(kind, scope, rows)
                self.assertEqual((result["kind"], result["rows"], result["groups"]), (kind, 2, 2))
                self.assertFalse(result["provider_preview_verified"])
                self.assertFalse(result["apply_authorized"])
                for status in ("", "Enabled", "Removed"):
                    rows[0][check.STATUS_FIELDS[kind]] = status
                    with self.assertRaisesRegex(ValueError, "must explicitly add"):
                        self.verify(kind, scope, rows)
                rows[0][check.STATUS_FIELDS[kind]] = "Paused"
                rows[0]["Action"] = "Edit"
                with self.assertRaisesRegex(ValueError, "must explicitly add"):
                    self.verify(kind, scope, rows)

    def test_prior_campaign_batch_is_not_a_child_upload(self):
        scope, _ = self.fixture("groups")
        original = Path(check.__file__).parent / "native-paused" / "five-market-campaigns-paused.csv"
        with self.assertRaisesRegex(ValueError, "campaign-only import"):
            check.verify(original.read_bytes(), scope, "groups", scope_sha256="a" * 64)

    def test_requires_exact_international_parent_or_saved_group_scope(self):
        for kind, field in (("groups", "Campaign ID"), ("ads", "Ad group ID"), ("keywords", "Ad group ID")):
            scope, rows = self.fixture(kind)
            rows[0][field] = "1"
            with self.assertRaisesRegex(ValueError, "outside the reviewed existing parent or saved group"):
                self.verify(kind, scope, rows)
            scope, rows = self.fixture(kind)
            changed = deepcopy(scope)
            changed["groups"][0]["campaign_id"] = "1"
            with self.assertRaisesRegex(ValueError, "international off-plan locale"):
                self.verify(kind, changed, rows)
            with self.assertRaisesRegex(ValueError, "complete reviewed group scope"):
                self.verify(kind, scope, rows[:1])

    def test_requires_english_and_disallows_held_locale(self):
        scope, rows = self.fixture("groups")
        with self.assertRaisesRegex(ValueError, "English"):
            self.verify("groups", {**scope, "groups": scope["groups"][1:]}, rows[1:])
        india = next(row["id"] for row in check.read_plan()[1]["campaigns"] if row["country"] == "IN")
        scope["groups"][1].update(country="IN", locale="hi-IN", campaign_id=india)
        with self.assertRaisesRegex(ValueError, "international off-plan locale"):
            self.verify("groups", scope, rows)

    def test_protected_resale_and_offplan_group_ids_are_rejected_in_foreign_batches(self):
        scope, rows = self.fixture("ads")
        plan, _ = check.read_plan()
        uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
        for protected in (plan["resale_ad_group_keep_paused"], uae["offplan_ad_group_id"]):
            scope["groups"][0]["ad_group_id"] = protected
            rows[0]["Ad group ID"] = protected
            with self.assertRaisesRegex(ValueError, "protected UAE groups"):
                self.verify("ads", scope, rows)

    def test_rsa_blocks_wrong_url_query_and_unsupported_copy(self):
        scope, rows = self.fixture("ads")
        for changes, error in (
            ({"Final URL": rows[0]["Final URL"] + "?to=other"}, "exact planned off-plan locale"),
            ({"Final URL": check.SITE + "/enquire/resale/"}, "exact planned off-plan locale"),
            ({"Ad type": "Expanded text ad"}, "responsive search ad"),
            ({"Headline 2": ""}, "non-contiguous RSA"),
            ({"Headline 1": "字" * 16}, "field limit"),
        ):
            with self.subTest(changes=changes):
                changed = [dict(rows[0], **changes), rows[1]]
                with self.assertRaisesRegex(ValueError, error):
                    self.verify("ads", scope, changed)

    def test_keywords_block_unknown_match_and_duplicate_rows(self):
        scope, rows = self.fixture("keywords")
        rows[0]["Match Type"] = "Exact Match"
        self.assertEqual(self.verify("keywords", scope, rows)["rows"], 2)
        for keyword, match in (("synthetic keyword text", "Broad match"),
                               ('"synthetic keyword text"', "Phrase match")):
            with self.assertRaisesRegex(ValueError, "plain keyword text"):
                self.verify("keywords", scope, [dict(rows[0], **{"Keyword": keyword, "Match Type": match}), rows[1]])
        duplicate = dict(rows[0], Keyword=rows[0]["Keyword"].upper().replace(" ", "  "))
        duplicate["Match Type"] = "Exact match"
        with self.assertRaisesRegex(ValueError, "Duplicate keyword placement"):
            self.verify("keywords", scope, [*rows, duplicate])

    def test_cli_checks_csv_and_scope_exact_bytes(self):
        kind = "groups"
        scope, rows = self.fixture(kind)
        raw = self.encode(kind, rows)
        with TemporaryDirectory() as root:
            batch, manifest = Path(root) / "batch.csv", Path(root) / "scope.json"
            batch.write_bytes(raw)
            saved = json.dumps(scope).encode()
            manifest.write_bytes(saved)
            args = ["check", kind, str(batch), sha256(raw).hexdigest(), str(manifest), sha256(saved).hexdigest()]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["rows"], 2)
            for path, original in ((batch, raw), (manifest, saved)):
                path.write_bytes(original + b" ")
                with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                    self.assertEqual(check.main(), 1)
                self.assertEqual(json.loads(output.getvalue())["status"], "HOLD")
                path.write_bytes(original)
