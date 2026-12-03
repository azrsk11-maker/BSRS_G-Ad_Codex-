"""Verify the pinned .35 local-language privacy notices from native and public readback."""

from collections import Counter
from hashlib import sha256
from typing import NamedTuple

from assemble_wordpress_review_kit import NOTICE_DRAFT_PINS
from check_ads_settings_readback import require
from normalize_hosted_offplan_markup import HOST, inspect_markup
from privacy_evidence_markup import INERT, NOTICE_CLASS, PrivacyMarkup, read_response


SITE = "https://" + HOST
TITLE_ID = "bsre-enquiry-privacy-title"
DISCLOSURE_ID = "bsre-optional-measurement-notice"
WORDPRESS_BLOCK_START = "<!-- wp:html -->\n"
WORDPRESS_BLOCK_END = "\n<!-- /wp:html -->"
APPROVED_FIELDS = {
    "page_id", "locale", "privacy_url", "notice_page_id", "notice_block_sha256", "notice_variant",
}
NATIVE_FIELDS = {
    "page_id", "post_type", "post_status", "post_parent", "post_password", "post_name",
    "page_template", "page_uri", "permalink", "post_content",
}


class NoticeRoute(NamedTuple):
    locale: str
    slug: str
    variant: str


LOCALIZED_PRIVACY_ROUTES = {
    "/off-plan-dubai-de-de/": NoticeRoute("de-DE", "property-enquiry-privacy-notice-de-de", "ADS_ONLY"),
    "/off-plan-dubai-fr-fr/": NoticeRoute("fr-FR", "property-enquiry-privacy-notice-fr-fr", "INTAKE_ONLY"),
    "/off-plan-dubai-zh-hant-tw/": NoticeRoute(
        "zh-Hant-TW", "property-enquiry-privacy-notice-zh-hant-tw", "INTAKE_ONLY",
    ),
}


def has_class(attrs, name):
    return any(key == "class" and name in (value or "").split() for key, value in attrs)


class LocalizedPrivacyMarkup(PrivacyMarkup):
    inert_tags = INERT | {"dialog", "noembed", "plaintext"}

    def __init__(self, html):
        self.named_ids = Counter()
        self.notice_articles = 0
        self.visible_articles = []
        self.purpose_paragraphs = 0
        self.purpose_anchors = 0
        super().__init__(html)

    def start(self, tag, attrs, closed):
        self.named_ids.update(value for key, value in attrs if key == "id" and value in (TITLE_ID, DISCLOSURE_ID))
        if tag == "article" and has_class(attrs, NOTICE_CLASS):
            self.notice_articles += 1
        if tag == "p" and self.open and self.is_offplan_form(len(self.open) - 1) and has_class(attrs, "purpose"):
            self.purpose_paragraphs += 1
        if tag == "a" and any(index and element.tag == "p" and self.is_form_purpose(index + 1)
                              for index, element in enumerate(self.open)):
            self.purpose_anchors += 1
        super().start(tag, attrs, closed)

    def handle_endtag(self, tag):
        if tag == "article" and self.open:
            article = self.open[-1]
            if (article.tag == tag and article.visible and has_class(article.attrs.items(), NOTICE_CLASS)
                    and any(element.tag == "body" for element in self.open[:-1])):
                end = self.html.index(">", self.absolute_position()) + 1
                self.visible_articles.append(self.html[article.start:end])
        super().handle_endtag(tag)

    def record_purpose_link(self, attrs):
        self.purpose_links.append(attrs)


def verify_native_notice(native_notice, approved_page_id, route, url):
    require(isinstance(native_notice, dict) and native_notice.keys() == NATIVE_FIELDS
            and type(native_notice["page_id"]) is int and native_notice["page_id"] == approved_page_id
            and native_notice["post_type"] == "page" and native_notice["post_status"] == "publish"
            and type(native_notice["post_parent"]) is int and native_notice["post_parent"] == 0
            and native_notice["post_password"] == "" and native_notice["post_name"] == route.slug
            and native_notice["page_template"] == "" and native_notice["page_uri"] == route.slug
            and native_notice["permalink"] == url and isinstance(native_notice["post_content"], str),
            "The exact authenticated, published native privacy page is required")
    raw = native_notice["post_content"]
    require(sha256(raw.encode("utf-8")).hexdigest() == NOTICE_DRAFT_PINS[route.locale]
            and raw.startswith(WORDPRESS_BLOCK_START) and raw.endswith(WORDPRESS_BLOCK_END),
            "The raw native privacy block differs from the pinned localized review")
    return raw[len(WORDPRESS_BLOCK_START):-len(WORDPRESS_BLOCK_END)]


def verify_localized_privacy(route_path, approved_route, form_response, notice_response, native_notice):
    route = LOCALIZED_PRIVACY_ROUTES.get(route_path) if isinstance(route_path, str) else None
    require(route is not None, "No pinned localized privacy notice exists for the hosted route")
    url = SITE + "/" + route.slug + "/"
    require(isinstance(approved_route, dict) and approved_route.keys() == APPROVED_FIELDS
            and type(approved_route["page_id"]) is int and approved_route["page_id"] > 0
            and type(approved_route["notice_page_id"]) is int and approved_route["notice_page_id"] > 0
            and approved_route["notice_page_id"] != approved_route["page_id"]
            and approved_route["locale"] == route.locale and approved_route["privacy_url"] == url
            and approved_route["notice_variant"] == route.variant
            and approved_route["notice_block_sha256"] == NOTICE_DRAFT_PINS[route.locale],
            "The approved localized privacy page, exact notice bytes and disclosure variant must match the route")
    native_article = verify_native_notice(native_notice, approved_route["notice_page_id"], route, url)
    landing_url = SITE + route_path
    form = read_response(form_response, landing_url)
    form_page = inspect_markup(form.encode("utf-8"))
    links = LocalizedPrivacyMarkup(form)
    require(form_page["enabled_form_count"] == form_page["form_count"] == 1
            and form_page["canonical_urls"] == [landing_url] and form_page["language"] == route.locale
            and links.purpose_paragraphs == links.purpose_anchors == 1
            and links.purpose_links == [{"href": url, "hreflang": route.locale}],
            "The exact form must carry one direct, correctly labeled localized privacy link")
    notice = LocalizedPrivacyMarkup(read_response(notice_response, url))
    require(notice.notice_articles == len(notice.disclosures) == 1
            and notice.named_ids == {TITLE_ID: 1, DISCLOSURE_ID: 1}
            and notice.visible_articles == [native_article],
            "The public localized privacy article, title or disclosure differs from the exact native block")
