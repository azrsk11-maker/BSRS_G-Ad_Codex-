"""Synthetic owner decisions and staff journal projections for the contact bridge."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import unittest

from reviewed_staff_contacts import project_staff_contacts


def fixture_uuid(index):
    return f"00000000-0000-4000-8000-{index:012d}"


def fixture_lead(index):
    return f"BSRE-{fixture_uuid(index)}"


def journal_row(index, lead_id, **changes):
    return {
        "journal_id": fixture_uuid(index), "request_id": fixture_uuid(index + 100),
        "request_body_sha256": sha256(f"synthetic-request-{index}".encode("utf-8")).hexdigest(),
        "assignment_id": f"SYNTHETIC_ASSIGNMENT_{lead_id[-3:]}", "assignment_version": 1,
        "lead_id": lead_id, "actor_staff_id": "SYNTHETIC_STAFF",
        "recorded_at_utc": "2026-11-29T06:20:00.020Z", "occurred_at_utc": "2026-11-29T06:15:00.010Z",
        "entry_type": "CONTACT_ATTEMPT", "contact_result": "NO_ANSWER", "contact_confirmed": "",
        "source_evidence_reference": f"SYNTHETIC:CONTACT_{index}",
        "corrects_journal_id": "", "contact_channel": "phone",
        **changes,
    }


def decision(row, status="INCLUDE"):
    return {"journal_id": row["journal_id"], "status": status, "review_evidence_ref": f"SYNTHETIC:REVIEW_{row['journal_id']}"}


def reviewed_source(rows, decisions):
    return {"schema": "bsre-reviewed-staff-contacts-v1", "rows": rows, "decisions": decisions}


class ReviewedStaffContactTests(unittest.TestCase):
    def setUp(self):
        self.lead = fixture_lead(1)
        self.cases = {
            self.lead: {
                "case_key": self.lead, "accepted_event_key": "synthetic-accepted",
                "accepted_at_utc": "2026-11-29T06:10:00Z", "is_test": False,
            },
        }
        self.row = journal_row(1, self.lead)

    def test_approved_typed_rows_project_only_exact_contact_event_fields(self):
        completed = journal_row(
            2, self.lead, entry_type="CONTACT_COMPLETED", contact_result="REACHED", contact_confirmed=True,
            contact_channel="whatsapp", occurred_at_utc="2026-11-29T06:17:00Z",
        )
        legacy = journal_row(3, self.lead, contact_channel="", source_evidence_reference="")
        source = reviewed_source([self.row, completed, legacy],
                                 [decision(self.row), decision(completed), decision(legacy, "EXCLUDE")])
        events = project_staff_contacts(self.cases, source)
        self.assertEqual(events, [
            {
                "event_id": row["journal_id"], "case_key": self.lead, "stage": stage,
                "channel": row["contact_channel"], "source_kind": "authorized_ledger",
                "source_evidence_ref": row["source_evidence_reference"],
                "occurred_at_utc": row["occurred_at_utc"], "recorded_at_utc": row["recorded_at_utc"],
            }
            for row, stage in ((self.row, "human_attempt"), (completed, "conversation_verified"))
        ])

    def test_every_unique_row_requires_one_recognized_decision(self):
        approved = decision(self.row)
        other = journal_row(2, self.lead)
        for label, decisions in (
            ("missing", []), ("unknown", [approved, decision(other)]), ("duplicate", [approved, approved]),
            ("unknown state", [approved | {"status": "PENDING"}]),
            ("missing approval reference", [approved | {"review_evidence_ref": ""}]),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                project_staff_contacts(self.cases, reviewed_source([self.row], decisions))
        for other_row in (dict(self.row), other | {"request_id": self.row["request_id"]}):
            with self.assertRaises(ValueError):
                project_staff_contacts(self.cases, reviewed_source([self.row, other_row], [approved, decision(other_row)]))

    def test_legacy_or_unconfirmed_contact_cannot_be_promoted(self):
        for changes in (
            {"contact_channel": ""}, {"contact_channel": "sms"}, {"source_evidence_reference": ""},
            {"source_evidence_reference": "https://example.invalid/synthetic-reference"},
            {"source_evidence_reference": "SYNTHETIC.WRONG_FORMAT"},
            {"source_evidence_reference": "A" * 129}, {"contact_confirmed": True},
            {"entry_type": "CONTACT_COMPLETED", "contact_result": "REACHED", "contact_confirmed": False},
            {"entry_type": "CONTACT_COMPLETED", "contact_result": "NO_ANSWER", "contact_confirmed": True},
        ):
            row = self.row | changes
            with self.subTest(fields=tuple(changes)), self.assertRaises(ValueError):
                project_staff_contacts(self.cases, reviewed_source([row], [decision(row)]))

    def test_reviewed_correction_obeys_the_targets_explicit_disposition(self):
        correction = journal_row(
            2, self.lead, entry_type="CORRECTION_PROPOSAL", contact_result="", contact_channel="",
            corrects_journal_id=self.row["journal_id"],
        )
        resolution = decision(correction, "CORRECTION_RESOLVED")
        source = reviewed_source([self.row, correction], [decision(self.row, "EXCLUDE"), resolution])
        self.assertEqual(project_staff_contacts(self.cases, source), [])
        included = reviewed_source([self.row, correction], [decision(self.row), resolution])
        contact_alone = reviewed_source([self.row], [decision(self.row)])
        self.assertEqual(project_staff_contacts(self.cases, included), project_staff_contacts(self.cases, contact_alone))
        for changed in (
            reviewed_source([self.row, correction], [decision(self.row, "EXCLUDE"), decision(correction)]),
            reviewed_source([self.row, correction], [decision(self.row, "EXCLUDE")]),
            reviewed_source([correction], [resolution]),
            source | {"rows": [self.row, correction | {"assignment_id": "SYNTHETIC_OTHER_ASSIGNMENT"}]},
        ):
            with self.assertRaises(ValueError):
                project_staff_contacts(self.cases, changed)

    def test_unlinked_or_malformed_receipt_is_held_without_details(self):
        detail = "synthetic-private-detail"
        for changes in (
            {"extra_details": detail}, {"journal_id": detail}, {"request_id": detail},
            {"request_body_sha256": detail}, {"assignment_version": True}, {"lead_id": fixture_lead(2)},
        ):
            row = self.row | changes
            output, errors = StringIO(), StringIO()
            with self.subTest(fields=tuple(changes)), redirect_stdout(output), redirect_stderr(errors):
                with self.assertRaises(ValueError) as failure:
                    project_staff_contacts(self.cases, reviewed_source([row], [decision(row)]))
            self.assertEqual(output.getvalue() + errors.getvalue(), "")
            for private_value in (detail, row["lead_id"], row["source_evidence_reference"], row["journal_id"]):
                self.assertNotIn(private_value, str(failure.exception))
