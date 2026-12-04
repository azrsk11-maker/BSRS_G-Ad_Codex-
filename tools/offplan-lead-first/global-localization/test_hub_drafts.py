from unittest import TestCase

from compile_hub_drafts import NAVIGATION, editorial_copy


def hub(locale="en-AE", direction="ltr"):
    links = "".join(
        f'<li><a href="../{"" if service == "off-plan" else service + "/"}{locale}.html">{service}</a></li>'
        for service in NAVIGATION
    )
    return (f'<html lang="{locale}" dir="{direction}"><body><main>'
            f'<h1>Buy &amp; rent</h1><p>Choose a service.</p><ul>{links}</ul></main></body></html>')


class HubDraftTests(TestCase):
    def test_preserves_text_and_direction_with_inert_navigation(self):
        title, body = editorial_copy(hub("ar-AE", "rtl"), "ar-AE")
        self.assertEqual(title, "Buy & rent")
        self.assertIn(b'<div lang="ar-AE" dir="rtl"><h2>Buy &amp; rent</h2>', body)
        self.assertEqual(body.count(b"<li><span>"), 5)
        self.assertNotIn(b"<a ", body)
        self.assertNotIn(b".html", body)

    def test_rejects_cross_locale_or_swapped_role(self):
        for replaced in ("/ar-AE.html", "../sell/en-AE.html"):
            source = hub().replace("../resale/en-AE.html", replaced)
            with self.subTest(replaced=replaced), self.assertRaisesRegex(ValueError, "same-locale target for resale"):
                editorial_copy(source, "en-AE")

    def test_rejects_duplicate_element_or_active_nested_copy(self):
        source = hub().replace(">resale</a>", '><button type="button">resale</button></a>')
        with self.assertRaisesRegex(ValueError, "same-locale target for resale"):
            editorial_copy(source, "en-AE")
        source = hub().replace("</main>", "</main><main></main>")
        with self.assertRaisesRegex(ValueError, "one plain hub main"):
            editorial_copy(source, "en-AE")
