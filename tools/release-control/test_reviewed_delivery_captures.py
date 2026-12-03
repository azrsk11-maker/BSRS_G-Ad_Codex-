"""Synthetic receiver, Sheet and inbox evidence for the daily delivery bridge."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import unittest

from reviewed_delivery_captures import project_delivery_captures
from reviewed_receiver_intake import project_receiver_intake
from test_reviewed_receiver_intake import classify_receipt, receipt_values, receiver_source


DOMAIN = "blackswanrealestate.ae"
MARKETING = f"marketing@{DOMAIN}"
SENDER = f"no-reply@{DOMAIN}"
AUTHENTICATION = (
    f"mx.google.com; dkim=pass header.i=@{DOMAIN} header.s=synthetic; "
    f"spf=pass smtp.mailfrom={SENDER}; dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from={DOMAIN}"
)
OBSERVED = "2026-11-29T06:06:00.112Z"


def sheet_capture(tag, receipt, **changes):
    return {
        "capture_ref": f"synthetic-sheet-capture-{tag}", "row_ref": f"synthetic-row-{tag}",
        "observed_at_utc": OBSERVED, "values": list(receipt), **changes,
    }


def inbox_capture(tag, receipt, **changes):
    lead_id, event_id, accepted_at = receipt
    return {
        "capture_ref": f"synthetic-inbox-capture-{tag}", "message_ref": f"synthetic-message-{tag}",
        "observed_at_utc": OBSERVED, "received_at_utc": "2026-11-29T06:05:00.020Z",
        "from_address": SENDER, "to_address": MARKETING, "delivered_to": MARKETING,
        "labels": ["INBOX", "UNREAD"], "authentication_results": AUTHENTICATION,
        "receipt_lines": [f"Lead ID: {lead_id}", f"Event ID: {event_id}", f"Accepted UTC: {accepted_at}"],
        **changes,
    }


def delivery_source(sheet_rows, inbox_messages):
    return {"schema": "bsre-reviewed-delivery-captures-v1", "sheet_rows": sheet_rows, "inbox_messages": inbox_messages}


class ReviewedDeliveryCaptureTests(unittest.TestCase):
    def setUp(self):
        self.receipt = receipt_values(1, "2026-11-29T06:05:00.000Z")
        self.other = receipt_values(2)
        source = receiver_source([self.receipt, self.other], [classify_receipt(self.receipt), classify_receipt(self.other, "TEST")])
        self.cases = {row["case_key"]: row for row in project_receiver_intake(source)}

    def test_projects_only_the_exact_destination_event_fields(self):
        sheet = sheet_capture("a", self.receipt)
        equivalent = [*self.receipt[:2], "2026-11-29T06:05:00Z"]
        inbox = inbox_capture("a", equivalent)
        result = project_delivery_captures(self.cases, delivery_source([sheet], [inbox]))
        self.assertEqual(result, [
            {
                "event_id": capture["capture_ref"], "case_key": self.receipt[0], "accepted_event_key": self.receipt[1],
                "destination": destination, "target_record_ref": capture[record_ref], "observed_at_utc": OBSERVED,
                "source_kind": source_kind,
            }
            for capture, destination, record_ref, source_kind in (
                (sheet, "private_lead_sheet", "row_ref", "authenticated_sheet_row"),
                (inbox, "marketing_inbox", "message_ref", "authenticated_mailbox_message"),
            )
        ])

    def test_both_destinations_require_the_same_receipt_pair_and_exact_time(self):
        wrong_event = [self.receipt[0], self.other[1], self.receipt[2]]
        wrong_time = [*self.receipt[:2], "2026-11-29T06:05:00.001Z"]
        for label, receipt in (("crossed receipt pair", wrong_event), ("one millisecond late", wrong_time)):
            for destination, source in (
                ("Sheet", delivery_source([sheet_capture("bad", receipt)], [])),
                ("inbox", delivery_source([], [inbox_capture("bad", receipt)])),
            ):
                with self.subTest(label=label, destination=destination), self.assertRaises(ValueError):
                    project_delivery_captures(self.cases, source)

    def test_inbox_requires_owned_delivery_and_aligned_google_authentication(self):
        for label, changes in (
            ("sender", {"from_address": "no-reply@example.invalid"}),
            ("to", {"to_address": "other@example.invalid"}),
            ("delivery", {"delivered_to": "other@example.invalid"}),
            ("missing inbox", {"labels": ["UNREAD"]}),
            ("spam", {"labels": ["INBOX", "SPAM"]}),
            ("trash", {"labels": ["INBOX", "TRASH"]}),
            ("auth authority", {"authentication_results": AUTHENTICATION.replace("mx.google.com;", "other.example.invalid;")}),
            ("DKIM alignment", {"authentication_results": AUTHENTICATION.replace(f"header.i=@{DOMAIN}", "header.i=@example.invalid")}),
            ("DMARC alignment", {"authentication_results": AUTHENTICATION.replace(f"header.from={DOMAIN}", f"header.from={DOMAIN}.invalid")}),
            ("DKIM failure", {"authentication_results": AUTHENTICATION.replace("dkim=pass", "dkim=fail")}),
            ("DMARC failure", {"authentication_results": AUTHENTICATION.replace("dmarc=pass", "dmarc=fail")}),
            ("received before acceptance", {"received_at_utc": "2026-11-29T06:04:59.999Z"}),
            ("received after observation", {"received_at_utc": "2026-11-29T06:06:00.113Z"}),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                project_delivery_captures(self.cases, delivery_source([], [inbox_capture("bad", self.receipt, **changes)]))

    def test_alignment_requires_unambiguous_properties_outside_annotations(self):
        dkim = f"header.i=@{DOMAIN}"
        dmarc = f"header.from={DOMAIN}"
        for label, property_text, invalid in (
            ("DKIM nested comment", dkim, f"(synthetic ({dkim} note)) header.i=@example.invalid"),
            ("DMARC nested comment", dmarc, f"(synthetic ({dmarc} note)) header.from=example.invalid"),
            ("DKIM quoted reason", dkim, f'reason="synthetic {dkim} note" header.i=@example.invalid'),
            ("DMARC quoted reason", dmarc, f'reason="synthetic {dmarc} note" header.from=example.invalid'),
            ("prefixed identity", dkim, f"x-{dkim}"),
            ("duplicate DKIM identity", dkim, f"{dkim} header.i=@example.invalid"),
            ("duplicate DMARC domain", dmarc, f"{dmarc} {dmarc}"),
        ):
            authentication = AUTHENTICATION.replace(property_text, invalid)
            source = delivery_source([], [inbox_capture("bad", self.receipt, authentication_results=authentication)])
            with self.subTest(label=label), self.assertRaises(ValueError):
                project_delivery_captures(self.cases, source)

        authentication = AUTHENTICATION.replace(dkim, f"(synthetic (header.i=@example.invalid; note)) {dkim}")
        authentication = authentication.replace(dmarc, f'reason="synthetic; header.from=example.invalid note" {dmarc}')
        source = delivery_source([], [inbox_capture("good", self.receipt, authentication_results=authentication)])
        self.assertEqual(len(project_delivery_captures(self.cases, source)), 1)

    def test_overbroad_capture_holds_without_disclosing_receipt_or_message_data(self):
        detail = "synthetic-private-message"
        valid = inbox_capture("private", self.receipt)
        for label, source in (
            ("extra sheet column", delivery_source([sheet_capture("bad", [*self.receipt, detail])], [])),
            ("full inbox body", delivery_source([], [valid | {"body": detail}])),
            ("extra receipt line", delivery_source([], [valid | {"receipt_lines": [*valid["receipt_lines"], detail]}])),
            ("wrong receipt line order", delivery_source([], [valid | {"receipt_lines": valid["receipt_lines"][::-1]}])),
        ):
            with self.subTest(label=label):
                output, errors = StringIO(), StringIO()
                with redirect_stdout(output), redirect_stderr(errors), self.assertRaises(ValueError) as failure:
                    project_delivery_captures(self.cases, source)
                self.assertEqual(output.getvalue() + errors.getvalue(), "")
                for private_value in (detail, *self.receipt[:2], valid["message_ref"], AUTHENTICATION):
                    self.assertNotIn(private_value, str(failure.exception))
