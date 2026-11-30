from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from join_first30_review import HOLD, INDEX_SCHEMA, MANIFEST_SCHEMA, join


class First30ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "selection"
        self.review = self.root / "review"
        self.body = b"<h2>Synthetic guide</h2><p>Prior copy</p><p>Preserve me</p>"
        self.meta = {"scope": "synthetic fixture"}
        self.page_id = "FIXTURE-1"
        self.route = "/fixture-1/"
        body_pin = self.write(self.source, "page/body.html", self.body)[1]
        meta_pin = self.write(self.source, "page/metadata.json", self.meta)[1]
        pages = [{
            "page_id": f"FIXTURE-{i}", "route": f"/fixture-{i}/",
            "body_for_review": {"path": "page/body.html", "sha256": body_pin},
            "metadata": {"path": "page/metadata.json", "sha256": meta_pin},
            "publish_ready": False, "cms_import_or_publication_approved": False,
        } for i in range(1, 31)]
        self.selection = self.write(self.source, "selection.json", {"pages": pages})
        self.base = self.write(self.review, "index.json", {
            "schema": INDEX_SCHEMA, "scope": HOLD, "selection_sha256": self.selection[1],
            "draft_writes_performed": False, "publication_authorized": False,
            "manifest_sha256": {}, "subjects": {},
        })
        candidate = self.body.replace(b"Prior copy", "New café copy".encode())
        candidate_pin = self.write(self.review, "added/body.html", candidate)[1]
        self.record = {
            "route": self.route, "original_body_sha256": body_pin,
            "unchanged_original_metadata_sha256": meta_pin, "candidate": "body.html",
            "candidate_sha256": candidate_pin, "original_paragraph": "<p>Prior copy</p>",
            "proposed_paragraph": "<p>New café copy</p>", "factual_review_recorded": False,
            "insertion_approved": False, "publication_approved": False,
        }

    @staticmethod
    def write(root, relative, data):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return relative, sha256(raw).hexdigest()

    def manifest(self, path="added/manifest.json"):
        return self.write(self.review, path, {
            "schema": MANIFEST_SCHEMA, "selection_sha256": self.selection[1],
            "selected_drafts_changed": False, "subjects": {self.page_id: self.record},
        })

    def apply(self, *manifests):
        return join(self.review, self.source, self.selection, self.base, manifests)

    def test_exact_one_paragraph_preserves_held_authority(self):
        manifest = self.manifest()
        result = self.apply(manifest)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["draft_writes_performed"])
        self.assertEqual(result["manifest_sha256"], dict([manifest]))
        self.assertEqual(result["subjects"][self.page_id]["candidate"], "added/body.html")

    def test_crossed_digest_and_duplicate_subject(self):
        manifest = self.manifest()
        with self.assertRaisesRegex(ValueError, "ARTIFACT_DIGEST"):
            self.apply((manifest[0], self.selection[1]))
        duplicate = self.manifest("added/duplicate.json")
        with self.assertRaisesRegex(ValueError, "DUPLICATE_REVIEW_SUBJECT"):
            self.apply(manifest, duplicate)

    def test_page_route_scope_and_authority_are_exact(self):
        self.record["publication_approved"] = True
        with self.assertRaisesRegex(ValueError, "PROPOSAL_SCOPE_EXCEEDED"):
            self.apply(self.manifest())
        self.record["publication_approved"] = False
        self.record["route"] = "/other/"
        with self.assertRaisesRegex(ValueError, "CANDIDATE_SELECTION_MISMATCH"):
            self.apply(self.manifest())

    def test_bound_candidate_cannot_change_other_content(self):
        candidate = "<h2>Changed</h2><p>New café copy</p><p>Preserve me</p>".encode()
        self.record["candidate_sha256"] = self.write(self.review, "added/body.html", candidate)[1]
        with self.assertRaisesRegex(ValueError, "EXPECTED_ONE_EXACT_PARAGRAPH_REPLACEMENT"):
            self.apply(self.manifest())

    def test_candidate_file_is_scoped_to_manifest_folder(self):
        candidate = (self.review / "added/body.html").read_bytes()
        self.record["candidate"] = "../other.html"
        self.record["candidate_sha256"] = self.write(self.review, "other.html", candidate)[1]
        with self.assertRaisesRegex(ValueError, "REVIEW_FILE_OUTSIDE_SCOPE"):
            self.apply(self.manifest())
