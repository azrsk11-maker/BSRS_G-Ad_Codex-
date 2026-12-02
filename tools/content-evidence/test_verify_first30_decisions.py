import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from verify_first30_decisions import FIELDS, PACKET_SCHEMA, review_decisions


class ReviewDecisionIntakeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.packet = self.root / "review.zip"
        self.decisions = self.root / "decisions.csv"
        self.page_id = "BSRE-PAGE-FIXTURE-001"
        self.body = b"<p>Synthetic editor fixture.</p>"
        self.body_pin = self.digest(self.body)
        self.route = "/fixtures/review/"
        self.write_packet()
        self.row = dict.fromkeys(FIELDS, "")
        self.row.update(page_id=self.page_id, route=self.route, exact_body_sha256=self.body_pin)

    @staticmethod
    def digest(raw):
        return sha256(raw).hexdigest()

    def write_packet(self, body=None):
        path = f"drafts/{self.page_id}.contact-review.wordpress.html"
        inventory = {"schema": PACKET_SCHEMA, "publication_authorized": False,
                     "variants": {self.page_id: {"path": path, "route": self.route, "sha256": self.body_pin}},
                     "holds": {f"BSRE-PAGE-FIXTURE-{n:03}": "HOLD" for n in range(2, 31)},
                     "members": {path: self.body_pin}}
        with ZipFile(self.packet, "w") as archive:
            archive.writestr(path, self.body if body is None else body)
            archive.writestr("INVENTORY.json", json.dumps(inventory))
        self.packet_pin = self.digest(self.packet.read_bytes())

    def inputs(self, rows, *, bom=False):
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        raw = buffer.getvalue().encode("utf-8-sig" if bom else "utf-8")
        self.decisions.write_bytes(raw)
        return self.digest(raw)

    def evaluate(self, pin):
        return review_decisions(self.packet, self.packet_pin, self.decisions, pin, "2026-12-02")

    def set_fact(self, decision="Approve"):
        self.row.update(factual_decision=decision, factual_reviewer="Synthetic reviewer", fact_reviewed_at_dubai="2026-12-02",
                        evidence_references_and_dates="Synthetic evidence 2026-12-01",
                        update_owner="Synthetic update owner", refresh_trigger="Synthetic change")

    def test_blank_and_omitted_rows_remain_pending(self):
        for rows in ([], [self.row]):
            result = self.evaluate(self.inputs(rows))
            self.assertEqual(result["provided_rows"], len(rows))
            self.assertEqual(result["page_states"][self.page_id], {"factual": "PENDING", "private_insertion": "PENDING"})
            self.assertEqual(result["rows_with_both_approve_entries"], 0)

    def test_independent_entries_from_bom_crlf_sheet_never_authorize_writes(self):
        self.set_fact()
        self.row.update(private_insertion_decision="APPROVE", insertion_decision_by="Synthetic owner",
                        insertion_decided_at_dubai="2026-12-02")
        result = self.evaluate(self.inputs([self.row], bom=True))
        self.assertEqual(result["rows_with_both_approve_entries"], 1)
        for gate in ("reviewer_identity_verified", "cms_import_authorized", "publication_authorized",
                     "ads_changes_authorized"):
            self.assertFalse(result[gate])
        self.assertNotIn("Synthetic owner", json.dumps(result))
        self.assertNotIn("Synthetic evidence", json.dumps(result))

    def test_correction_requires_reason_and_stays_out_of_approve_count(self):
        self.set_fact("Correct")
        result = self.evaluate(self.inputs([self.row]))
        self.assertEqual(result["page_states"][self.page_id]["factual"], "INCOMPLETE")
        self.row["correction_or_hold_reason"] = "Synthetic correction"
        result = self.evaluate(self.inputs([self.row]))
        self.assertEqual(result["page_states"][self.page_id]["factual"], "CORRECT")
        self.assertEqual(result["rows_with_both_approve_entries"], 0)

    def test_route_hash_and_duplicate_bindings_fail_closed(self):
        for value in ({**self.row, "route": "/fixtures/other/"},
                      {**self.row, "exact_body_sha256": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "DECISION_SCOPE_OR_DRAFT_CHANGED"):
                self.evaluate(self.inputs([value]))
        for rows in ([self.row, dict(self.row)], [{**self.row, "page_id": "BSRE-PAGE-FIXTURE-002"}]):
            with self.assertRaisesRegex(ValueError, "UNKNOWN_OR_REPEATED_PAGE"):
                self.evaluate(self.inputs(rows))

    def test_future_or_noncanonical_review_dates_fail_closed(self):
        self.set_fact()
        for stamp in ("2026-12-03", "20261202"):
            self.row["fact_reviewed_at_dubai"] = stamp
            with self.assertRaises(ValueError):
                self.evaluate(self.inputs([self.row]))

    def test_member_and_decisions_need_independent_exact_hashes(self):
        self.write_packet(body=b"<p>Changed synthetic bytes</p>")
        with self.assertRaisesRegex(ValueError, "PACKET_MEMBER_HASH_CHANGED"):
            self.evaluate(self.inputs([self.row]))
        self.write_packet()
        approved = self.inputs([self.row])
        self.row["factual_decision"] = "Hold"
        self.inputs([self.row])
        with self.assertRaisesRegex(ValueError, "ARTIFACT_DIGEST_OR_SIZE_MISMATCH"):
            self.evaluate(approved)
