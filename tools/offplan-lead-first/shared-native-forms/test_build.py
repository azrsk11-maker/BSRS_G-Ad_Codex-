"""Contract checks against an explicit private native capture; no provider calls."""
import importlib.util
import json
import os
from pathlib import Path
import unittest
from html.parser import HTMLParser
from german import translate_body

spec=importlib.util.spec_from_file_location('native_forms_build',Path(__file__).with_name('build.py'))
build=importlib.util.module_from_spec(spec);spec.loader.exec_module(build)

class NativeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=json.loads(Path(os.environ['BSRE_NATIVE_CAPTURE']).read_text(encoding='utf-8'))['pages']
    def test_both_originals_preserve_inline_fields(self):
        for row in self.rows:
            result=build.template(row['body'],locale=row['locale']).decode()
            self.assertEqual(result.count('<form '),1)
            self.assertEqual(result.count('href="#enquiry"'),2)
            self.assertIn('type="submit" disabled',result)
            self.assertNotIn('id="bsl-preview-notice"',result)
    def test_missing_required_consent_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'choices changed'):
            build.template(self.rows[0]['body'].replace('name="contact_consent" type="checkbox" required=""','name="contact_consent" type="checkbox"'))
    def test_prefilled_marketing_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'prefilled'):
            build.template(self.rows[0]['body'].replace('name="marketing_consent" type="checkbox"','name="marketing_consent" type="checkbox" checked'))
    def test_active_script_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'active source'):
            build.template(self.rows[0]['body']+'<script>alert(1)</script>')
    def test_external_field_destination_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'external destination'):
            build.template(self.rows[0]['body'].replace('https://blackswanrealestate.ae/property-enquiry-privacy-notice/','https://example.invalid/'))
    def test_german_display_preserves_every_internal_field_option_and_consent(self):
        class Controls(HTMLParser):
            def __init__(self): super().__init__();self.controls=[]
            def handle_starttag(self,tag,attrs):
                if tag in ('input','select','textarea','option'):
                    self.controls.append((tag,[(k,v) for k,v in attrs if k!='placeholder']))
        body=next(r['body'] for r in self.rows if r['locale']=='de')
        original,translated=Controls(),Controls();original.feed(body);translated.feed(translate_body(body))
        self.assertEqual(original.controls,translated.controls)
        result=build.template(body,locale='de').decode()
        for text in ('Vollständiger Name','Wohnsitzland','Bitte auswählen','Anfrage senden','Ich bitte Black Swan Real Estate','lang="de"'):
            self.assertIn(text,result)
        for text in ('Full name','Please select','Submit enquiry','Das englische Anfrageformular','Formular ist auf Englisch'):
            self.assertNotIn(text,result)
        self.assertIn('<option value="Apartment">Wohnung</option>',result)
        self.assertIn('Datenschutzhinweise (auf Englisch)',result)
    def test_german_translation_is_idempotent_and_other_languages_are_rejected(self):
        body=next(r['body'] for r in self.rows if r['locale']=='de')
        translated=translate_body(body)
        self.assertEqual(translate_body(translated),translated)
        with self.assertRaisesRegex(ValueError,'Unsupported form language'):
            build.template(body,locale='unreviewed')

if __name__=='__main__':unittest.main()
