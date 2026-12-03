from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_gtm_exports import VerificationError
import check_gtm_prepublication as verifier
from test_check_gtm_exports import ACCOUNT_ID, CONTAINER_ID, put_json, synthetic_export


class PrepublicationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.paths = {name: root / name for name in ("live", "draft", "observation", "capture", "archive")}
        self.live = synthetic_export(draft=False)
        self.draft = synthetic_export(draft=True)
        self.draft["exportTime"] = "2000-01-01 00:02:00"
        self.now = datetime(2000, 1, 1, 0, 5, tzinfo=timezone.utc)
        self.not_before = "2000-01-01T00:00:00Z"
        identity = {"account_id": ACCOUNT_ID, "container_id": CONTAINER_ID, "public_id": verifier.PUBLIC_ID}
        release = {"live_version_id": "1", "draft_workspace_id": "2"}
        original_pin = put_json(self.paths["capture"], {
            **identity, **release, "scope": "OFFPLAN_GTM_NATIVE_EXPORT_CAPTURE",
            "live_export_sha256": "a" * 64, "draft_export_sha256": "b" * 64, "candidate_zip_sha256": "c" * 64,
        })
        archive = b"Synthetic release ZIP digest fixture"
        self.paths["archive"].write_bytes(archive)
        archive_pin = sha256(archive).hexdigest()
        self.enterContext(patch.object(verifier, "GTM_CAPTURE_SHA256", original_pin))
        self.enterContext(patch.object(verifier, "FORWARD_SHA256", archive_pin))
        self.observation = {
            **identity, **release, "scope": verifier.PREPUBLICATION_SCOPE,
            "observed_at_utc": "2000-01-01T00:02:00Z", "reviewed_forward_archive_sha256": archive_pin,
        }

    def reconcile(self):
        self.observation.update(
            live_export_sha256=put_json(self.paths["live"], self.live),
            draft_export_sha256=put_json(self.paths["draft"], self.draft),
        )
        self.observation_pin = put_json(self.paths["observation"], self.observation)
        return self.verify()

    def verify(self):
        return verifier.verify_prepublication(
            *(self.paths[name] for name in ("live", "draft", "archive", "observation")),
            self.observation_pin, self.paths["capture"], self.not_before, now=self.now,
        )

    def test_match_does_not_grant_publication_or_verify_delivery(self):
        report = self.reconcile()
        self.assertEqual(report["status"], "MATCHED_PREPUBLICATION_INPUTS")
        self.assertEqual(report["rollback"]["tags"], 0)
        self.assertEqual(report["draft"]["tags"], 1)
        self.assertEqual(report["rollback"]["exported_at_utc"], self.not_before)
        self.assertEqual(report["draft"]["exported_at_utc"], self.observation["observed_at_utc"])
        for key in ("provider_state_independently_checked", "provider_conversion_verified", "publication_authorized"):
            self.assertIs(report[key], False)

    def test_mismatched_workspace_or_live_version_does_not_pass(self):
        for field, wrong in (("draft_workspace_id", "3"), ("live_version_id", "2"), ("container_id", "9")):
            with self.subTest(field=field), patch.dict(self.observation, {field: wrong}):
                with self.assertRaisesRegex(VerificationError, "scope, container, version or workspace"):
                    self.reconcile()

    def test_out_of_window_observations_fail(self):
        for value in ("1999-12-31T23:59:59Z", "2000-01-01T00:05:01Z", "2000-01-1T00:00:00Z"):
            with self.subTest(value=value), patch.dict(self.observation, {"observed_at_utc": value}):
                with self.assertRaisesRegex(VerificationError, "invalid GTM|outside the action window"):
                    self.reconcile()

    def test_fresh_observation_cannot_repin_exports_outside_its_window(self):
        for name, export in (("rollback", self.live), ("draft", self.draft)):
            for value in ("1999-12-31 23:59:59", "2000-01-01 00:02:01"):
                with self.subTest(name=name, value=value), patch.dict(export, {"exportTime": value}):
                    with self.assertRaisesRegex(VerificationError, f"{name} export is outside the action window"):
                        self.reconcile()

    def test_native_export_time_requires_canonical_utc_representation(self):
        for value in ("2000-01-1 00:01:00", "2000-01-01 04:01:00+04:00"):
            with self.subTest(value=value), patch.dict(self.draft, {"exportTime": value}):
                with self.assertRaisesRegex(VerificationError, "invalid GTM .*time"):
                    self.reconcile()

    def test_edited_archive_and_export_fail(self):
        self.reconcile()
        self.paths["draft"].write_bytes(self.paths["draft"].read_bytes() + b" ")
        with self.assertRaisesRegex(VerificationError, "export SHA-256 mismatch"):
            self.verify()
        self.paths["archive"].write_bytes(b"Other archive")
        with self.assertRaisesRegex(VerificationError, "forward archive differs"):
            self.reconcile()

    def test_reviewed_digest_alone_cannot_permit_a_different_tag(self):
        self.draft["containerVersion"]["tag"][0]["parameter"][0]["value"] = "<script>changed()</script>"
        with self.assertRaisesRegex(VerificationError, "differs from the guarded reviewed bootstrap"):
            self.reconcile()
