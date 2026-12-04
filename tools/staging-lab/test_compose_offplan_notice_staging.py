"""Focused synthetic tests for the off-plan staging input boundary."""

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile


SCRIPT = Path(__file__).with_name("compose-offplan-notice-staging.py")
SPEC = spec_from_file_location("compose_offplan_notice_staging", SCRIPT)
composer = module_from_spec(SPEC)
SPEC.loader.exec_module(composer)


def digest(data):
    return composer.digest(data)


class ComposerTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.regional_path = self.root / "regional.json"
        self.index_path = self.root / "index.json"
        self.kit_path = self.root / "review.zip"
        self.regional = {
            "schema": "bsre.offplan.native-editor-review-packet.v1",
            "status": "PRIVATE_EDITOR_REVIEW_HOLD", "site_origin": composer.ORIGIN,
            **composer.AUTHORITY, "drafts": [],
        }
        self.index = {
            "schema": "bsre.offplan.website-private-review-index.v1", "status": "PRIVATE_REVIEW_ONLY",
            "site": composer.ORIGIN, "publication_authorized_by_this_index": False,
            "ads_change_authorized_by_this_index": False, "routes": {}, "notices": {},
        }
        for locale in reversed(composer.LANDING_LOCALES):
            slug = f"off-plan-dubai-{locale.lower()}"
            route = f"/{slug}/"
            title = "Synthetic identical English landing" if locale.startswith("en-") else f"Synthetic {locale}"
            file = f"{slug}.private.html"
            body = f"<p>Synthetic {locale}</p>".encode("utf-8")
            (self.root / file).write_bytes(body)
            row = {
                "locale": locale, "path": route, "slug": slug, "post_type": "page", "post_parent": 0,
                "post_status": "draft", "page_template": "default", "cms_page_id": None,
                "editor_title": title, "editor_title_sha256": digest(title.encode("utf-8")),
                "editor_copy_approved": False, "editor_body_file": file, "editor_body_sha256": digest(body),
                "editor_body_bytes": len(body),
            }
            self.regional["drafts"].append(row)
            notice = f"/property-enquiry-privacy-notice-{locale.lower()}/"
            self.index["routes"][route] = {
                "locale": locale, "notice_path": notice if locale in composer.NOTICE_LOCALES else composer.ENGLISH_NOTICE_PATH,
                "historical_cms_id": None, "new_verified_cms_id": None, "status": "private_editor_proposal",
                "editor_body_sha256": row["editor_body_sha256"], "editor_title_sha256": row["editor_title_sha256"],
            }

        english_member = "notice-review/NOTICE_ADDENDUM.en.html"
        self.kit_members = {f"synthetic/{number}": b"Unused fixture member" for number in range(5)}
        self.kit_members[english_member] = b"<p>Synthetic English control.</p>"
        self.index["notices"][composer.ENGLISH_NOTICE_PATH] = {
            "member": english_member, "actual_cms_id": None,
            "editor_fragment_sha256": digest(self.kit_members[english_member]),
        }
        for locale in composer.NOTICE_LOCALES:
            member = f"notice-review/PROPERTY-ENQUIRY-NOTICE.{locale}.draft.html"
            body = (f"<!-- wp:html -->\n<article lang=\"{locale}\"><h1>Test &amp; <em>{locale}</em></h1>"
                    "</article>\n<!-- /wp:html -->").encode("utf-8")
            route = f"/property-enquiry-privacy-notice-{locale.lower()}/"
            self.kit_members[member] = body
            self.index["notices"][route] = {
                "member": member, "actual_cms_id": None, "editor_fragment_sha256": digest(body),
            }
        self.kit_manifest = {
            "schema": "bsre.offplan.wordpress-review-kit.v3", "site": composer.ORIGIN,
            "publication_authorized": False, "ads_activation_authorized": False,
            "files": {name: {"bytes": len(body), "sha256": digest(body)} for name, body in self.kit_members.items()},
        }
        for path, locale, cms_id, state in (
            ("/enquire/off-plan/", "en-AE", 26751, "observed_published"),
            ("/off-plan-dubai-en-in/", "en-IN", 26865, "observed_draft"),
        ):
            self.index["routes"][path] = {
                "locale": locale, "historical_cms_id": cms_id, "new_verified_cms_id": None,
                "status": state, "editor_body_sha256": digest(b"Existing") if state == "observed_draft" else None,
            }
        self.pins = self.write_fixture()

    def write_fixture(self):
        with ZipFile(self.kit_path, "w") as kit:
            kit.writestr("MANIFEST.json", json.dumps(self.kit_manifest))
            for name, body in self.kit_members.items():
                kit.writestr(name, body)
        self.regional_path.write_bytes(json.dumps(self.regional).encode("utf-8"))
        self.index["inputs"] = {
            "kit": {"sha256": digest(self.kit_path.read_bytes())},
            "regional_editor": {"sha256": digest(self.regional_path.read_bytes())},
        }
        self.index_path.write_bytes(json.dumps(self.index).encode("utf-8"))
        return {
            "review_kit_sha256": digest(self.kit_path.read_bytes()),
            "regional_editor_manifest_sha256": digest(self.regional_path.read_bytes()),
            "website_review_index_sha256": digest(self.index_path.read_bytes()),
        }

    def compose(self):
        with patch.object(composer, "PINS", self.pins):
            return composer.compose(self.regional_path, self.index_path, self.kit_path)

    def invoke(self, output, *args):
        argv = [str(SCRIPT), "--regional-manifest", str(self.regional_path),
                "--review-index", str(self.index_path), "--review-kit", str(self.kit_path),
                "--output-dir", str(output), *args]
        report = StringIO()
        with patch.object(composer, "PINS", self.pins), patch.object(sys, "argv", argv), redirect_stdout(report):
            composer.main()
        return json.loads(report.getvalue())

    def test_compose_keeps_nine_distinct_proposals_and_three_controls(self):
        files = self.compose()
        self.assertEqual(files, self.compose())
        manifest = json.loads(files[composer.OUTPUT_MANIFEST])
        drafts = manifest["drafts"]
        self.assertEqual(len(files), 10)
        self.assertEqual([row["proposal_id"] for row in drafts],
                         [f"landing:{locale}" for locale in composer.LANDING_LOCALES]
                         + [f"notice:{locale}" for locale in composer.NOTICE_LOCALES])
        self.assertEqual([row["fixture_post_date"] for row in drafts],
                         [f"2000-01-01 00:00:{ordinal:02d}" for ordinal in range(1, 10)])
        for row in drafts:
            self.assertEqual(row["post_parent"], 0)
            self.assertEqual(row["post_status"], "draft")
            self.assertIsNone(row["cms_page_id"])
            self.assertFalse(row["editor_copy_approved"])
            self.assertEqual(digest(files[row["editor_body_file"]]), row["editor_body_sha256"])
        for row in drafts[6:]:
            self.assertEqual(row["editor_title"], f"Test & {row['locale']}")
            self.assertEqual(row["editor_title_source"], "localized_notice_article_h1_review_only")
        controls = manifest["existing_controls"]
        self.assertEqual([row["observed_cms_page_id"] for row in controls], [26751, 26865, None])
        self.assertTrue(all(not row["included_in_drafts"] for row in controls))
        self.assertFalse({row["path"] for row in controls} & {row["path"] for row in drafts})
        self.assertTrue(all(manifest[field] is False for field in composer.AUTHORITY))

    def test_changed_landing_body_is_refused_before_output(self):
        name = self.regional["drafts"][0]["editor_body_file"]
        (self.root / name).write_bytes(b"Changed landing")
        output = self.root / "packet"
        error = StringIO()
        with self.assertRaises(SystemExit) as raised, redirect_stderr(error):
            self.invoke(output)
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Pinned landing body bytes changed", error.getvalue())
        self.assertFalse(output.exists())

    def test_repinning_outer_kit_cannot_replace_notice_member(self):
        self.kit_members["notice-review/PROPERTY-ENQUIRY-NOTICE.fr-FR.draft.html"] = b"Replaced private fixture"
        self.pins = self.write_fixture()
        with self.assertRaisesRegex(ValueError, "Localized notice differs"):
            self.compose()

    def test_repinning_manifests_cannot_change_draft_state(self):
        self.regional["drafts"][0]["post_status"] = "publish"
        self.pins = self.write_fixture()
        with self.assertRaisesRegex(ValueError, "Regional draft content, identity or state changed"):
            self.compose()

    def test_verify_refuses_edited_private_output_without_rewriting_it(self):
        output = self.root / "packet"
        composed = self.invoke(output)
        verified = self.invoke(output, "--verify")
        self.assertEqual(composed["manifest_sha256"], verified["manifest_sha256"])
        self.assertEqual(verified["status"], "VERIFIED")
        revised = output / "property-enquiry-privacy-notice-de-de.private.html"
        revised.write_bytes(b"Edited output")
        error = StringIO()
        with self.assertRaises(SystemExit) as raised, redirect_stderr(error):
            self.invoke(output, "--verify")
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Private staging packet bytes changed", error.getvalue())
        self.assertEqual(revised.read_bytes(), b"Edited output")

    def test_source_checkout_as_output_is_refused(self):
        error = StringIO()
        with self.assertRaises(SystemExit) as raised, redirect_stderr(error):
            self.invoke(composer.SOURCE_ROOT)
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("outside the source checkout", error.getvalue())


if __name__ == "__main__":
    unittest.main()
