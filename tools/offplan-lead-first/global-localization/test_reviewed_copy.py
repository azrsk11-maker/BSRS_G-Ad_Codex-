"""Focused coverage for the reviewed-copy projection used by native draft previews."""

import json
import unittest

from compile_native_previews import GUARD, reviewed_copy


SYNTHETIC = (
    '<div lang="fil-PH" dir="ltr">'
    '<p>Offline notice</p><p>Buyer eyebrow</p><h2>Local title</h2><p>Introduction &amp; guidance</p>'
    '<div><a href="https://example.invalid/">Excluded action</a></div>'
    '<h2>Plan</h2><p>Requirements</p><h2>Include</h2><ul><li>A</li><li>B</li><li>C</li><li>D</li></ul>'
    '<h2>Next</h2><ol><li>One</li><li>Two</li><li>Three</li></ol>'
    '<details><summary>First?</summary><p>First answer</p></details>'
    '<details><summary>Second?</summary><p>Second answer</p></details>'
    '<details><summary>Third?</summary><p>Third answer</p></details>'
    '<p>Old form notice</p><div>Inert form copy</div><p>Old privacy copy</p><details>Old measurement copy</details>'
    '</div>'
)


class ReviewedCopyTests(unittest.TestCase):
    def test_projection_keeps_only_the_reviewed_copy(self):
        data = reviewed_copy(SYNTHETIC.encode(), "fil-PH", "ltr", "Local title")
        self.assertTrue(data.startswith(GUARD))
        result = json.loads(data[len(GUARD):])
        self.assertEqual(result["title"], "Local title")
        self.assertEqual(result["skip"], "Lumaktaw sa pangunahing nilalaman")
        self.assertIn('<h1 id="hero-title">Local title</h1>', result["hero"])
        self.assertIn("Introduction &amp; guidance", result["hero"])
        self.assertIn("<ol><li>One</li><li>Two</li><li>Three</li></ol>", result["guidance"])
        self.assertEqual(result["guidance"].count("<details>"), 3)
        content = result["hero"] + result["guidance"]
        for excluded in ("<a ", "Offline notice", "Inert form copy", "Old form notice", "Old privacy copy", "Old measurement copy"):
            self.assertNotIn(excluded, content)

    def test_declines_changed_copy_structure(self):
        for altered in (
            SYNTHETIC.replace('dir="ltr"', 'dir="rtl"'),
            SYNTHETIC.replace("<h2>Local title</h2>", "<h2>Changed title</h2>"),
            SYNTHETIC.replace("<p>Requirements</p>", '<p class="unreviewed">Requirements</p>'),
            SYNTHETIC.replace("<li>D</li>", "<li><span>D</span></li>"),
            SYNTHETIC.replace("<summary>First?</summary>", "<h2>First?</h2>"),
            SYNTHETIC.replace('<div lang="fil-PH" dir="ltr">', '<div lang="fil-PH" dir="ltr">Extra root text'),
            "<!DOCTYPE div>" + SYNTHETIC,
        ):
            with self.subTest(change=altered), self.assertRaises(ValueError):
                reviewed_copy(altered.encode(), "fil-PH", "ltr", "Local title")

    def test_missing_review_language_is_refused(self):
        changed = SYNTHETIC.replace('lang="fil-PH"', 'lang="xx-PH"').encode()
        with self.assertRaises(ValueError):
            reviewed_copy(changed, "xx-PH", "ltr", "Local title")

    def test_copy_data_cannot_contain_a_second_php_opening_marker(self):
        changed = SYNTHETIC.replace("Local title", "&lt;?example").encode()
        with self.assertRaises(ValueError):
            reviewed_copy(changed, "fil-PH", "ltr", "<?example")


if __name__ == "__main__":
    unittest.main()
