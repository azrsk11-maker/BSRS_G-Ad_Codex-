from unittest import TestCase

from compile_native_drafts import EditorPreview
from compile_service_drafts import ServicePreview


DOCUMENT = '<html lang="fr-FR" dir="ltr"><head><title>Revente</title></head><body><main>{}</main></body></html>'


class ServiceDraftTests(TestCase):
    def test_form_contract_is_read_without_preserving_submittable_markup(self):
        preview = ServicePreview("resale")
        preview.feed(DOCUMENT.format(
            '<fieldset disabled><label for="type">Type</label><select id="type" name="property_type" required>'
            '<option value="">Choisir</option><option value="Apartment">Appartement</option></select>'
            '<input name="contact_consent" type="checkbox" required><button disabled>Envoyer</button></fieldset>'
            '<a href="https://blackswanrealestate.ae/enquire/resale/">En savoir plus</a>'
        ))
        preview.close()
        title, editor = preview.render("fr-FR", "ltr")
        self.assertEqual(title, "Revente")
        self.assertEqual(preview.fields, [("select", "property_type", True), ("input", "contact_consent", True)])
        self.assertEqual(preview.options, {"property_type": ["", "Apartment"]})
        for active in (b"<button", b"<input", b"<select", b"<a ", b"href=", b"required"):
            self.assertNotIn(active, editor)
        self.assertIn("<li>Appartement</li>".encode(), editor)

    def test_undelimited_option_value_and_active_elements_are_refused(self):
        with self.assertRaisesRegex(ValueError, "Unbound field choice"):
            ServicePreview("resale").feed(DOCUMENT.format(
                '<select name="property_type"><option>Appartement</option></select>'
            ))
        with self.assertRaisesRegex(ValueError, "Unexpected element"):
            ServicePreview("resale").feed(DOCUMENT.format('<iframe src="https://example.com"></iframe>'))

    def test_offplan_projection_retains_only_its_original_canonical_link(self):
        preview = EditorPreview("off-plan")
        preview.feed(DOCUMENT.format(
            '<a href="https://blackswanrealestate.ae/enquire/off-plan/">En savoir plus</a>'
            '<a href="tel:+971111111111">Appeler</a>'
        ))
        preview.close()
        _, editor = preview.render("fr-FR", "ltr")
        self.assertEqual(editor.count(b"<a href="), 1)
        self.assertIn(b'https://blackswanrealestate.ae/enquire/off-plan/', editor)
        self.assertNotIn(b"tel:", editor)
