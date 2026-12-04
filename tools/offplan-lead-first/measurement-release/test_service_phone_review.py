from io import BytesIO
import json
from zipfile import ZipFile
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

import prepare_service_phone_review as review


class ServicePhoneReviewTest(unittest.TestCase):
    def test_single_attribute_change_and_exact_inverse(self):
        before = b'<input name="phone" type="tel" required maxlength="35" ' + review.BEFORE + b'>'
        after = review.replace_pattern(before)
        self.assertEqual(after.replace(review.AFTER, review.BEFORE), before)
        for invalid in (b'', after, before * 2):
            with self.assertRaisesRegex(ValueError, 'one original phone pattern'):
                review.replace_pattern(invalid)

    def test_only_four_review_members_and_their_inverse(self):
        parts = {name: b'test ' + review.BEFORE for name in review.PHONES}
        parts.update({f'test/control-{i}.json': str(i).encode() for i in range(58)})
        packet = BytesIO()
        with ZipFile(packet, 'w') as archive:
            for name, body in parts.items():
                archive.writestr(review.PLUGIN_PREFIX + name, body)
        raw = packet.getvalue()
        roster = {name: review.digest(parts[name]) for name in review.PHONES}
        with patch.object(review, 'BASE_DIGEST', review.digest(raw)), patch.object(review, 'PHONES', roster):
            result = review.build_review(raw)
        receipt = json.loads(result['MANIFEST.json'])
        self.assertFalse(receipt['installable'])
        self.assertFalse(receipt['deployment_authorized'])
        self.assertEqual(len(result), 9)
        self.assertEqual(receipt['unchanged_members'], {
            name: review.digest(body) for name, body in parts.items() if name not in roster
        })
        for name in roster:
            self.assertEqual(result[f'rollback/{name}'], parts[name])
            self.assertEqual(result[f'review/{name}'], review.replace_pattern(parts[name]))

    def test_original_archive_and_generated_bytes_are_required(self):
        with self.assertRaisesRegex(ValueError, 'exact held website review archive'):
            review.build_review(b'unrelated')
        with TemporaryDirectory() as directory:
            output = Path(directory)
            files = {'MANIFEST.json': b'expected'}
            (output / 'MANIFEST.json').write_bytes(files['MANIFEST.json'])
            review.verify_review(output, files)
            (output / 'MANIFEST.json').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'does not match the exact build'):
                review.verify_review(output, files)


if __name__ == '__main__':
    unittest.main()
