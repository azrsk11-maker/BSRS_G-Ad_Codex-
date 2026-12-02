"""Compose local-language notice drafts for WordPress review."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree

from verify_drafts import EMAIL, HEADING, check_fragment, require, visible_text


HERE = Path(__file__).resolve().parent
SECTION_SLOT = b"  <!-- BSRE_OPTIONAL_MEASUREMENT -->\n"
TITLE = "bsre-enquiry-privacy-title"
ARTICLE_CLASS = "bsre-enquiry-privacy"
ARTICLE_STYLE = "max-width:840px;margin:3rem auto;padding:0 1.25rem;line-height:1.7;"
MAIL = "mailto:" + EMAIL
PROFILES = {"de-DE": "ads-only", "fr-FR": "intake-only", "zh-Hant-TW": "intake-only"}
HINDI = "hi-IN"
ENGLISH_ARTICLE_SHA256 = "03386137831a9666286786c69ad53d0db03124e2d6d221f6025dfbabfa4d1113"
PARAGRAPHS_PER_HEADING = (1, 2, 3, 3, 3, 1)


def parse_fragment(raw):
    require(b"<!" not in raw and b"<?" not in raw, "unexpected declaration or comment")
    return ElementTree.fromstring(raw.decode("utf-8"))


def check_base(article, locale):
    require(article.tag == "article" and article.attrib == {
        "class": ARTICLE_CLASS, "aria-labelledby": TITLE, "style": ARTICLE_STYLE, "lang": locale,
    }, "unexpected notice article")
    expected_tags = ["h1", "p"]
    for count in PARAGRAPHS_PER_HEADING:
        expected_tags.extend(["h2"] + ["p"] * count)
    require([node.tag for node in article] == expected_tags, "original article structure differs")
    require(article[0].attrib == {"id": TITLE}, "article title differs")
    anchors = []
    for node in article:
        require(visible_text(node), "empty notice element")
        if node is not article[0]:
            require(not node.attrib, "unexpected notice element attributes")
        for child in node:
            require(node.tag == "p" and child.tag in {"a", "strong"} and not len(child),
                    "unexpected nested element")
            if child.tag == "a":
                anchors.append(child)
            else:
                require(not child.attrib and visible_text(child), "invalid emphasized text")
    require(len(anchors) == 2 and all(link.attrib == {"href": MAIL} and visible_text(link) == EMAIL
                                      for link in anchors), "private contact link differs")


def check_intake_section(raw, locale):
    section = parse_fragment(raw)
    require(section.tag == "section" and section.attrib == {"lang": locale, "aria-labelledby": HEADING},
            "unexpected intake-only section")
    require([node.tag for node in section] == ["h2", "p", "p", "p"], "intake-only structure differs")
    heading, availability, choices, contact = section
    require(heading.attrib == {"id": HEADING} and not len(heading) and visible_text(heading),
            "intake-only heading differs")
    require(all(not node.attrib and visible_text(node) for node in (availability, choices, contact))
            and not len(availability) and not len(choices), "unexpected intake-only paragraphs")
    require(len(contact) == 1 and contact[0].tag == "a" and contact[0].attrib == {"href": MAIL}
            and not len(contact[0]) and visible_text(contact[0]) == EMAIL, "intake-only contact differs")


def compose(folder, locale, reviewed, profile):
    base = (folder / f"NOTICE_BASE.{locale}.html").read_bytes()
    section = (folder / f"NOTICE_ADDENDUM.{locale}.{profile}.html").read_bytes()
    require(reviewed == {"profile": profile, "base_sha256": sha256(base).hexdigest(),
                         "section_sha256": sha256(section).hexdigest()}, "review bytes or profile differ")
    require(base.count(SECTION_SLOT) == 1, "expected one disclosure placement")
    before, after = base.split(SECTION_SLOT)
    article = parse_fragment(before + after)
    check_base(article, locale)
    with_slot = ElementTree.fromstring((before + b"<slot/>" + after).decode("utf-8"))
    require(with_slot[11].tag == "slot" and with_slot[12].tag == "h2", "disclosure placement differs")
    if profile == "ads-only":
        check_fragment(section, locale, reviewed["section_sha256"])
    else:
        check_intake_section(section, locale)
    disclosure = b"".join(b"  " + line for line in section.splitlines(keepends=True))
    return b"<!-- wp:html -->\n" + before + disclosure + after + b"<!-- /wp:html -->"


def previews(folder=HERE, *, include_hindi_draft=False):
    review = json.loads((folder / "LOCALIZED_NOTICE_REVIEW.json").read_text(encoding="utf-8"))
    require(review["status"] == "PENDING_LANGUAGE_PRIVACY_AND_NATIVE_REVIEW"
            and set(review["drafts"]) == set(PROFILES), "review status or inventory differs")
    drafts = {locale: compose(folder, locale, review["drafts"][locale], profile)
              for locale, profile in PROFILES.items()}
    if include_hindi_draft:
        hindi = json.loads((folder / "HINDI_NOTICE_REVIEW.json").read_text(encoding="utf-8"))
        require(hindi.keys() == {"status", "english_article_sha256", "locale", "draft"}
                and hindi["status"] == "PENDING_LANGUAGE_PRIVACY_AND_NATIVE_REVIEW"
                and hindi["english_article_sha256"] == ENGLISH_ARTICLE_SHA256
                and hindi["locale"] == HINDI, "Hindi review scope or English source differs")
        drafts[HINDI] = compose(folder, HINDI, hindi["draft"], "intake-only")
    return drafts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Directory for unpublished WordPress HTML block previews")
    parser.add_argument("--include-hindi-draft", action="store_true", help="Include the separate Hindi intake-only draft")
    args = parser.parse_args()
    drafts = previews(include_hindi_draft=args.include_hindi_draft)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        for locale, raw in drafts.items():
            (args.out / f"PROPERTY-ENQUIRY-NOTICE.{locale}.draft.html").write_bytes(raw)
    print(f"Verified {len(drafts)} complete local-language notice drafts")
