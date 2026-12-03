"""Read the form privacy link and the first-layer disclosure from pinned public HTML."""

from html import unescape
from html.parser import HTMLParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
from typing import NamedTuple
from xml.etree.ElementTree import ParseError

from check_ads_settings_readback import require
from normalize_hosted_offplan_markup import CANONICAL_FORM_PATH, inspect_markup


_draft_spec = spec_from_file_location("bsre_notice_drafts", Path(__file__).with_name("privacy-addendum") / "verify_drafts.py")
_drafts = module_from_spec(_draft_spec)
_draft_spec.loader.exec_module(_drafts)

MAX_BODY_BYTES = 2 * 1024 * 1024
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
INERT = frozenset("details head iframe math noframes noscript object script select style svg template textarea title xmp".split())
HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))\b", re.I)
NOTICE_CLASS = "bsre-enquiry-privacy"


class Element(NamedTuple):
    tag: str
    attrs: dict
    visible: bool
    start: int
    content_start: int


class PrivacyMarkup(HTMLParser):
    inert_tags = INERT

    def __init__(self, html):
        super().__init__()
        self.html = html
        self.line_starts = [0, *(match.end() for match in re.finditer("\n", html))]
        self.open = []
        self.articles = 0
        self.heading_ids = 0
        self.purpose_links = []
        self.disclosures = []
        self.feed(html)
        self.close()

    def absolute_position(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs, tag in VOID)

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs, True)

    def start(self, tag, attrs, closed):
        attributes = dict(attrs)
        unique = len(attributes) == len(attrs)
        if attributes.get("id") == _drafts.HEADING:
            self.heading_ids += 1
        if tag == "article" and NOTICE_CLASS in (attributes.get("class") or "").split():
            self.articles += 1
        if closed:
            return

        visible = (unique and tag not in self.inert_tags and (not self.open or self.open[-1].visible)
                   and not {"hidden", "inert", "disabled"}.intersection(attributes)
                   and (attributes.get("aria-hidden") or "").casefold() != "true"
                   and not HIDDEN_STYLE.search(re.sub(r"/\*.*?\*/", "", attributes.get("style") or "", flags=re.S)))
        require(len(self.open) < 128, "Public privacy HTML nesting exceeds the checked format")
        start = self.absolute_position()
        self.open.append(Element(tag, attributes, visible, start, start + len(self.get_starttag_text())))

    def handle_endtag(self, tag):
        for index in range(len(self.open) - 1, -1, -1):
            if self.open[index].tag == tag:
                break
        else:
            return
        element = self.open[index]
        if index == len(self.open) - 1:
            if tag == "a" and index >= 2 and self.is_form_purpose(index):
                text = self.html[element.content_start:self.absolute_position()]
                safe_text = element.visible and "<" not in text and unescape(text).strip()
                self.record_purpose_link(element.attrs if safe_text else None)
            if element.visible and tag == "section" and index >= 1 and self.is_notice_section(index):
                end = self.html.index(">", self.absolute_position()) + 1
                self.disclosures.append(self.html[element.start:end])
        del self.open[index:]

    def record_purpose_link(self, attrs):
        self.purpose_links.append(attrs.get("href") if attrs else None)

    def is_offplan_form(self, index):
        form = self.open[index]
        return (form.tag == "form" and "data-bsre-form" in form.attrs and form.attrs.get("data-role") == "off_plan"
                and form.attrs.get("data-landing-path") == CANONICAL_FORM_PATH
                and any(item.tag == "body" for item in self.open[:index]))

    def is_form_purpose(self, index):
        paragraph = self.open[index - 1]
        return (self.is_offplan_form(index - 2) and paragraph.tag == "p"
                and "purpose" in (paragraph.attrs.get("class") or "").split())

    def is_notice_section(self, index):
        article, section = self.open[index - 1:index + 1]
        return (article.tag == "article" and NOTICE_CLASS in (article.attrs.get("class") or "").split()
                and any(item.tag == "body" for item in self.open[:index - 1])
                and section.attrs.get("aria-labelledby") == _drafts.HEADING)


def read_response(response, url):
    require(isinstance(response, dict) and response.keys() == {"final_url", "http_status", "redirect_count", "body_html"}
            and response["final_url"] == url and type(response["http_status"]) is int
            and response["http_status"] == 200 and type(response["redirect_count"]) is int
            and response["redirect_count"] == 0 and isinstance(response["body_html"], str)
            and 0 < len(response["body_html"].encode("utf-8")) <= MAX_BODY_BYTES,
            "An exact, direct public HTML response is required for privacy verification")
    return response["body_html"]


def verify_form_link(response, url, locale, privacy_url):
    html = read_response(response, url)
    page = inspect_markup(html.encode("utf-8"))
    require(page["enabled_form_count"] == page["form_count"] == 1
            and page["canonical_urls"] == [url] and page["language"] == locale
            and PrivacyMarkup(html).purpose_links == [privacy_url],
            "The observed off-plan form must link directly to its reviewed privacy notice")


def verify_notice(response, url, fragment_locale, fragment_sha256):
    page = PrivacyMarkup(read_response(response, url))
    require(isinstance(fragment_locale, str) and fragment_locale in _drafts.LOCALES
            and page.articles == page.heading_ids == len(page.disclosures) == 1,
            "Expected a single active first-layer disclosure inside the public privacy article")
    try:
        _drafts.check_fragment(page.disclosures[0].encode("utf-8"), fragment_locale, fragment_sha256)
    except (ValueError, ParseError, RecursionError):
        raise ValueError("The public first-layer disclosure or its Google link differs from the approved fragment") from None
