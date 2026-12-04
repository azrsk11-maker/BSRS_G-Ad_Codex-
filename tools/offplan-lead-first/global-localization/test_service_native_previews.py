from unittest import TestCase

from compile_service_native_previews import FormMarkup, preview_html, reviewed_form


class NativeServicePreviewTests(TestCase):
    def test_localized_placeholder_preserves_native_control_attributes(self):
        native = '<input id="name" name="name" type="text" required maxlength="200" placeholder="Name">'
        expected = FormMarkup(preview=False).validate(native)
        translated = native.replace('placeholder="Name"', 'placeholder="Nom"')
        source = ('<div class="form-card" id="enquiry" lang="fr-FR"><div><fieldset disabled>'
                  f'{translated}<noscript><p>Fallback</p></noscript></fieldset></div></div>')
        result = reviewed_form(source, "fr-FR", expected)
        self.assertIn('placeholder="Nom"', result)
        self.assertNotIn("<noscript>", result)
        with self.assertRaisesRegex(ValueError, "differ from the exact native form"):
            reviewed_form(source.replace('maxlength="200"', 'maxlength="201"'), "fr-FR", expected)

    def test_preview_rejects_active_markup_and_unprotected_controls(self):
        for markup, message in [
            ('<fieldset disabled><input onclick="alert(1)"></fieldset>', "active form markup"),
            ('<fieldset><input></fieldset>', "within the disabled fieldset"),
            ('<fieldset disabled><button>Send</button></fieldset>', "button must be disabled"),
        ]:
            with self.subTest(markup=markup), self.assertRaisesRegex(ValueError, message):
                FormMarkup(preview=True).validate(markup)

    def test_native_layout_keeps_rtl_locale_and_escapes_reviewed_text(self):
        body = (
            '<div lang="ar-AE" dir="rtl"><p>Preview</p><p>Guide</p><h2>Buy &amp; review</h2>'
            '<p>Enquiry</p><div>Old action</div><h2>Steps</h2>'
            '<ul><li>A</li><li>B</li><li>C</li><li>D</li></ul>'
            '<div>Old form</div><p>Notice</p><details></details></div>'
        ).encode()
        result, direction = preview_html(body, "Buy & review", "ar-AE",
                                         "<fieldset disabled></fieldset>", ".hero{display:grid}")
        self.assertEqual(direction, "rtl")
        for marker in (b'<html lang="ar-AE" dir="rtl">', b'<h1 id="hero-title">Buy &amp; review</h1>',
                       b'<fieldset disabled>', b'href="#main"', b'href="#enquiry"'):
            self.assertIn(marker, result)
        self.assertNotIn(b"Old form", result)
        self.assertNotIn(b"<script", result)
