"""Synthetic receipt values and owner classifications for the receiver bridge."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import unittest

from reviewed_receiver_intake import project_receiver_intake
from test_reviewed_staff_contacts import fixture_lead, fixture_uuid


def receipt_values(index, accepted_at="2026-11-29T06:05:00.010Z"):
    return [fixture_lead(index), f"evt_{fixture_uuid(index + 100)}", accepted_at]


def classify_receipt(row, status="GENUINE"):
    return {"lead_id": row[0], "event_id": row[1], "status": status, "review_evidence_ref": f"SYNTHETIC:REVIEW_{row[0]}"}


def receiver_source(rows, classifications):
    return {"schema": "bsre-reviewed-receiver-intake-v1",
            "values": [["lead_id", "event_id", "accepted_at_utc"], *rows], "classifications": classifications}


class ReviewedReceiverIntakeTests(unittest.TestCase):
    def setUp(self):
        self.first = receipt_values(1)
        self.second = receipt_values(2, "2026-11-29T06:05:00Z")
        self.genuine = classify_receipt(self.first)
        self.test_classification = classify_receipt(self.second, "TEST")

    def test_exact_headers_and_reviewed_pairs_project_only_intake_fields(self):
        source = receiver_source([self.first, self.second], [self.test_classification, self.genuine])
        self.assertEqual(project_receiver_intake(source), [
            {"case_key": row[0], "accepted_event_key": row[1], "accepted_at_utc": row[2], "is_test": is_test}
            for row, is_test in ((self.first, False), (self.second, True))
        ])
        self.assertEqual(project_receiver_intake(receiver_source([], [])), [])

    def test_requires_exactly_one_explicit_classification_for_each_pair(self):
        third = receipt_values(3)
        test_classification = self.test_classification
        for label, classifications in (
            ("missing", [self.genuine]),
            ("extra", [self.genuine, test_classification, classify_receipt(third)]),
            ("duplicate", [self.genuine, self.genuine]),
            ("unsupported", [self.genuine, test_classification | {"status": "UNREVIEWED"}]),
            ("missing evidence", [self.genuine, test_classification | {"review_evidence_ref": ""}]),
            ("crossed pairs", [self.genuine | {"event_id": self.second[1]},
                               test_classification | {"event_id": self.first[1]}]),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                project_receiver_intake(receiver_source([self.first, self.second], classifications))

    def test_rejects_duplicate_physical_rows_and_reused_lead_or_event(self):
        for label, other in (
            ("exact repeat", list(self.first)),
            ("same lead", [self.first[0], self.second[1], self.second[2]]),
            ("same event", [self.second[0], self.first[1], self.second[2]]),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                project_receiver_intake(receiver_source([self.first, other], [self.genuine, classify_receipt(other)]))

    def test_holds_malformed_or_overbroad_values_without_disclosing_input(self):
        detail = "synthetic-private-value"
        source = receiver_source([self.first], [self.genuine])
        header = source["values"][0]
        for label, changes in (
            ("missing header", {"values": [self.first]}),
            ("wrong header order", {"values": [[header[1], header[0], header[2]], self.first]}),
            ("extra column", {"values": [header, [*self.first, detail]]}),
            ("extra classification field", {"classifications": [self.genuine | {"details": detail}]}),
            ("wrong precision", {"values": [header, [*self.first[:2], "2026-11-29T06:05:00.0100Z"]]}),
            ("invalid time", {"values": [header, [*self.first[:2], detail]]}),
            ("malformed lead", {"values": [header, [f" {self.first[0]}", *self.first[1:]]]}),
        ):
            with self.subTest(label=label):
                output, errors = StringIO(), StringIO()
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaisesRegex(ValueError, "^REVIEWED_RECEIVER_INTAKE_INVALID$"):
                        project_receiver_intake(source | changes)
                self.assertEqual(output.getvalue() + errors.getvalue(), "")
