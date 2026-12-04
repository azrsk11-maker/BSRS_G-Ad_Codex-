"""Bind held service copy and localized native fields to an isolated WordPress preview."""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from compile_native_drafts import LOCALE, digest, require
from compile_native_forms import ARCHIVE_MEMBER, ARCHIVE_SHA, GUARD, KIT_SHA, pinned
from compile_native_previews import DRAFT_SKIP_LABELS, PREVIEW_TITLE_WRAP, pinned_child
from compile_service_drafts import MANIFEST_NAME as EDITOR_NAME, SERVICE_ROLES, SOURCE_PIN, read_pinned


EDITOR_PIN = "800de64c7cfbdde6afa5792667baf59d363d1e079e5869eb7e6cf7a742ff0a0c"
MANIFEST = "SERVICE-NATIVE-PREVIEW.private.json"
REVIEW_ROOT = "bsre-service-review"
FORM_TAGS = {"div", "p", "h2", "fieldset", "legend", "label", "input", "span", "select",
             "option", "textarea", "button", "details", "summary"}
FORM_ATTRIBUTES = {"aria-describedby", "aria-hidden", "aria-labelledby", "aria-live", "autocomplete",
                   "class", "data-bsre-status", "disabled", "for", "hidden", "id", "inputmode", "lang",
                   "maxlength", "name", "pattern", "placeholder", "required", "role", "tabindex", "type", "value"}
FIELD_TAGS = {"input", "select", "textarea", "option"}
EDITOR_TAGS = ("p", "p", "h2", "p", "div", "h2", "ul", "div", "p", "details")
SKIP = DRAFT_SKIP_LABELS | {"hi": "मुख्य सामग्री पर जाएँ", "zh-Hant-TW": "跳至主要內容"}


class FormMarkup(HTMLParser):
    def __init__(self, *, preview):
        super().__init__()
        self.preview = preview
        self.fields = []
        self.stack = []
        self.disabled = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if self.preview:
            require(tag in FORM_TAGS and set(attributes) <= FORM_ATTRIBUTES and len(attributes) == len(attrs),
                    "Unexpected active form markup")
            if tag == "fieldset" and "disabled" in attributes:
                self.disabled += 1
            if tag in FIELD_TAGS or tag == "button":
                require(any(parent == ("fieldset", True) for parent in self.stack),
                        "Every preview control must be within the disabled fieldset")
                if tag == "button":
                    require("disabled" in attributes, "The preview button must be disabled")
        if tag in FIELD_TAGS:
            self.fields.append((tag, {key: value for key, value in attrs if key != "placeholder"}))
        if tag != "input":
            self.stack.append((tag, tag == "fieldset" and "disabled" in attributes))

    def handle_endtag(self, tag):
        require(self.stack and self.stack[-1][0] == tag, "Unbalanced form markup")
        self.stack.pop()

    def validate(self, markup):
        self.feed(markup)
        self.close()
        require(not self.stack and (not self.preview or self.disabled == 1), "Unexpected form structure")
        return self.fields


def native_fields(archive, service):
    text = archive.read(f"bsre-enquiries/templates/source/{service}.html").decode("utf-8")
    form = re.findall(r"(<form\b[^>]*>)(.*?)</form>", text, flags=re.S)
    require(len(form) == 1 and f'data-role="{SERVICE_ROLES[service]}"' in form[0][0]
            and f'data-landing-path="/enquire/{service}/"' in form[0][0], "Unexpected native form binding")
    return FormMarkup(preview=False).validate(form[0][1])


def reviewed_form(text, locale, expected_fields):
    start = f'<div class="form-card" id="enquiry" lang="{locale}">'
    end = "</fieldset></div></div>"
    require(text.count(start) == 1 and text.count(end) == 1, "Unexpected retained form boundaries")
    offset = text.index(start)
    finish = text.index(end, offset) + len(end)
    form, count = re.subn(r"<noscript>.*?</noscript>", "", text[offset:finish], flags=re.S)
    require(count == 1 and FormMarkup(preview=True).validate(form) == expected_fields,
            "Localized control attributes differ from the exact native form")
    return form


def preview_html(body, title, locale, form, css):
    root = ElementTree.fromstring(body)
    direction = "rtl" if locale.startswith("ar-") else "ltr"
    nodes = list(root)
    require(root.tag == "div" and root.attrib == {"lang": locale, "dir": direction}
            and tuple(node.tag for node in nodes) == EDITOR_TAGS, "Unexpected held service editor structure")

    def plain(node):
        require(not node.attrib and bool("".join(node.itertext()).strip()), "Missing held service copy")
        return escape("".join(node.itertext()), quote=False)

    note, eyebrow, heading, intro, guidance, privacy = [plain(nodes[index]) for index in (0, 1, 2, 3, 5, 8)]
    require(nodes[2].text == title and tuple(item.tag for item in nodes[6]) == ("li",) * 4,
            "Unexpected reviewed service title or guidance")
    steps = "".join(f"<li>{plain(item)}</li>" for item in nodes[6])
    language = locale if locale == "zh-Hant-HK" or locale == "zh-Hant-TW" else locale.rsplit("-", 1)[0]
    skip = escape(SKIP[language], quote=False)
    html = f'''<!doctype html>
<html lang="{locale}" dir="{direction}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer">
<title>{heading}</title><style>{css}</style></head>
<body><a class="skip" href="#main">{skip}</a><div class="preview" role="note">{note}</div>
<div class="wrap"><header class="header"><div class="brand" lang="en" dir="ltr">
<strong>BLACK SWAN</strong><span>Real Estate</span></div></header>
<main id="main" tabindex="-1"><section class="hero" aria-labelledby="hero-title">
<div class="hero-copy"><p class="eyebrow">{eyebrow}</p><h1 id="hero-title">{heading}</h1>
<p class="lead">{intro}</p><a class="hero-link" href="#enquiry">{heading}</a></div>{form}</section>
<section class="steps-section" aria-labelledby="steps-title"><div class="steps-heading">
<h2 id="steps-title">{guidance}</h2></div><ul>{steps}</ul><p>{privacy}</p></section></main>
<footer class="footer"><p lang="en" dir="ltr">Black Swan Real Estate</p></footer></div></body></html>
'''
    result = html.encode("utf-8")
    require(b"<?" not in result and len(result) < 40000, "Unexpected preview document bytes")
    return result, direction


