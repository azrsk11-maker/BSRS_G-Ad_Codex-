from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import check_native_draft_readback as check


NOW = datetime(2026, 11, 28, 21, 0, tzinfo=timezone.utc)


def page(page_id, slug, status, **fields):
    return {"id": page_id, "post_name": slug, "page_uri": slug, "post_parent": 0, "post_status": status,
            "page_template": "", "password_protected": False, "public_permalink": None,
            "bsre_service_meta": [], "bsre_parent_meta": [], "prior_slugs": []} | fields


class NativeReadbackTests(TestCase):
    def setUp(self):
        self.capture = {
            "schema": check.SCHEMA, "site_origin": check.SITE, "captured_at_utc": "2026-11-28 20:03:00 UTC",
            "view": check.VIEW | {"row_count": 3},
            "options": {"bsre_parent_draft": 26750, "bsre_draft_pages_offplan_id": 26751,
                        "bsre_offplan_country_page_ids_v1": {}, "bsre_offplan_regional_intake_page_ids_v1": {}},
            "pages": [
                page(26750, "enquire", "publish", bsre_parent_meta=["1"]),
                page(26751, "off-plan", "publish", post_parent=26750, page_uri="enquire/off-plan",
                     public_permalink=check.SITE + "/enquire/off-plan/", bsre_service_meta=["off-plan"]),
                page(26865, check.INDIA_SLUG, "draft"),
            ],
        }

    def review(self):
        return check.review(self.capture, "a" * 64, now=NOW)

    def append(self, record):
        self.capture["pages"].append(record)
        self.capture["view"]["row_count"] = len(self.capture["pages"])

    def test_exact_protected_pages_and_eight_unoccupied_routes(self):
        result = self.review()
        self.assertEqual(result["status"], "NATIVE_INVENTORY_RECONCILED")
        routes = {row["path"]: row["state"] for row in result["routes"]}
        self.assertEqual(len(routes), 9)
        self.assertEqual(routes["/off-plan-dubai-en-in/"], "PRESERVE_INDIA_DRAFT")
        self.assertEqual(sum(state == "NO_NATIVE_PAGE_OCCUPANCY_OBSERVED" for state in routes.values()), 8)
        for key in ("planning_slot_assignment_verified", "draft_creation_authorized", "publication_authorized"):
            self.assertFalse(result[key])

    def test_each_existing_root_status_blocks_its_exact_destination(self):
        self.append(page(31500, check.NEW_SLUGS[0], "draft"))
        for status in ("publish", "draft", "pending", "private", "trash", "auto-draft", "future", "custom_status"):
            with self.subTest(status=status):
                self.capture["pages"][-1]["post_status"] = status
                result = self.review()
                self.assertEqual(result["status"], "HOLD")
                self.assertEqual(result["routes"][0]["state"], "HOLD_ROOT_OCCUPIED")

    def test_previous_slug_and_occupied_india_route_are_held(self):
        self.append(page(31500, "old-post__trashed", "trash", prior_slugs=[check.NEW_SLUGS[0]]))
        self.append(page(31501, check.INDIA_SLUG, "draft"))
        finding = self.review()["routes"]
        self.assertEqual(finding[0]["state"], "HOLD_ROOT_OCCUPIED")
        self.assertEqual(finding[-1]["state"], "HOLD_ROOT_OCCUPIED")
        self.assertEqual(finding[-1]["additional_root_claims"], 1)

    def test_live_permalink_claim_can_conflict_from_another_parent(self):
        self.append(page(31500, "alternate-branch", "publish", post_parent=26750,
                         public_permalink=check.SITE + "/" + check.NEW_SLUGS[0] + "/"))
        self.assertEqual(self.review()["routes"][0]["state"], "HOLD_ROOT_OCCUPIED")

    def test_duplicate_id_and_protected_canonical_collision_fail_closed(self):
        self.append(page(26865, "reused-id", "draft"))
        with self.assertRaisesRegex(ValueError, "duplicate native page ID"):
            self.review()
        self.capture["pages"][-1] = page(31500, "off-plan", "draft", post_parent=26750)
        with self.assertRaisesRegex(ValueError, "protected hub or canonical route"):
            self.review()

    def test_rejects_changed_india_or_canonical_binding(self):
        self.capture["pages"][2]["post_parent"] = 26750
        with self.assertRaisesRegex(ValueError, "India draft differs"):
            self.review()
        self.capture["pages"][2]["post_parent"] = 0
        self.capture["pages"][1]["bsre_service_meta"] = ["resale"]
        with self.assertRaisesRegex(ValueError, "canonical page differs"):
            self.review()

    def test_residual_runtime_alias_binding_is_held_even_if_page_absent(self):
        self.capture["options"]["bsre_offplan_country_page_ids_v1"] = {"/off-plan-dubai-en-de/": 36000}
        result = self.review()
        self.assertEqual(result["status"], "HOLD")
        self.assertFalse(result["native_alias_maps_empty"])

    def test_wrong_origin_old_or_future_and_filtered_views_fail_closed(self):
        for key, value, message in (
            ("site_origin", "https://other.example", "site differs"),
            ("captured_at_utc", "2026-11-28 19:59:59 UTC", "current Dubai date"),
            ("captured_at_utc", "2026-11-28 21:00:01 UTC", "current Dubai date"),
            ("captured_at_utc", "unrelated private input", "capture UTC timestamp"),
            ("view", check.VIEW | {"row_count": 4}, "inconsistent row count"),
            ("view", check.VIEW | {"row_count": 3, "filters": ["draft"]}, "filtered"),
            ("view", check.VIEW | {"row_count": 3, "complete": False}, "incomplete"),
        ):
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, message):
                check.review(self.capture | {key: value}, "a" * 64, now=NOW)
        with self.assertRaisesRegex(ValueError, "normalized native WordPress"):
            check.review({"http_status": 404}, "a" * 64, now=NOW)

    def test_pinned_input_rejects_changed_bytes_or_duplicate_json_keys(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "capture.json"
            data = json.dumps(self.capture).encode()
            pin = sha256(data).hexdigest()
            path.write_bytes(data)
            self.assertEqual(check.pinned_capture(path, pin), self.capture)
            path.write_bytes(data + b"\n")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                check.pinned_capture(path, pin)
            duplicate_key = b'{"schema":"a","schema":"b"}'
            path.write_bytes(duplicate_key)
            with self.assertRaisesRegex(ValueError, "Duplicate capture field"):
                check.pinned_capture(path, sha256(duplicate_key).hexdigest())
