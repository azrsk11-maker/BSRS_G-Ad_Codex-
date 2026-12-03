"""Exercise the contact-only rewrite without sending links or form data."""

from unittest import TestCase

from compose_taiwan_contact_review import (
    BUYER_WORDING, CANONICAL_INTAKE, LABELS, TAIWAN_REFERENCE, compose, rewrite_buyer_wording, rewrite_template,
)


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

    def test_buyer_wording_changes_display_text_and_keeps_the_form_contract(self):
        contact = rewrite_template(sample())
        form = (
            '<a class="hero-link" href="#enquiry">洽詢預售物業購買需求</a>'
            '<p class="form-kicker">杜拜預售物業購屋諮詢</p>'
            '<label for="property_type">物業類型 *</label>'
            '<select id="property_type" name="property_type" required><option value="Apartment">公寓</option></select>'
            '<label><input name="contact_consent" type="checkbox" required>同意本次聯絡</label>'
            '<label><input name="marketing_consent" type="checkbox">同意接收物業消息</label>'
            '<button type="submit" disabled>洽詢預售物業購買需求<span aria-hidden="true">→</span></button>'
        ).encode()
        result = rewrite_buyer_wording(contact + form)
        self.assertIn('href="#enquiry">洽詢杜拜預售屋</a>'.encode(), result)
        self.assertIn('class="form-kicker">杜拜預售屋諮詢</p>'.encode(), result)
        self.assertIn('<label for="property_type">物件類型 *</label>'.encode(), result)
        self.assertIn('disabled>洽詢杜拜預售屋<span'.encode(), result)
        for old, new, count in BUYER_WORDING:
            self.assertEqual(result.count(new.encode()), count)
            result = result.replace(new.encode(), old.encode())
        self.assertEqual(result, contact + form)

    def test_buyer_wording_holds_a_missing_or_duplicate_copy_slot(self):
        text = "\n".join(old for old, _, count in BUYER_WORDING for _ in range(count))
        for changed in (text.replace(BUYER_WORDING[0][0], "", 1), text + "\n" + BUYER_WORDING[1][0]):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "buyer wording differs"):
                rewrite_buyer_wording(changed.encode())
