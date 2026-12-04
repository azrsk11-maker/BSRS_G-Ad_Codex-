"""Compile the retained global off-plan previews into isolated WordPress editor inputs."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re


REVIEW_MANIFEST_SHA256 = "dd0ef4325020f0d6e55207c602811fa02bf82aaf93c988457478f571b31c1213"
SCHEMA = "bsre.offplan.global-editor-review-packet.v1"
MANIFEST_NAME = "GLOBAL-EDITOR-REVIEW-MANIFEST.private.json"
RELEASE_COUNTRIES = {"AE", "DE", "FR", "IN", "TW"}
CANONICAL_ENQUIRY = "https://blackswanrealestate.ae/enquire/off-plan/"
LOCALE = re.compile(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?-[A-Z]{2}")
BODY_TAGS = {tag: tag for tag in ("div", "p", "h2", "ul", "ol", "li", "details", "summary", "span")}
BODY_TAGS.update({
    "a": "span",
    "button": "p",
    "fieldset": "div",
    "h1": "h2",
    "label": "p",
    "legend": "h3",
    "noscript": "div",
    "option": "li",
    "select": "ul",
    "textarea": "span",
})


def digest(data):
    return sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


class EditorPreview(HTMLParser):
    """Keep the reviewed visible copy and represent its controls as plain content."""

    def __init__(self, source, canonical_enquiry=CANONICAL_ENQUIRY):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.canonical_enquiry = canonical_enquiry
        self.attributes = None
        self.title = []
        self.in_title = False
        self.in_body = False
        self.read_body = False
        self.frames = []
        self.body = []
        self.ctas = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "html":
            require(self.attributes is None, f"Repeated document root in {self.source}")
            self.attributes = attributes
        if tag == "title":
            require(not self.in_title and not self.title, f"Repeated title in {self.source}")
            self.in_title = True
        if tag == "main":
            require(not self.read_body, f"Repeated main content in {self.source}")
            self.in_body = self.read_body = True
            return
        if not self.in_body or tag == "input":
            return

        require(tag in BODY_TAGS, f"Unexpected element {tag!r} in {self.source}")
        suppressed = ((self.frames and self.frames[-1][2]) or "hidden" in attributes
                      or attributes.get("aria-hidden") == "true")
        output_tag = BODY_TAGS[tag]
        output_attributes = ""
        if (not suppressed and tag == "a" and self.canonical_enquiry
                and attributes.get("href") == self.canonical_enquiry):
            self.ctas += 1
            output_tag = "a"
            output_attributes = f' href="{escape(self.canonical_enquiry, quote=True)}"'
        self.frames.append((tag, output_tag, suppressed))
        if not suppressed:
            self.body.append(f"<{output_tag}{output_attributes}>")

    def handle_startendtag(self, tag, attrs):
        if self.in_body and tag == "input":
            return
        super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if not self.in_body:
            return
        if tag == "main":
            require(not self.frames, f"Unclosed main content element in {self.source}")
            self.in_body = False
            return
        require(self.frames and self.frames[-1][0] == tag, f"Unbalanced {tag!r} in {self.source}")
        _, output_tag, suppressed = self.frames.pop()
        if not suppressed:
            self.body.append(f"</{output_tag}>")

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if self.in_body and not (self.frames and self.frames[-1][2]):
            self.body.append(escape(data, quote=False))

    def render(self, locale, direction):
        title = "".join(self.title)
        require(self.attributes == {"lang": locale, "dir": direction}
                and self.read_body and not self.in_body and not self.in_title
                and bool(title.strip()) and bool(self.body) and self.ctas == int(bool(self.canonical_enquiry)),
                f"Incomplete review page or changed document identity in {self.source}")
        content = "".join(self.body)
        body = f'<!-- wp:html -->\n<div lang="{locale}" dir="{direction}">{content}</div>\n<!-- /wp:html -->\n'
        return title, body.encode("utf-8")


def read_pinned_review(source):
    manifest = (source / "manifest.json").read_bytes()
    require(digest(manifest) == REVIEW_MANIFEST_SHA256, "The retained review manifest hash changed")
    metadata = json.loads(manifest)
    pins = metadata["file_hashes"]
    require((metadata["scope"], metadata["markets"], metadata["previews"], len(pins))
            == ("OFFLINE_CONTENT_REVIEW", 35, 69, 75), "The retained review package scope changed")
    files = {path.relative_to(source).as_posix(): path for path in source.rglob("*") if path.is_file()}
    require(files.keys() == pins.keys() | {"manifest.json"}, "The retained review file inventory changed")
    contents = {}
    for name, expected in pins.items():
        data = files[name].read_bytes()
        require(digest(data) == expected, f"The retained review file hash changed for {name}")
        contents[name] = data
    return contents


def compile_packet(source):
    review = read_pinned_review(source)
    pages = json.loads(review["page-review.json"])
    previews = {name for name in review if name.startswith("pages/")}
    require(len(pages) == len(previews) == 69 and {page["preview"] for page in pages} == previews,
            "Expected all 69 distinct reviewed previews")
    countries = {page["country"] for page in pages}
    require(len(countries) == 35 and RELEASE_COUNTRIES <= countries and not countries & {"BD", "PK"}
            and Counter(page["country"] for page in pages if page["default"]) == dict.fromkeys(countries, 1),
            "The reviewed country or English-default scope changed")

    emitted = {}
    drafts = []
    locales = set()
    for page in pages:
        locale = page["locale"]
        country = page["country"]
        preview = page["preview"]
        slug = f"off-plan-dubai-{locale.lower()}"
        require(LOCALE.fullmatch(locale) and locale not in locales and locale.rsplit("-", 1)[1] == country
                and preview == f"pages/{country.lower()}/{locale}.html"
                and page["proposed_wordpress_path"] == f"/{slug}/"
                and page["status"] == "UNPUBLISHED_REVIEW_PREVIEW"
                and page["cms_page_id"] is None and page["live_url"] is None
                and (not page["default"] or page["language"] == "en"), f"Invalid reviewed identity for {preview}")
        locales.add(locale)

        parsed = EditorPreview(preview)
        parsed.feed(review[preview].decode("utf-8"))
        parsed.close()
        title, body = parsed.render(locale, "rtl" if page["language"] == "ar" else "ltr")
        if country in RELEASE_COUNTRIES:
            continue

        filename = f"{slug}.private.html"
        emitted[filename] = body
        date = datetime(2000, 1, 2) + timedelta(seconds=len(drafts) + 1)
        drafts.append({
            "locale": locale,
            "path": page["proposed_wordpress_path"],
            "editor_body_file": filename,
            "editor_body_sha256": digest(body),
            "editor_title": title,
            "editor_title_sha256": digest(title.encode("utf-8")),
            "fixture_date": date.isoformat(sep=" "),
        })

    require(len(emitted) == len(drafts) == 59, "Expected 59 draft inputs outside the five-market release")
    packet = {"schema": SCHEMA, "source_manifest_sha256": REVIEW_MANIFEST_SHA256, "drafts": drafts}
    emitted[MANIFEST_NAME] = (json.dumps(packet, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return emitted


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--review", required=True, type=Path, help="retained offline review directory")
    parser.add_argument("--out", required=True, type=Path, help="private isolated editor packet directory")
    parser.add_argument("--verify", action="store_true", help="compare a packet without changing it")
    args = parser.parse_args()
    source = args.review.resolve()
    output = args.out.resolve()

    try:
        require(not output.is_relative_to(source), "Write the packet outside the retained review directory")
        expected = compile_packet(source)
        if args.verify:
            require({path.name for path in output.iterdir()} == expected.keys(), "Packet inventory changed")
            for name, data in expected.items():
                require((output / name).read_bytes() == data, f"Packet file changed for {name}")
        else:
            output.mkdir(parents=True)
            for name, data in expected.items():
                (output / name).write_bytes(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    print(json.dumps({"source_previews": 69, "drafts": len(expected) - 1, "preserved_release_previews": 10,
                      "manifest_sha256": digest(expected[MANIFEST_NAME]), "verified": args.verify}))


if __name__ == "__main__":
    main()
