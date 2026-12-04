import hashlib
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from assemble_wordpress_review_kit import NOTICE_DRAFT_PINS
from localized_privacy_evidence import (
    DISCLOSURE_ID, LOCALIZED_PRIVACY_ROUTES, SITE, TITLE_ID, WORDPRESS_BLOCK_END, WORDPRESS_BLOCK_START,
    verify_localized_privacy,
)
from normalize_hosted_offplan_markup import CANONICAL_FORM_PATH


DE = "/off-plan-dubai-de-de/"
FR = "/off-plan-dubai-fr-fr/"
TW = "/off-plan-dubai-zh-hant-tw/"
PREVIEW_SCRIPT = Path(__file__).with_name("privacy-addendum") / "preview_localized_notices.py"


@lru_cache(maxsize=1)
def reviewed_blocks():
    with TemporaryDirectory() as out:
        subprocess.run([sys.executable, "-B", str(PREVIEW_SCRIPT), "--out", out], check=True, capture_output=True)
        return {locale: (Path(out) / f"PROPERTY-ENQUIRY-NOTICE.{locale}.draft.html").read_bytes().decode("utf-8")
                for locale in NOTICE_DRAFT_PINS}


def response(url, html):
    return dict(final_url=url, http_status=200, redirect_count=0, body_html=html)


def localized_privacy_fixture(route_path, form_page_id=51, notice_page_id=151):
    route = LOCALIZED_PRIVACY_ROUTES[route_path]
    raw = reviewed_blocks()[route.locale]
    article = raw.removeprefix(WORDPRESS_BLOCK_START).removesuffix(WORDPRESS_BLOCK_END)
    landing_url = SITE + route_path
    url = SITE + "/" + route.slug + "/"
    approval = {
        "page_id": form_page_id, "notice_page_id": notice_page_id, "locale": route.locale, "privacy_url": url,
        "notice_block_sha256": NOTICE_DRAFT_PINS[route.locale], "notice_variant": route.variant,
    }
    form = response(landing_url, (
        f'<!doctype html><html lang="{route.locale}"><head><link rel="canonical" href="{landing_url}">'
        f'</head><body><form data-bsre-form data-role="off_plan" data-landing-path="{CANONICAL_FORM_PATH}">'
        f'<p class="purpose">Read <a hreflang="{route.locale}" href="{url}">the privacy notice</a>.</p>'
        '</form></body></html>'
    ))
    notice = response(url, f'<!doctype html><html lang="en-US"><body><main>{article}</main></body></html>')
    native = {
        "page_id": notice_page_id, "post_type": "page", "post_status": "publish", "post_parent": 0,
        "post_password": "", "post_name": route.slug, "page_template": "", "page_uri": route.slug,
        "permalink": url, "post_content": raw,
    }
    return approval, form, notice, native


