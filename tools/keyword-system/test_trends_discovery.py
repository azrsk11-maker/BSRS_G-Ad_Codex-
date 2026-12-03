"""Check exact scope, originals and provider whitespace comparison."""

import unittest

from trends_discovery import han_spacing_identity, read_related_queries


SCOPE = "Synthetic buyer seed: (12/3/21 - 12/3/26, Taiwan)"
CAPTURE = f'Category: All categories\r\n"{SCOPE}"\r\n\r\nTOP\r\n新 建 案,100\r\n\r\nRISING\r\n新 建 案,Breakout\r\n'


class TrendDiscoveryTests(unittest.TestCase):
    def read(self, text=CAPTURE, *, top=1, rising=1):
        return read_related_queries(text.encode("utf-8-sig"), category="All categories", scope_line=SCOPE,
                                    top_rows=top, rising_rows=rising)

    def test_preserves_originals_and_physical_lines_across_sections(self):
        self.assertEqual(self.read(), {"新 建 案": [
            {"line": 5, "original": "新 建 案", "section": "TOP", "relative_indicator": "100"},
            {"line": 8, "original": "新 建 案", "section": "RISING", "relative_indicator": "Breakout"},
        ]})

    def test_han_spacing_comparison_keeps_other_boundaries_and_spelling(self):
        self.assertEqual(han_spacing_identity("新\u00a0建　案 AED 20"), "新建案 aed 20")
        self.assertNotEqual(han_spacing_identity("杜 拜"), han_spacing_identity("迪拜"))

    def test_rejects_changed_scope_count_duplicate_and_nonrelative_value(self):
        for invalid in (CAPTURE.replace("Taiwan", "Singapore"), CAPTURE.replace(",100", ",101"),
                        CAPTURE.replace("\r\nRISING", "\r\n新 建 案,9\r\nRISING"),
                        CAPTURE.replace("\r\n新 建 案,Breakout", "")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.read(invalid)

    def test_accepts_an_explicit_empty_section_only_in_its_place(self):
        text = CAPTURE.replace("新 建 案,Breakout\r\n", "")
        self.assertEqual(len(self.read(text, rising=0)["新 建 案"]), 1)
        with self.assertRaisesRegex(ValueError, "section counts"):
            self.read(text.replace("RISING", ""), rising=0)
