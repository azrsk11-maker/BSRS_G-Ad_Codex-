"""Run provider-shaped paused-child checks on synthetic CSV rows only."""

from contextlib import redirect_stdout
from copy import deepcopy
import csv
from datetime import timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_native_paused_children as check
from check_offplan_activation_scope import CHILD_SCHEMA
from check_uae_activation_scope import AD_GROUP_STATUSES


WINDOW_START = "2026-11-30 07:00:00 UTC"
OBSERVED_AT = "2026-11-30 07:03:00 UTC"
NOW = check.capture_time("2026-11-30 07:05:00 UTC")


class PausedChildPreflightTest(TestCase):
    def setUp(self):
        plan, applied = check.read_plan()
        self.account = plan["account_id"]
        self.parents = {row["country"]: row["id"] for row in applied["campaigns"]}
        self.parent = self.parents["DE"]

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

    def verify(self, kind, scope, rows, **evidence):
        return check.verify(self.encode(kind, rows), scope, kind, scope_sha256="a" * 64, **evidence)

    def capture(self, kind, scope, market="DE"):
        parent = self.parents[market]
        ad_groups = [
            {field: row[field] for field in ("campaign_id", "ad_group_id", "ad_group_name")}
            | {"explicit_status": "Paused"}
            for row in scope["groups"] if kind != "groups" and row["country"] == market
        ]
        return {"schema": CHILD_SCHEMA, "account_id": self.account, "campaign_or_ad_group_changes": False,
                "campaign_state": "Paused", "captured_at_utc": OBSERVED_AT,
                "view": {"campaign_id": parent, "ad_group_statuses": list(AD_GROUP_STATUSES), "other_filters": []},
                "view_total": len(ad_groups), "ad_groups": ad_groups}

    def verify_current(self, kind, scope, rows, captures, *, not_before=WINDOW_START, now=NOW, **evidence):
        return self.verify(kind, scope, rows, children=captures, children_sha256=dict.fromkeys(captures, "b" * 64),
                           not_before=not_before, now=now, **evidence)

    def rsa_review(self, scope, rows):
        review = {"schema": check.RSA_REVIEW_SCHEMA, "account_id": self.account,
                  "status": "HOLD", "apply_authorized": False, "ads": []}
        for group, row in zip(scope["groups"], rows):
            ad = {key: group[key] for key in ("country", "locale", "campaign_id", "ad_group_name")}
            ad.update(final_url=row["Final URL"], source_sha256="c" * 64)
            for key, fields in (("headlines", check.HEADLINES), ("descriptions", check.DESCRIPTIONS)):
                ad[key] = [{"text": row[field], "pinned_field": None} for field in fields if row[field]]
            review["ads"].append(ad)
        return review

    def test_exact_rsa_copy_match_preserves_unapproved_status(self):
        scope, rows = self.fixture("ads")
        result = self.verify_current(
            "ads", scope, rows, {"DE": self.capture("ads", scope)}, rsa_review=self.rsa_review(scope, rows),
            rsa_review_sha256="d" * 64,
        )
        self.assertEqual(result["reviewed_rsa_count"], 2)
        self.assertTrue(result["rsa_copy_matches_review"])
        self.assertEqual(result["rsa_review_sha256"], "d" * 64)
        self.assertTrue(result["native_scope_verified"])
        self.assertEqual(result["import_readiness"], "HOLD")
        for flag in ("keyword_and_creative_approval_verified", "apply_authorized",
                     "hosted_destinations_verified", "provider_preview_verified"):
            self.assertFalse(result[flag])

    def test_exact_rsa_copy_rejects_shape_valid_substitution_reordering_and_crossed_copy(self):
        scope, rows = self.fixture("ads")
        rows[1]["Headline 1"] = "Synthetic headline two DE"
        review = self.rsa_review(scope, rows)
        captures = {"DE": self.capture("ads", scope)}
        self.assertEqual(len(rows[0]["Headline 1"]), len("Synthetic headline zzz"))
        for example in ("same-length headline", "reordered descriptions", "copy from other locale", "extra asset"):
            with self.subTest(example=example):
                changed = deepcopy(rows)
                if example == "same-length headline":
                    changed[0]["Headline 1"] = "Synthetic headline zzz"
                elif example == "reordered descriptions":
                    changed[0]["Description"], changed[0]["Description 2"] = (
                        changed[0]["Description 2"], changed[0]["Description"])
                elif example == "copy from other locale":
                    changed[0]["Headline 1"], changed[1]["Headline 1"] = (
                        changed[1]["Headline 1"], changed[0]["Headline 1"])
                else:
                    changed[0]["Headline 4"] = "Unreviewed fourth headline"
                historical = self.verify_current("ads", scope, changed, captures)
                self.assertEqual(historical["status"], check.NATIVE_MATCHED)
                self.assertNotIn("rsa_copy_matches_review", historical)
                with self.assertRaisesRegex(ValueError, "asset text or order"):
                    self.verify_current("ads", scope, changed, captures, rsa_review=review,
                                        rsa_review_sha256="d" * 64)

    def test_exact_rsa_copy_holds_pin_loss_and_invalid_positions(self):
        scope, rows = self.fixture("ads")
        captures = {"DE": self.capture("ads", scope)}
        for asset_type, pin, reason in (
            ("headlines", "HEADLINE_1", "cannot preserve"),
            ("descriptions", "DESCRIPTION_1", "cannot preserve"),
            ("descriptions", "HEADLINE_1", "Invalid reviewed RSA asset position"),
            ("headlines", "", "Invalid reviewed RSA asset position"),
        ):
            with self.subTest(asset_type=asset_type, pin=pin):
                review = self.rsa_review(scope, rows)
                review["ads"][0][asset_type][0]["pinned_field"] = pin
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify_current("ads", scope, rows, captures, rsa_review=review,
                                        rsa_review_sha256="d" * 64)

    def test_exact_rsa_copy_requires_complete_review_and_observed_native_ids(self):
        scope, rows = self.fixture("ads")
        review = self.rsa_review(scope, rows)
        evidence = {"rsa_review": review, "rsa_review_sha256": "d" * 64}
        with self.assertRaisesRegex(ValueError, "requires current native paused group readbacks"):
            self.verify("ads", scope, rows, **evidence)
        empty = dict(self.capture("ads", scope), ad_groups=[], view_total=0)
        with self.assertRaisesRegex(ValueError, "approved off-plan group is missing"):
            self.verify_current("ads", scope, rows, {"DE": empty}, **evidence)
        missing_id = deepcopy(scope)
        missing_id["groups"][0]["ad_group_id"] = None
        with self.assertRaisesRegex(ValueError, "saved numeric group ID"):
            self.verify("ads", missing_id, rows, **evidence)
        captures = {"DE": self.capture("ads", scope)}
        for changes, reason in (
            ({"ads": review["ads"][:1]}, "complete staged RSA group scope"),
            ({"ads": review["ads"][:1] * 2}, "Duplicate or unexpected reviewed RSA locale"),
            ({"account_id": "111-111-1111"}, "Real Estate account"),
            ({"apply_authorized": True}, "must be held"),
        ):
            with self.subTest(changes=list(changes)), self.assertRaisesRegex(ValueError, reason):
                self.verify_current("ads", scope, rows, captures, rsa_review=dict(review, **changes),
                                    rsa_review_sha256="d" * 64)
        for changes in ({"ad_group_name": scope["groups"][1]["ad_group_name"]},
                        {"final_url": rows[1]["Final URL"]}, {"source_sha256": "no digest"}):
            with self.subTest(changes=list(changes)), self.assertRaisesRegex(ValueError, "bind the exact group"):
                changed = deepcopy(review)
                changed["ads"][0].update(changes)
                self.verify_current("ads", scope, rows, captures, rsa_review=changed, rsa_review_sha256="d" * 64)

    def test_cli_checks_exact_rsa_review_bytes(self):
        scope, rows = self.fixture("ads")
        documents = {"batch.csv": self.encode("ads", rows), "scope.json": json.dumps(scope).encode(),
                     "children.json": json.dumps(self.capture("ads", scope)).encode(),
                     "rsa-review.json": json.dumps(self.rsa_review(scope, rows)).encode()}
        with TemporaryDirectory() as root, patch.object(check, "datetime") as clock:
            clock.now.return_value = NOW
            for name, data in documents.items():
                (Path(root) / name).write_bytes(data)
            batch, saved_scope, capture, review = ([str(Path(root) / name), sha256(data).hexdigest()]
                                                  for name, data in documents.items())
            args = ["check", "ads", *batch, *saved_scope, "--children", "DE", *capture,
                    "--not-before", WINDOW_START, "--rsa-review", *review]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 0)
            self.assertTrue(json.loads(output.getvalue())["rsa_copy_matches_review"])
            Path(review[0]).write_bytes(documents["rsa-review.json"] + b" ")
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 1)
            result = json.loads(output.getvalue())
            self.assertIn("SHA-256 mismatch", result["reason"])
            self.assertFalse(result["apply_authorized"])

    def test_each_supported_entity_checks_every_explicit_pause(self):
        for kind in check.HEADERS:
            with self.subTest(kind=kind):
                scope, rows = self.fixture(kind)
                result = self.verify(kind, scope, rows)
                self.assertEqual((result["kind"], result["rows"], result["groups"]), (kind, 2, 2))
                self.assertEqual(result["status"], check.SHAPE_MATCHED)
                self.assertEqual(result["import_readiness"], "HOLD")
                self.assertFalse(result["native_scope_verified"])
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

    def test_current_native_scope_matches_each_entity_without_granting_approval(self):
        for kind in check.HEADERS:
            with self.subTest(kind=kind):
                scope, rows = self.fixture(kind)
                result = self.verify_current(kind, scope, rows, {"DE": self.capture(kind, scope)})
                self.assertEqual(result["status"], check.NATIVE_MATCHED)
                self.assertTrue(result["native_scope_verified"])
                self.assertEqual(result["native_readback_sha256"], {"DE": "b" * 64})
                self.assertEqual(result["earliest_native_readback_utc"], OBSERVED_AT)
                self.assertEqual(result["latest_native_readback_utc"], OBSERVED_AT)
                self.assertEqual(result["import_readiness"], "HOLD")
                for flag in ("provider_preview_verified", "hosted_destinations_verified",
                             "keyword_and_creative_approval_verified", "apply_authorized"):
                    self.assertFalse(result[flag])

    def test_account_wide_cli_binds_two_exact_readbacks_without_granting_approval(self):
        scope, rows = self.fixture("groups")
        documents = {"groups": {"inventory": "fixture"}, "roster": {"campaigns": "fixture"}}
        with TemporaryDirectory() as name:
            root = Path(name)
            data = (self.encode("groups", rows), json.dumps(scope).encode(),
                    *(json.dumps(document).encode() for document in documents.values()))
            cli_pairs = []
            for index, value in enumerate(data):
                path = root / str(index)
                path.write_bytes(value)
                cli_pairs.append([str(path), sha256(value).hexdigest()])
            args = ["check_native_paused_children.py", "groups", *cli_pairs[0], *cli_pairs[1],
                    "--account-groups", *cli_pairs[2], "--campaign-roster", *cli_pairs[3],
                    "--not-before", WINDOW_START]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output, patch.object(
                    check, "verify_empty_account_parents", return_value={"account_ad_group_count": 39}) as readback:
                self.assertEqual(check.main(), 0)
            checked = json.loads(output.getvalue())
            self.assertEqual(checked["status"], check.NATIVE_MATCHED)
            self.assertTrue(checked["native_scope_verified"])
            self.assertEqual(checked["native_account_readback_sha256"],
                             {"groups": cli_pairs[2][1], "roster": cli_pairs[3][1]})
            self.assertEqual(checked["import_readiness"], "HOLD")
            self.assertFalse(checked["provider_preview_verified"])
            self.assertFalse(checked["apply_authorized"])
            self.assertEqual(readback.call_args.args, tuple(documents.values()))
            self.assertEqual(readback.call_args.kwargs["parent_ids"], {self.parent})
            self.assertEqual(readback.call_args.kwargs["protected_parent_id"], self.parents["AE"])
            args[args.index("--campaign-roster") + 2] = "f" * 64
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 1)
            self.assertIn("SHA-256 mismatch", json.loads(output.getvalue())["reason"])

    def test_account_wide_scope_is_groups_only_and_cannot_be_mixed(self):
        evidence = {"account_readback": {"groups": {}, "roster": {}},
                    "account_readback_sha256": {"groups": "b" * 64, "roster": "c" * 64},
                    "not_before": WINDOW_START, "now": NOW}
        for kind in ("ads", "keywords"):
            scope, rows = self.fixture(kind)
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "only to group creation"):
                self.verify(kind, scope, rows, **evidence)
        scope, rows = self.fixture("groups")
        with self.assertRaisesRegex(ValueError, "Choose scoped or account-wide"):
            self.verify("groups", scope, rows, **evidence, children={"DE": self.capture("groups", scope)},
                        children_sha256={"DE": "d" * 64})

    def test_group_creation_rejects_existing_name_in_any_known_status(self):
        scope, rows = self.fixture("groups")
        saved_scope, _ = self.fixture("ads")
        capture = self.capture("ads", saved_scope)
        for status in AD_GROUP_STATUSES:
            with self.subTest(status=status):
                group = dict(capture["ad_groups"][0], explicit_status=status,
                             ad_group_name=capture["ad_groups"][0]["ad_group_name"].upper())
                changed = dict(capture, ad_groups=[group], view_total=1)
                with self.assertRaisesRegex(ValueError, "already exists|Unexpected enabled group"):
                    self.verify_current("groups", scope, rows, {"DE": changed})

    def test_followup_blocks_crossed_ids_wrong_names_and_nonpaused_ids(self):
        for kind in ("ads", "keywords"):
            scope, rows = self.fixture(kind)
            capture = self.capture(kind, scope)
            with self.subTest(kind=kind, error="crossed"):
                crossed = deepcopy(scope)
                left, right = crossed["groups"]
                left["ad_group_id"], right["ad_group_id"] = right["ad_group_id"], left["ad_group_id"]
                if kind == "ads":
                    rows[0]["Final URL"], rows[1]["Final URL"] = rows[1]["Final URL"], rows[0]["Final URL"]
                self.assertEqual(self.verify(kind, crossed, rows)["status"], check.SHAPE_MATCHED)
                with self.assertRaisesRegex(ValueError, "locale group name and saved ID"):
                    self.verify_current(kind, crossed, rows, {"DE": capture})
                scope, rows = self.fixture(kind)
            for state in ("Enabled", "Removed", "Unknown"):
                with self.subTest(kind=kind, state=state):
                    changed = deepcopy(capture)
                    changed["ad_groups"][0]["explicit_status"] = state
                    with self.assertRaisesRegex(ValueError, "identity or status|differs from the selected stage"):
                        self.verify_current(kind, scope, rows, {"DE": changed})
            with self.subTest(kind=kind, error="wrong name"):
                changed = deepcopy(capture)
                changed["ad_groups"][0]["ad_group_name"] = changed["ad_groups"][0]["ad_group_name"].lower()
                with self.assertRaisesRegex(ValueError, "locale group name and saved ID"):
                    self.verify_current(kind, scope, rows, {"DE": changed})

    def test_native_capture_rejects_parent_scope_field_completeness_and_time_drift(self):
        kind = "ads"
        scope, rows = self.fixture(kind)
        capture = self.capture(kind, scope)
        cases = (
            ({"account_id": ""}, "Wrong child readback account"),
            ({"campaign_or_ad_group_changes": True}, "write recorded"),
            ({"campaign_state": "Enabled"}, "parent must be explicitly Paused"),
            ({"campaign_state": "Removed"}, "parent must be explicitly Paused"),
            ({"view": dict(capture["view"], campaign_id=self.parents["FR"])}, "exact market parent"),
            ({"view": dict(capture["view"], ad_group_statuses=["Paused"])}, "all-status ad-group view"),
            ({"view": dict(capture["view"], other_filters=["some filter"])}, "all-status ad-group view"),
            ({"view_total": 3}, "Incomplete or duplicate ad-group rows"),
            ({"ad_groups": capture["ad_groups"] * 2, "view_total": 4}, "Incomplete or duplicate ad-group rows"),
            ({"ad_groups": []}, "Incomplete or duplicate ad-group rows"),
            ({"ad_groups": [], "view_total": 0}, "approved off-plan group is missing"),
            ({"captured_at_utc": "2026-11-30 06:59:59 UTC"}, "outside the current verification window"),
            ({"captured_at_utc": "2026-11-30 07:05:01 UTC"}, "outside the current verification window"),
        )
        for changes, reason in cases:
            with self.subTest(changes=tuple(changes), reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify_current(kind, scope, rows, {"DE": dict(capture, **changes)})
        with self.assertRaisesRegex(ValueError, "one pinned child readback per selected market"):
            self.verify_current(kind, scope, rows, {"FR": capture})
        with self.assertRaisesRegex(ValueError, "begin today in Dubai"):
            self.verify_current(kind, scope, rows, {"DE": capture}, now=NOW + timedelta(days=1))

    def test_native_scope_rejects_a_saved_id_observed_in_two_parents(self):
        kind = "keywords"
        scope, rows = self.fixture(kind)
        saved = self.capture(kind, scope)
        french = dict(scope["groups"][0], country="FR", locale="en-FR", campaign_id=self.parents["FR"],
                      ad_group_id=scope["groups"][1]["ad_group_id"])
        scope["groups"] = [scope["groups"][0], french]
        with self.assertRaisesRegex(ValueError, "under multiple or protected parents"):
            self.verify_current(kind, scope, rows, {"DE": saved, "FR": self.capture(kind, scope, market="FR")})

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
            self.assertEqual(json.loads(output.getvalue())["status"], check.SHAPE_MATCHED)
            for path, original in ((batch, raw), (manifest, saved)):
                path.write_bytes(original + b" ")
                with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                    self.assertEqual(check.main(), 1)
                self.assertEqual(json.loads(output.getvalue())["status"], "HOLD")
                path.write_bytes(original)

    def test_cli_checks_native_readback_pin_presence_and_duplicate_market(self):
        kind = "ads"
        scope, rows = self.fixture(kind)
        raw = self.encode(kind, rows)
        saved = json.dumps(scope).encode()
        capture = json.dumps(self.capture(kind, scope)).encode()
        with TemporaryDirectory() as root:
            batch, manifest, children = (Path(root) / name for name in ("batch.csv", "scope.json", "children.json"))
            for path, data in ((batch, raw), (manifest, saved), (children, capture)):
                path.write_bytes(data)
            args = ["check", kind, str(batch), sha256(raw).hexdigest(), str(manifest), sha256(saved).hexdigest()]
            readback_args = ["--children", "DE", str(children), sha256(capture).hexdigest()]
            window_args = ["--not-before", WINDOW_START]
            with patch.object(check, "datetime") as clock:
                clock.now.return_value = NOW
                with patch("sys.argv", [*args, *readback_args, *window_args]), redirect_stdout(StringIO()) as output:
                    self.assertEqual(check.main(), 0)
                self.assertEqual(json.loads(output.getvalue())["status"], check.NATIVE_MATCHED)
                for extra in (readback_args, window_args, [*readback_args, *readback_args, *window_args]):
                    with patch("sys.argv", [*args, *extra]), redirect_stdout(StringIO()) as output:
                        self.assertEqual(check.main(), 1)
                    self.assertFalse(json.loads(output.getvalue())["native_scope_verified"])
                children.write_bytes(capture + b" ")
                with patch("sys.argv", [*args, *readback_args, *window_args]), redirect_stdout(StringIO()) as output:
                    self.assertEqual(check.main(), 1)
                self.assertIn("SHA-256 mismatch", json.loads(output.getvalue())["reason"])