class LocalizedPrivacyEvidenceTest(unittest.TestCase):
    def test_hindi_draft_preserves_existing_release_scope_and_block_bytes(self):
        with TemporaryDirectory() as out:
            subprocess.run([sys.executable, "-B", str(PREVIEW_SCRIPT), "--include-hindi-draft", "--out", out],
                           check=True, capture_output=True)
            drafts = {path.name.removeprefix("PROPERTY-ENQUIRY-NOTICE.").removesuffix(".draft.html"):
                      path.read_bytes().decode("utf-8") for path in Path(out).glob("*.draft.html")}
        hindi = drafts.pop("hi-IN")
        self.assertEqual(drafts, reviewed_blocks())
        self.assertNotIn("hi-IN", NOTICE_DRAFT_PINS)
        self.assertNotIn("/off-plan-dubai-hi-in/", LOCALIZED_PRIVACY_ROUTES)
        self.assertTrue(hindi.startswith(WORDPRESS_BLOCK_START) and hindi.endswith(WORDPRESS_BLOCK_END))
        article = ElementTree.fromstring(hindi.removeprefix(WORDPRESS_BLOCK_START).removesuffix(WORDPRESS_BLOCK_END))
        self.assertEqual(article.attrib["lang"], "hi-IN")
        self.assertEqual(article[11].tag, "section")
        self.assertEqual(article[11][0].attrib["id"], DISCLOSURE_ID)
        self.assertEqual(article[12].tag, "h2")
        self.assertEqual([link.attrib["href"] for link in article.iter("a")],
                         ["mailto:marketing@blackswanrealestate.ae"] * 3)

    def test_arabic_draft_is_opt_in_rtl_and_outside_the_release_inventory(self):
        with TemporaryDirectory() as out:
            subprocess.run([sys.executable, "-B", str(PREVIEW_SCRIPT), "--include-arabic-draft", "--out", out],
                           check=True, capture_output=True)
            drafts = {path.name.removeprefix("PROPERTY-ENQUIRY-NOTICE.").removesuffix(".draft.html"):
                      path.read_bytes().decode("utf-8") for path in Path(out).glob("*.draft.html")}
        arabic = drafts.pop("ar-AE")
        self.assertEqual(drafts, reviewed_blocks())
        self.assertNotIn("ar-AE", NOTICE_DRAFT_PINS)
        self.assertNotIn("/off-plan-dubai-ar-ae/", LOCALIZED_PRIVACY_ROUTES)
        self.assertTrue(arabic.startswith(WORDPRESS_BLOCK_START) and arabic.endswith(WORDPRESS_BLOCK_END))
        article = ElementTree.fromstring(arabic.removeprefix(WORDPRESS_BLOCK_START).removesuffix(WORDPRESS_BLOCK_END))
        self.assertEqual((article.attrib["lang"], article.attrib["dir"]), ("ar-AE", "rtl"))
        self.assertEqual(article[11].tag, "section")
        self.assertEqual((article[11].attrib["lang"], article[11].attrib["dir"]), ("ar-AE", "rtl"))
        self.assertEqual(article[11][0].attrib["id"], DISCLOSURE_ID)
        self.assertEqual(article[12].tag, "h2")
        self.assertEqual([link.attrib["href"] for link in article.iter("a")],
                         ["mailto:marketing@blackswanrealestate.ae"] * 3)
        self.assertEqual([link.attrib["dir"] for link in article.iter("a")], ["ltr"] * 3)

    def test_actual_reviewed_blocks_and_public_articles_for_all_three_routes(self):
        for path, link_count in ((DE, 1), (FR, 0), (TW, 0)):
            with self.subTest(path=path):
                approval, form, notice, native = localized_privacy_fixture(path)
                self.assertEqual(notice["body_html"].count("https://business.safety.google/privacy/"), link_count)
                verify_localized_privacy(path, approval, form, notice, native)

    def test_intake_only_cannot_be_approved_as_legacy_or_ads_disclosure(self):
        for path in (FR, TW):
            approval, form, notice, native = localized_privacy_fixture(path)
            for altered in (dict(approval, notice_variant="ADS_ONLY"),
                            dict(approval, fragment_locale=approval["locale"])):
                with self.subTest(path=path, altered=altered):
                    with self.assertRaisesRegex(ValueError, "disclosure variant"):
                        verify_localized_privacy(path, altered, form, notice, native)

    def test_unreviewed_bytes_cannot_be_self_pinned(self):
        approval, form, notice, native = localized_privacy_fixture(DE)
        raw = native["post_content"].replace("19. Oktober", "20. Oktober")
        self.assertNotEqual(raw, native["post_content"])
        modified_native = dict(native, post_content=raw)
        modified_notice = dict(notice, body_html=notice["body_html"].replace("19. Oktober", "20. Oktober"))
        with self.assertRaisesRegex(ValueError, "pinned localized review"):
            verify_localized_privacy(DE, approval, form, modified_notice, modified_native)
        altered_approval = dict(approval, notice_block_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest())
        with self.assertRaisesRegex(ValueError, "disclosure variant"):
            verify_localized_privacy(DE, altered_approval, form, modified_notice, modified_native)

    def test_wrong_route_or_native_page_identity_fails_closed(self):
        approval, form, notice, native = localized_privacy_fixture(DE)
        with self.assertRaisesRegex(ValueError, "No pinned localized privacy"):
            verify_localized_privacy("/off-plan-dubai-en-de/", approval, form, notice, native)
        for field, value in (
            ("page_id", 152), ("post_type", "post"), ("post_status", "draft"), ("post_parent", False),
            ("post_parent", 1), ("post_name", "unrelated"), ("post_password", "secret"),
            ("page_template", "alternate.php"), ("page_uri", "child/unrelated"),
            ("permalink", SITE + "/elsewhere/"),
        ):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "published native privacy page"):
                    verify_localized_privacy(DE, approval, form, notice, dict(native, **{field: value}))

    def test_form_requires_exactly_one_active_purpose_link_with_correct_language(self):
        approval, form, notice, native = localized_privacy_fixture(FR)
        body = form["body_html"]
        for altered in (
            body.replace(' hreflang="fr-FR"', ""),
            body.replace('hreflang="fr-FR"', 'hreflang="en"'),
            body.replace('href="' + approval["privacy_url"] + '"', 'href="' + SITE + '/elsewhere/"'),
            body.replace("</p>", "<span><a href='/elsewhere/'>Other</a></span></p>"),
            body.replace("</form>", '<p class="purpose">Other wording.</p></form>'),
            body.replace("<body>", "<body><template>").replace("</body>", "</template></body>"),
        ):
            with self.subTest(altered=altered):
                with self.assertRaisesRegex(ValueError, "localized privacy link"):
                    verify_localized_privacy(FR, approval, dict(form, body_html=altered), notice, native)

    def test_public_article_preserves_complete_exact_visible_copy_and_unique_identifiers(self):
        approval, form, notice, native = localized_privacy_fixture(DE)
        body = notice["body_html"]
        for altered in (
            body.replace("<main>", "<main hidden>"),
            body.replace("<main>", "<main><dialog>").replace("</main>", "</dialog></main>"),
            body.replace("<main>", "<main><plaintext>"),
            body.replace("<main>", "<main><template>").replace("</main>", "</template></main>"),
            body.replace("</main>", f'<h1 id="{TITLE_ID}">Duplicate</h1></main>'),
            body.replace("</main>", f'<h2 hidden id="{DISCLOSURE_ID}" id="other">Duplicate</h2></main>'),
            body.replace("</main>", '<article class="bsre-enquiry-privacy" class="other"></article></main>'),
            body.replace("19. Oktober", "20. Oktober"),
            body.replace("https://business.safety.google/privacy/", "https://google.com/privacy/"),
        ):
            with self.subTest(altered=altered[:120]):
                with self.assertRaisesRegex(ValueError, "public localized privacy article"):
                    verify_localized_privacy(DE, approval, form, dict(notice, body_html=altered), native)

    def test_form_and_notice_readback_require_direct_success(self):
        approval, form, notice, native = localized_privacy_fixture(TW)
        with self.assertRaisesRegex(ValueError, "exact, direct public HTML"):
            verify_localized_privacy(TW, approval, dict(form, redirect_count=1), notice, native)
        with self.assertRaisesRegex(ValueError, "exact, direct public HTML"):
            verify_localized_privacy(TW, approval, form, dict(notice, http_status=404), native)


if __name__ == "__main__":
    unittest.main()