def compile_packet(source, editor, archive):
    inventory = json.loads(read_pinned(source, "manifest.json", SOURCE_PIN))["file_hashes"]
    row_source = json.loads(read_pinned(source, "page-review.json", inventory["page-review.json"]))
    source_by_subject = {(row["service"], row["locale"]): row for row in row_source}
    drafts = json.loads(pinned_child(editor, EDITOR_NAME, EDITOR_PIN))["drafts"]
    require(len(drafts) == 276 and len({row["subject"] for row in drafts}) == 276,
            "Expected the exact held service editor roster")
    raw = archive.read_bytes()
    if digest(raw) == KIT_SHA:
        with ZipFile(BytesIO(raw)) as kit:
            raw = kit.read(ARCHIVE_MEMBER)
    with ZipFile(BytesIO(pinned(raw, ARCHIVE_SHA, "native forward archive"))) as package:
        css = package.read("bsre-enquiries/assets/assets.css") + PREVIEW_TITLE_WRAP
        fields = {service: native_fields(package, service) for service in SERVICE_ROLES}
    require(not any(key in css.lower() for key in (b"url(", b"@import", b"</style", b"\r")),
            "The reviewed preview stylesheet must be inline and self-contained")
    style_hash = b64encode(sha256(css).digest()).decode("ascii")
    files, binds, rows = {}, [], []
    for draft in drafts:
        service, locale, subject, route = (draft[key] for key in ("service", "locale", "subject", "path"))
        slug = f"property-{service}-dubai-{locale.lower()}"
        row = source_by_subject[service, locale]
        require(service in SERVICE_ROLES and LOCALE.fullmatch(locale) and subject == f"{service}:{locale}"
                and route == row["proposed_path"] == f"/{slug}/"
                and row["release_scope"] == "PREPARED_HOLD" and row["live_url"] is None,
                "Unexpected locale or held service identity")
        body = pinned_child(editor, draft["editor_body_file"], draft["editor_body_sha256"])
        title = draft["editor_title"]
        require(digest(title.encode("utf-8")) == draft["editor_title_sha256"], "Unbound draft title")
        preview = read_pinned(source, row["preview"], inventory[row["preview"]]).decode("utf-8")
        form = reviewed_form(preview, locale, fields[service])
        html, direction = preview_html(body, title, locale, form, css.decode("utf-8"))
        file = f"{REVIEW_ROOT}/{slug}.php"
        files[file] = GUARD + html
        html_sha = digest(html)
        binds.append(f"    '{subject}' => ['slug' => '{slug}', 'title' => '{draft['editor_title_sha256']}',"
                     f" 'body' => '{draft['editor_body_sha256']}', 'html' => '{html_sha}'],")
        rows.append({"subject": subject, "service": service, "locale": locale, "path": route,
                     "direction": direction, "payload": file, "html_sha256": html_sha})

    registry = ("<?php\nif (!defined('ABSPATH')) { http_response_code(404); exit; }\n"
                f"return ['style' => '{style_hash}', 'subjects' => [\n" + "\n".join(binds) + "\n]];\n")
    files[f"{REVIEW_ROOT}/registry.php"] = registry.encode("utf-8")
    files["bsre-isolated-service-preview.php"] = Path(__file__).with_name("isolated-service-preview.php").read_bytes()
    manifest = {"schema": "bsre.service.isolated-native-preview.v1", "installable": False,
                "archive_sha256": ARCHIVE_SHA, "editor_manifest_sha256": EDITOR_PIN,
                "drafts": rows, "files": {path: digest(raw) for path, raw in sorted(files.items())}}
    files[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("review", "editor", "archive", "out"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        output = args.out.resolve()
        require(not any(output.is_relative_to(path.resolve()) for path in (args.review, args.editor)),
                "The output must be outside the pinned review directories")
        files = compile_packet(args.review.resolve(), args.editor.resolve(), args.archive)
        if args.verify:
            seen = {path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()}
            require(seen == files.keys(), "Preview packet inventory changed")
            for name, raw in files.items():
                require((output / name).read_bytes() == raw, f"Preview packet bytes changed: {name}")
        else:
            output.mkdir(parents=True, exist_ok=False)
            for name, raw in files.items():
                child = output / name
                child.parent.mkdir(parents=True, exist_ok=True)
                child.write_bytes(raw)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"drafts": len(files) - 3, "manifest_sha256": digest(files[MANIFEST]), "verified": args.verify}))


if __name__ == "__main__":
    main()
