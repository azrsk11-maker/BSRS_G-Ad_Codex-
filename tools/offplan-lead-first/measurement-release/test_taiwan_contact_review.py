"""Exercise the contact-only rewrite without sending links or form data."""

from unittest import TestCase

from compose_taiwan_contact_review import CANONICAL_INTAKE, LABELS, TAIWAN_REFERENCE, compose, rewrite_template


def sample():
    return "\n".join([*LABELS, CANONICAL_INTAKE, '<a href="/enquire/off-plan/">fallback</a>', *[
        f'<a href="https://wa.me/10000000000?text=copy-{n}%20%2Fenquire%2Foff-plan%2F">contact</a>'
        for n in (1, 2)
    ]]).encode()


class TaiwanContactReviewTests(TestCase):
    def test_keeps_whatsapp_recipient_and_canonical_intake_while_referencing_taiwan(self):
        result = rewrite_template(sample()).decode()
        self.assertIn(CANONICAL_INTAKE, result)
        self.assertIn('<a href="/enquire/off-plan/">fallback</a>', result)
        self.assertEqual(result.count(TAIWAN_REFERENCE), 2)
        for n in (1, 2):
            self.assertIn(f'https://wa.me/10000000000?text=copy-{n}%20{TAIWAN_REFERENCE}"', result)
        self.assertIn('lang="zh-Hant-TW"', result)
        self.assertIn("致電 Black Swan Real Estate", result)

    def test_holds_unexpected_control_or_contact_scope(self):
        with self.assertRaisesRegex(ValueError, "control label"):
            rewrite_template(sample() + b"\nSkip to content")
        with self.assertRaisesRegex(ValueError, "two Taiwan WhatsApp"):
            rewrite_template(sample().replace(b"copy-2%20%2Fenquire%2Foff-plan%2F", b"other-route"))
        with self.assertRaisesRegex(ValueError, "Canonical intake binding"):
            rewrite_template(sample().replace(CANONICAL_INTAKE.encode(), b'data-landing-path="/other/"'))

    def test_unreviewed_archive_is_rejected_before_rewrite(self):
        with self.assertRaisesRegex(ValueError, "exact 0.2.35 forward or 0.2.36"):
            compose(b"not an approved archive")
