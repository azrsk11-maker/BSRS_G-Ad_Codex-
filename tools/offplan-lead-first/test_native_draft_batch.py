from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_native_draft_batch as check
import check_native_draft_readback as preflight
from test_native_draft_readback import NOW, page


BEFORE_PIN = "a" * 64
AFTER_PIN = "b" * 64
SCOPE_PIN = "c" * 64
COUNTRY_PATHS = [f"/{slug}/" for slug in preflight.COUNTRY_SLUGS]
COUNTRY_SCOPE = {"schema": check.DRAFT_SCOPE_SCHEMA, "site_origin": preflight.SITE, "draft_routes": COUNTRY_PATHS}


def capture(when, pages):
    return {
        "schema": preflight.SCHEMA, "site_origin": preflight.SITE, "captured_at_utc": when,
        "view": preflight.VIEW | {"row_count": len(pages)},
        "options": {"bsre_parent_draft": 26750, "bsre_draft_pages_offplan_id": 26751,
                    "bsre_offplan_country_page_ids_v1": {}, "bsre_offplan_regional_intake_page_ids_v1": {}},
        "pages": pages,
    }


class NativeDraftBatchTests(TestCase):
    def setUp(self):
        self.existing = [
            page(26750, "enquire", "publish", bsre_parent_meta=["1"]),
            page(26751, "off-plan", "publish", post_parent=26750, page_uri="enquire/off-plan",
                 public_permalink=preflight.SITE + "/enquire/off-plan/", bsre_service_meta=["off-plan"]),
            page(26865, preflight.INDIA_SLUG, "draft"),
            page(31000, "unrelated__trashed", "trash", prior_slugs=["unrelated"]),
        ]
        self.new = [page(page_id, slug, "draft") for page_id, slug in enumerate(preflight.NEW_SLUGS, 32000)]
        self.before = capture("2026-11-28 20:03:00 UTC", deepcopy(self.existing))
        self.after = capture("2026-11-28 20:05:00 UTC", deepcopy(self.new + self.existing))

    def review(self, before=None, after=None, **scope):
        return check.review(self.before if before is None else before, BEFORE_PIN,
                            self.after if after is None else after, AFTER_PIN, now=NOW, **scope)

    def test_exact_batch_reports_only_observed_new_ids(self):
        receipt = self.review()
        self.assertEqual(receipt["status"], "NATIVE_DRAFT_BATCH_RECONCILED")
        self.assertEqual(receipt["scope"], "NATIVE_PAGE_INVENTORY_ONLY")
        self.assertEqual(receipt["before_capture_sha256"], BEFORE_PIN)
        self.assertEqual(receipt["after_capture_sha256"], AFTER_PIN)
        self.assertEqual(receipt["preexisting_native_pages_preserved"], len(self.existing))
        self.assertNotIn("schema", receipt)
        self.assertNotIn("draft_scope_sha256", receipt)
        self.assertEqual(receipt["drafts"], [{"path": f"/{row['post_name']}/", "cms_page_id": row["id"]}
                                            for row in self.new])
        for flag in check.UNVERIFIED:
            self.assertIs(receipt[flag], False)

    def test_pinned_scope_permits_only_its_six_planned_country_routes(self):
        country = [row for row in self.new if row["post_name"] in preflight.COUNTRY_SLUGS]
        rest = [row for row in self.new if row["post_name"] in preflight.REGIONAL_SLUGS]
        options = {"draft_scope": COUNTRY_SCOPE, "draft_scope_sha256": SCOPE_PIN}
        receipt = self.review(after=capture(self.after["captured_at_utc"], self.existing + country), **options)
        self.assertEqual(receipt["status"], "NATIVE_DRAFT_BATCH_RECONCILED")
        self.assertEqual(receipt["schema"], check.SCOPED_RECEIPT_SCHEMA)
        self.assertEqual(receipt["draft_scope_sha256"], SCOPE_PIN)
        self.assertEqual(receipt["drafts"], [{"path": f"/{row['post_name']}/", "cms_page_id": row["id"]}
                                             for row in country])
        for flag in check.UNVERIFIED:
            self.assertIs(receipt[flag], False)
        for rows in (country[:-1], country + rest[:1], country[:-1] + rest[:1], self.new):
            with self.subTest(routes=[row["post_name"] for row in rows]), self.assertRaisesRegex(
                    ValueError, "reviewed draft scope"):
                self.review(after=capture(self.after["captured_at_utc"], self.existing + rows), **options)

    def test_scope_requires_exact_site_paths_and_a_hash(self):
        for updates in ({"site_origin": "https://other.example"}, {"schema": "unexpected"}, {"approval": True},
                        {"draft_routes": []}, {"draft_routes": [COUNTRY_PATHS[0]] * 2},
                        {"draft_routes": [f"/{preflight.INDIA_SLUG}/"]}, {"draft_routes": ["/off-plan-dubai-de/"]},
                        {"draft_routes": [preflight.SITE + COUNTRY_PATHS[0]]}):
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, "(?i)native draft scope"):
                self.review(draft_scope=COUNTRY_SCOPE | updates, draft_scope_sha256=SCOPE_PIN)
        with self.assertRaisesRegex(ValueError, "site or hash differs"):
            self.review(draft_scope=COUNTRY_SCOPE)

    def test_scoped_initial_batch_still_requires_a_clean_known_alias_baseline(self):
        before = capture(self.before["captured_at_utc"], self.existing + [self.new[-1]])
        after = capture(self.after["captured_at_utc"], self.existing + self.new[:-2] + [self.new[-1]])
        with self.assertRaisesRegex(ValueError, "Before inventory holds an off-plan route"):
            self.review(before=before, after=after, draft_scope=COUNTRY_SCOPE, draft_scope_sha256=SCOPE_PIN)

    def test_before_must_clear_native_route_claims_and_both_alias_maps(self):
        for conflicting in (page(31500, self.new[0]["post_name"], "custom_status"),
                            page(31500, "another__trashed", "trash", prior_slugs=[self.new[0]["post_name"]])):
            with self.subTest(conflicting=conflicting["post_status"]), self.assertRaisesRegex(ValueError, "Before inventory"):
                self.review(before=capture(self.before["captured_at_utc"], self.existing + [conflicting]))
        for option in ("bsre_offplan_country_page_ids_v1", "bsre_offplan_regional_intake_page_ids_v1"):
            for snapshot, message in (("before", "Before inventory"), ("after", "option readback changed")):
                changed = deepcopy(getattr(self, snapshot))
                changed["options"][option] = {"/unexpected/": 32000}
                with self.subTest(option=option, snapshot=snapshot), self.assertRaisesRegex(ValueError, message):
                    self.review(**{snapshot: changed})

    def test_preexisting_rows_are_preserved_including_unrelated_trash(self):
        for pages, message in (
            (self.new + self.existing[:-1], "preexisting native page"),
            (self.new + self.existing[:-1] + [self.existing[-1] | {"prior_slugs": ["renamed"]}],
             "preexisting native page"),
            (self.new + self.existing[:2] + [self.existing[2] | {"post_status": "private"}] + self.existing[3:],
             "Protected India draft"),
            (self.new + self.existing[:1] + [self.existing[1] | {"page_template": "other.php"}] + self.existing[2:],
             "preexisting native page"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.review(after=capture(self.after["captured_at_utc"], pages))

    def test_holds_missing_extra_duplicate_or_substituted_drafts(self):
        for new, message in (
            (self.new[1:], "exactly the eight"),
            (self.new + [page(35000, "unrelated-new", "auto-draft")], "exactly the eight"),
            ([self.new[0] | {"post_name": self.new[1]["post_name"]}] + self.new[1:], "exactly the eight"),
            ([self.new[0] | {"post_name": self.new[0]["post_name"] + "-2"}] + self.new[1:], "exactly the eight"),
            ([self.new[0] | {"id": self.existing[-1]["id"]}] + self.new[1:], "duplicate native page ID"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.review(after=capture(self.after["captured_at_utc"], new + self.existing))

    def test_each_new_page_must_be_an_exact_unregistered_draft(self):
        for field, value in (
            ("post_parent", 26750), ("page_uri", "nested/other"), ("post_status", "publish"),
            ("page_template", "different.php"), ("password_protected", True), ("public_permalink", "unexpected"),
            ("prior_slugs", ["unrelated"]), ("bsre_service_meta", ["off-plan"]), ("bsre_parent_meta", ["1"]),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "exact root drafts"):
                self.review(after=capture(self.after["captured_at_utc"],
                                          [self.new[0] | {field: value}] + self.new[1:] + self.existing))

    def test_each_capture_requires_same_current_dubai_day_and_complete_view(self):
        for snapshot, changed, message in (
            ("before", {"captured_at_utc": "2026-11-28 19:59:59 UTC"}, "current Dubai date"),
            ("after", {"captured_at_utc": "2026-11-28 21:00:01 UTC"}, "current Dubai date"),
            ("after", {"captured_at_utc": "2026-11-28 20:02:59 UTC"}, "strictly later"),
            ("after", {"captured_at_utc": self.before["captured_at_utc"]}, "strictly later"),
            ("before", {"view": self.before["view"] | {"complete": False}}, "incomplete"),
            ("after", {"view": self.after["view"] | {"filters": ["draft"]}}, "filtered"),
            ("after", {"site_origin": "https://other.example"}, "site differs"),
        ):
            with self.subTest(snapshot=snapshot, changed=changed), self.assertRaisesRegex(ValueError, message):
                self.review(**{snapshot: getattr(self, snapshot) | changed})

    def test_cli_checks_both_pins_and_keeps_ids_out_of_hold_receipt(self):
        with TemporaryDirectory() as directory:
            args = ["check_native_draft_batch.py"]
            for label in ("before", "after"):
                path = Path(directory) / f"{label}.json"
                data = json.dumps(getattr(self, label)).encode("utf-8")
                path.write_bytes(data)
                args.extend([str(path), sha256(data).hexdigest()])
            with patch.object(check, "datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                for index in (0, 2, 4):
                    invocation = args.copy()
                    if index:
                        invocation[index] = "0" * 64
                    output = StringIO()
                    with patch("sys.argv", invocation), redirect_stdout(output):
                        status = check.main()
                    receipt = json.loads(output.getvalue())
                    if index:
                        self.assertEqual(status, 3)
                        self.assertEqual(receipt["status"], "HOLD")
                        self.assertIn("SHA-256 mismatch", receipt["reason"])
                        self.assertNotIn("drafts", receipt)
                    else:
                        self.assertEqual(status, 0)
                        self.assertEqual(len(receipt["drafts"]), 8)

    def test_cli_hash_pins_the_reviewed_scope(self):
        with TemporaryDirectory() as directory:
            country = [row for row in self.new if row["post_name"] in preflight.COUNTRY_SLUGS]
            after = capture(self.after["captured_at_utc"], self.existing + country)
            args = ["check_native_draft_batch.py"]
            for label, document in (("before", self.before), ("after", after), ("scope", COUNTRY_SCOPE)):
                path = Path(directory) / f"{label}.json"
                data = json.dumps(document).encode("utf-8")
                path.write_bytes(data)
                if label == "scope":
                    args.append("--draft-scope")
                args.extend([str(path), sha256(data).hexdigest()])
            with patch.object(check, "datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                for pin, expected_status in ((args[-1], 0), ("0" * 64, 3)):
                    output = StringIO()
                    with patch("sys.argv", args[:-1] + [pin]), redirect_stdout(output):
                        self.assertEqual(check.main(), expected_status)
                    receipt = json.loads(output.getvalue())
                    if expected_status == 0:
                        self.assertEqual(receipt["draft_scope_sha256"], pin)
                    else:
                        self.assertIn("SHA-256 mismatch", receipt["reason"])
                        self.assertNotIn("drafts", receipt)
