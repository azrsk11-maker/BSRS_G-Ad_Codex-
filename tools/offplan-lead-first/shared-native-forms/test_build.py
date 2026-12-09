"""Contract checks against an explicit private native capture; no provider calls."""
import importlib.util
import json
import os
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('native_forms_build',Path(__file__).with_name('build.py'))
build=importlib.util.module_from_spec(spec);spec.loader.exec_module(build)

class NativeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=json.loads(Path(os.environ['BSRE_NATIVE_CAPTURE']).read_text(encoding='utf-8'))['pages']
    def test_both_originals_preserve_inline_fields(self):
        for row in self.rows:
            result=build.template(row['body']).decode()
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

if __name__=='__main__':unittest.main()
