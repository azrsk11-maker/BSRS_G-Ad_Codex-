"""Check held RSA choices without provider access or private copy."""

from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

import project_first_paid_rsa_copy as copy_scope
import test_check_paused_group_type_readback as fixtures


class FirstPaidRSACopyTests(TestCase):
    def setUp(self):
        fixture = fixtures.PausedGroupTypeBridgeTest()
        fixture.setUp()
        self.scope = fixture.scope | {"groups": [group for group in fixture.scope["groups"]
                                                 if group["locale"] in copy_scope.FIRST_PAID_LOCALES]}
        self.ledger = {"schema": "bsre.offplan.held-rsa-candidates.v1", "account_id": fixture.account,
                       "provider_payloads": 0, "approved_variants": 0, "slots": []}
        self.routes = {"status": "PASS", "profile_routes": {}}
        for group in fixture.scope["groups"]:
            locale = group["locale"]
            path = f"/off-plan-dubai-{locale.lower()}/"
            assets = {"source_sha256": "a" * 64, "headlines": [{"text": "Fixture headline", "pinned_field": "HEADLINE_1"}],
                      "descriptions": [{"text": "Fixture description", "pinned_field": None}]}
            self.ledger["slots"].append(group | {"proposed_root_path": path, "selected_variant": None,
                                                 "authorized_final_url": None, "variants": {"retained_copy": assets}})
            self.routes["profile_routes"][path] = {"ads_configured": locale in copy_scope.FIRST_PAID_LOCALES,
                                                      "intake_available": True, "default_denied": True}

    def project(self, choices=None, *, change_scope=False):
        raw = tuple(json.dumps(item).encode("utf-8") for item in (self.scope, self.ledger, self.routes))
        pins = dict(zip(("FIRST_PAID_SCOPE_SHA256", "LEDGER_SHA256", "ROUTE_RECEIPT_SHA256"),
                        (sha256(item).hexdigest() for item in raw)))
        if change_scope:
            raw = (raw[0] + b"\n", *raw[1:])
        with patch.multiple(copy_scope, **pins):
            return copy_scope.project(*raw, choices=choices)

    def test_no_default_copy_selection_or_authority(self):
        outputs = self.project()
        self.assertEqual(set(outputs), {copy_scope.MANIFEST})
        manifest = json.loads(outputs[copy_scope.MANIFEST])
        self.assertEqual(set(manifest["options"]), copy_scope.FIRST_PAID_LOCALES)
        self.assertTrue(all(row["selected_for_rehearsal"] is None for row in manifest["options"].values()))
        self.assertIsNone(manifest["rsa_review_sha256"])
        self.assertFalse(manifest["copy_approval_verified"])
        self.assertFalse(manifest["hosted_destinations_verified"])

    def test_explicit_selection_reuses_exact_planned_paths_and_pins(self):
        choices = dict.fromkeys(copy_scope.FIRST_PAID_LOCALES, "retained_copy")
        outputs = self.project(choices)
        review = json.loads(outputs[copy_scope.REVIEW])
        self.assertEqual(len(review["ads"]), 5)
        self.assertEqual(review["status"], "HOLD")
        self.assertFalse(review["apply_authorized"])
        for ad in review["ads"]:
            source = next(slot for slot in self.ledger["slots"] if slot["locale"] == ad["locale"])
            self.assertEqual(ad["final_url"], copy_scope.SITE + source["proposed_root_path"])
            self.assertEqual(ad["headlines"], source["variants"]["retained_copy"]["headlines"])
        self.assertEqual(sha256(outputs[copy_scope.REVIEW]).hexdigest(),
                         json.loads(outputs[copy_scope.MANIFEST])["rsa_review_sha256"])

    def test_missing_unknown_and_intake_only_choices_hold(self):
        choices = dict.fromkeys(copy_scope.FIRST_PAID_LOCALES, "retained_copy")
        for changed in ({"en-DE": "retained_copy"}, choices | {"en-TW": "unknown"},
                        choices | {"fr-FR": "retained_copy"}):
            with self.subTest(choices=tuple(changed)), self.assertRaises(ValueError):
                self.project(changed)
        with self.assertRaisesRegex(ValueError, "exact first-paid group scope"):
            self.project(change_scope=True)

    def test_intake_only_route_cannot_satisfy_paid_copy_slot(self):
        self.routes["profile_routes"]["/off-plan-dubai-en-tw/"]["ads_configured"] = False
        with self.assertRaisesRegex(ValueError, "exact rehearsed paid group and route"):
            self.project()
