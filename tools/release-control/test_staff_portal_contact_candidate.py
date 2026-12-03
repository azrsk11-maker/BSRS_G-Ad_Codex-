"""Check the private candidate builder's file boundaries with synthetic inputs."""

import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "staff_portal_contact_candidate",
    Path(__file__).with_name("staff-portal-contact") / "build_candidate.py",
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class StaffPortalContactCandidateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / "input"
        self.source.mkdir()

    def test_unrecognized_input_bytes_never_build(self):
        (self.source / "Code.gs").write_bytes(b"synthetic unrelated input")
        with self.assertRaisesRegex(ValueError, "source identity"):
            builder.build(self.source)

    def test_pinned_input_changes_only_declared_files(self):
        inputs = {
            "Code.gs": b"server",
            "Index.html": b"client",
            "journal.headers.tsv": b"journal_id\tcorrects_journal_id\r\n",
            "assignments.headers.tsv": b"assignment_id\r\n",
            "appsscript.json": b"{}\n",
        }
        pins = {name: builder.digest(raw) for name, raw in inputs.items()}
        for name, raw in inputs.items():
            (self.source / name).write_bytes(raw)
        with patch.object(builder, "ORIGINAL", pins), patch.object(
            builder, "revised_server", side_effect=lambda source, *, recovery: "held server" if recovery else "updated server",
        ), patch.object(builder, "revised_client", return_value="updated client"):
            candidate = builder.build(self.source)
            recovery = builder.build(self.source, recovery=True)
        manifest = json.loads(candidate.pop("manifest.json"))
        self.assertEqual(manifest, {
            "scope": "LOCAL_REVIEW_ONLY", "original_sha256": pins,
            "candidate_sha256": {name: builder.digest(raw) for name, raw in candidate.items()},
        })
        self.assertEqual(candidate["journal.headers.tsv"], b"journal_id\tcorrects_journal_id\tcontact_channel\r\n")
        for name in ("assignments.headers.tsv", "appsscript.json"):
            self.assertEqual(candidate[name], inputs[name])
        self.assertEqual(recovery["Code.gs"], b"held server")
        self.assertEqual(recovery["Index.html"], inputs["Index.html"])
        for name in ("assignments.headers.tsv", "appsscript.json", "journal.headers.tsv"):
            self.assertEqual(recovery[name], candidate[name])
        self.assertEqual(json.loads(recovery["manifest.json"]), {
            "scope": "LOCAL_REVIEW_ONLY", "original_sha256": pins,
            "profile": "LEGACY_FORM_ON_EXPANDED_JOURNAL",
            "candidate_sha256": {name: builder.digest(raw) for name, raw in recovery.items() if name != "manifest.json"},
        })

    def test_output_is_new_and_external_to_source_checkout(self):
        checkout = self.root / "checkout"
        checkout.mkdir()
        output = self.root / "private-review"
        with patch.object(builder, "SOURCE_ROOT", checkout):
            with self.assertRaisesRegex(ValueError, "outside the repository"):
                builder.save_new({"manifest.json": b"local fixture"}, checkout / "unexpected")
            self.assertEqual(list(checkout.iterdir()), [])
            builder.save_new({"manifest.json": b"complete local fixture"}, output)
            with self.assertRaises(FileExistsError):
                builder.save_new({"manifest.json": b"unexpected replacement"}, output)
        self.assertEqual((output / "manifest.json").read_bytes(), b"complete local fixture")


if __name__ == "__main__":
    unittest.main()
