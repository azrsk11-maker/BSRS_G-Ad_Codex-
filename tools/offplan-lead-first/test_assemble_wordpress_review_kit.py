"""Exercise the review kit with synthetic WordPress archives."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

import assemble_wordpress_review_kit as kit


def zip_bytes(entries):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        for member, body in entries:
            archive.writestr(member, body)
    return buffer.getvalue()


class WordPressReviewKitTests(unittest.TestCase):
    def setUp(self):
        self.components = {
            key: zip_bytes([("synthetic.txt", f"Synthetic {key} archive\n".encode("utf-8"))])
            for key in kit.COMPONENTS
        }
        self.pins = {
            key: (member, role, sha256(self.components[key]).hexdigest())
            for key, (member, role, _) in kit.COMPONENTS.items()
        }
        patcher = patch.object(kit, "COMPONENTS", self.pins)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.raw = kit.archive_bytes(self.components)
        with ZipFile(BytesIO(self.raw)) as archive:
            self.entries = [(member, archive.read(member)) for member in archive.infolist()]

    def test_deterministic_archive_and_manifest_roles(self):
        self.assertEqual(self.raw, kit.archive_bytes(dict(reversed(self.components.items()))))
        kit.verify(self.raw)
        roles = {
            "START-HERE.md": "OPERATOR_REVIEW",
            "notice-review/NOTICE_ADDENDUM.en.html": "UNPUBLISHED_NOTICE_REVIEW",
            "forward/bsre-enquiries-0.2.29.zip": "FORWARD",
            "recovery/bsre-enquiries-0.2.30.zip": "SCOPED_RECOVERY_FROM_FORWARD",
            "recovery/dated-preimage-0.2.12.zip": "DATED_PREIMAGE_REFERENCE",
            "discovery/bsre-offplan-discovery-0.1.2.zip": "OPT_IN_DISCOVERY",
        }
        with ZipFile(BytesIO(self.raw)) as archive:
            self.assertEqual(archive.namelist(), sorted([*roles, kit.MANIFEST]))
            manifest = json.loads(archive.read(kit.MANIFEST))
            self.assertEqual(manifest["scope"], "PRIVATE_WORDPRESS_RELEASE_REVIEW")
            self.assertIs(manifest["publication_authorized"], False)
            self.assertIs(manifest["ads_activation_authorized"], False)
            self.assertEqual(set(manifest["files"]), set(roles))
            for member, role in roles.items():
                with self.subTest(member=member):
                    body = archive.read(member)
                    self.assertEqual(manifest["files"][member], {
                        "role": role, "sha256": sha256(body).hexdigest(), "bytes": len(body),
                    })
            for key, (member, _, _) in self.pins.items():
                self.assertEqual(archive.read(member), self.components[key])

    def test_build_rejects_changed_or_crossed_component(self):
        for forward in (self.components["forward"] + b"changed", self.components["recovery"]):
            with self.subTest(forward=forward[-7:]), self.assertRaisesRegex(ValueError, "forward archive"):
                kit.archive_bytes(dict(self.components, forward=forward))

    def test_phone_profile_binds_its_own_versions_and_keeps_approval_false(self):
        successors = self.components | {
            key: zip_bytes([("synthetic.txt", f"New {key}\n".encode())])
            for key in ("forward", "recovery")
        }
        pins = {
            key: (member, role, sha256(successors[key]).hexdigest())
            for key, (member, role, _) in kit.PHONE_COMPONENTS.items()
        }
        with patch.object(kit, "PHONE_COMPONENTS", pins):
            raw = kit.archive_bytes(successors, profile=kit.PHONE_PROFILE)
            kit.verify(raw, profile=kit.PHONE_PROFILE)
            with self.assertRaisesRegex(ValueError, "archive inventory"):
                kit.verify(raw)
            with self.assertRaisesRegex(ValueError, "archive inventory"):
                kit.verify(self.raw, profile=kit.PHONE_PROFILE)
            with self.assertRaisesRegex(ValueError, "forward archive"):
                kit.archive_bytes(self.components, profile=kit.PHONE_PROFILE)
            with self.assertRaisesRegex(ValueError, "recovery archive"):
                kit.archive_bytes(successors | {"recovery": self.components["recovery"]},
                                  profile=kit.PHONE_PROFILE)
        with ZipFile(BytesIO(raw)) as archive:
            manifest = json.loads(archive.read(kit.MANIFEST))
            self.assertEqual(manifest["schema"], "bsre.offplan.wordpress-review-kit.v2")
            self.assertIs(manifest["publication_authorized"], False)
            self.assertIs(manifest["ads_activation_authorized"], False)
            for member in ("forward/bsre-enquiries-0.2.31.zip", "recovery/bsre-enquiries-0.2.32.zip"):
                self.assertIn(member, manifest["files"])

    def test_verify_rejects_changed_or_crossed_component(self):
        member_name = self.pins["forward"][0]
        for replacement in (self.components["forward"] + b"changed", self.components["recovery"]):
            with self.subTest(replacement=replacement[-7:]):
                raw = zip_bytes([
                    (member, replacement if member.filename == member_name else body)
                    for member, body in self.entries
                ])
                with self.assertRaisesRegex(ValueError, "forward archive"):
                    kit.verify(raw)

    def test_withdrawal_profile_pins_every_local_article_and_the_pair(self):
        localized = {key: key.encode() for key in kit.NOTICE_DRAFT_COMPONENTS}
        components = self.components | localized
        pins = {key: (member, role, sha256(components[key]).hexdigest())
                for key, (member, role, _) in kit.WITHDRAWAL_COMPONENTS.items()}
        profile = kit.WITHDRAWAL_PROFILE
        with patch.object(kit, "WITHDRAWAL_COMPONENTS", pins):
            raw = kit.archive_bytes(components, profile=profile)
            kit.verify(raw, profile=profile)
            with self.assertRaisesRegex(ValueError, "exact WordPress review components"):
                kit.archive_bytes(self.components, profile=profile)
            with self.assertRaisesRegex(ValueError, "notice-de-DE draft"):
                kit.archive_bytes(components | {"notice-de-DE": localized["notice-fr-FR"]}, profile=profile)
            with self.assertRaisesRegex(ValueError, "recovery archive"):
                kit.archive_bytes(components | {"recovery": components["forward"]}, profile=profile)
            with self.assertRaisesRegex(ValueError, "archive inventory"):
                kit.verify(raw, profile=kit.PHONE_PROFILE)
        with ZipFile(BytesIO(raw)) as archive:
            manifest = json.loads(archive.read(kit.MANIFEST))
            self.assertEqual(manifest["schema"], "bsre.offplan.wordpress-review-kit.v3")
            self.assertIs(manifest["publication_authorized"], False)
            self.assertIs(manifest["ads_activation_authorized"], False)
            for member, role, _ in kit.NOTICE_DRAFT_COMPONENTS.values():
                self.assertEqual(manifest["files"][member]["role"], role)


    def test_verify_rejects_added_or_missing_member(self):
        inventories = {
            "added": [*self.entries, ("unreviewed.txt", b"unreviewed")],
            "missing": [(member, body) for member, body in self.entries if member.filename != kit.START],
        }
        for change, entries in inventories.items():
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "archive inventory"):
                kit.verify(zip_bytes(entries))

    def test_verify_rejects_duplicate_member(self):
        with self.assertWarnsRegex(UserWarning, "Duplicate name"):
            duplicate = zip_bytes([*self.entries, (kit.START, b"duplicate")])
        with self.assertRaisesRegex(ValueError, "archive inventory"):
            kit.verify(duplicate)

    def test_verify_rejects_changed_manifest_authority_or_digest(self):
        original_manifest = next(body for member, body in self.entries if member.filename == kit.MANIFEST)
        for field in ("publication_authorized", "ads_activation_authorized", "sha256"):
            with self.subTest(field=field):
                manifest = json.loads(original_manifest)
                if field == "sha256":
                    manifest["files"][kit.START][field] = "0" * 64
                else:
                    manifest[field] = True
                changed = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
                raw = zip_bytes([
                    (member, changed if member.filename == kit.MANIFEST else body)
                    for member, body in self.entries
                ])
                with self.assertRaisesRegex(ValueError, "Kit bytes differ"):
                    kit.verify(raw)

    def test_cli_build_rejects_existing_output_without_overwriting(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "existing.zip"
            original = b"existing bytes"
            output.write_bytes(original)
            args = ["assemble_wordpress_review_kit.py", "build", str(output)]
            for key, body in self.components.items():
                source = root / f"synthetic-{key}.zip"
                source.write_bytes(body)
                args.extend([f"--{key}", str(source)])
            stdout, stderr = StringIO(), StringIO()
            with patch("sys.argv", args), redirect_stdout(stdout), redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as caught:
                    kit.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("File exists", stderr.getvalue())
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
