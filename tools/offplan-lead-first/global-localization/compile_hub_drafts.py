"""Prepare held native editor drafts from the pinned localized enquiry hubs."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timedelta
from html import escape
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from compile_native_drafts import LOCALE, digest, require
from compile_service_drafts import PLAN, SOURCE_PIN, read_pinned


SCHEMA = "bsre.hub.editor-review-packet.v1"
MANIFEST = "HUB-EDITOR-REVIEW-MANIFEST.private.json"
NAVIGATION = ("off-plan", "resale", "rent", "sell", "let")


def editorial_copy(text, locale):
    direction = "rtl" if locale.startswith("ar-") else "ltr"
    require(text.count(f'<html lang="{locale}" dir="{direction}">') == 1, "Changed hub language or direction")
    mains = re.findall(r"<main>.*?</main>", text, flags=re.S)
    require(len(mains) == 1 and "<!" not in mains[0], "Expected one plain hub main element")
    root = ElementTree.fromstring(mains[0])
    require(not root.attrib and tuple(node.tag for node in root) == ("h1", "p", "ul"),
            "Changed hub heading, introduction or navigation structure")
    heading, intro, listing = list(root)
    require(not listing.attrib and tuple(node.tag for node in listing) == ("li",) * len(NAVIGATION),
            "Expected all five reviewed enquiry links")

    def plain(node):
        require(not node.attrib and not len(node) and bool((node.text or "").strip()), "Missing plain hub copy")
        return node.text

    title = plain(heading)
    content = []
    for item, service in zip(listing, NAVIGATION, strict=True):
        require(not item.attrib and not (item.text or "").strip() and len(item) == 1 and item[0].tag == "a",
                "Unexpected hub navigation item")
        link = item[0]
        href = f"../{locale}.html" if service == "off-plan" else f"../{service}/{locale}.html"
        require(link.attrib == {"href": href} and not len(link) and bool((link.text or "").strip()),
                f"Changed same-locale target for {service}")
        content.append(f"<li><span>{escape(link.text, quote=False)}</span></li>")
    items = "".join(content)
    body = (f'<!-- wp:html -->\n<div lang="{locale}" dir="{direction}"><h2>{escape(title, quote=False)}</h2>'
            f"<p>{escape(plain(intro), quote=False)}</p><ul>{items}</ul></div>\n<!-- /wp:html -->\n")
    return title, body.encode("utf-8")


def compile_packet(root, plan=PLAN):
    source = json.loads(read_pinned(root, "manifest.json", SOURCE_PIN))
    require((source["scope"], source["launch_scope"], source["countries"], source["previews"])
            == ("REVIEW_ONLY", "off-plan", 35, 414), "Changed retained review scope")
    pins = source["file_hashes"]
    all_rows = json.loads(read_pinned(root, "page-review.json", pins["page-review.json"]))
    index = {(row["service"], row["locale"]): row for row in all_rows}
    hubs = sorted((row for row in all_rows if row["service"] == "hub"), key=lambda row: row["locale"])
    countries = {row["country"] for row in hubs}
    require(len(index) == len(all_rows) == 414 and len(hubs) == 69 and len(countries) == 35
            and not countries & {"BD", "PK"}
            and Counter(row["country"] for row in hubs if row["default"]) == dict.fromkeys(countries, 1),
            "Changed hub locale roster")
    occupied = {row["proposed_path"] for row in json.loads(plan.read_bytes())["pages"]}
    require(len(occupied) == 360, "The campaign planning registry must contain 360 distinct paths")
    drafts, emitted = [], {}
    for row in hubs:
        locale, country, path = (row[key] for key in ("locale", "country", "proposed_path"))
        slug = f"property-hub-dubai-{locale.lower()}"
        preview = f"pages/{country.lower()}/hub/{locale}.html"
        require(LOCALE.fullmatch(locale) and locale.rsplit("-", 1)[1] == country
                and row["preview"] == preview and path == f"/{slug}/" and path not in occupied
                and row["release_scope"] == "PREPARED_HOLD" and row["live_url"] is None
                and (not row["default"] or locale.startswith("en-")), f"Changed held hub identity for {locale}")
        targets = []
        for service in NAVIGATION:
            other = index[service, locale]
            expected = f"/off-plan-dubai-{locale.lower()}/" if service == "off-plan" else f"/property-{service}-dubai-{locale.lower()}/"
            require(other["country"] == country and other["proposed_path"] == expected and other["live_url"] is None,
                    f"Changed navigation target for {locale} {service}")
            targets.append({"service": service, "path": other["proposed_path"]})
        title, body = editorial_copy(read_pinned(root, preview, pins[preview]).decode("utf-8"), locale)
        filename = f"{slug}.private.html"
        emitted[filename] = body
        date = datetime(2000, 1, 2) + timedelta(seconds=len(drafts) + 1)
        drafts.append({"subject": f"hub:{locale}", "service": "hub", "locale": locale, "path": path,
                       "editor_body_file": filename, "editor_body_sha256": digest(body), "editor_title": title,
                       "editor_title_sha256": digest(title.encode("utf-8")), "fixture_date": date.isoformat(sep=" "),
                       "navigation": targets})
    manifest = {"schema": SCHEMA, "source_manifest_sha256": SOURCE_PIN, "drafts": drafts}
    emitted[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return emitted


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root, output = args.review.resolve(), args.out.resolve()
    try:
        require(not output.is_relative_to(root), "Output must be outside the retained review directory")
        packet = compile_packet(root)
        if args.verify:
            require({path.name for path in output.iterdir()} == packet.keys(), "Changed hub packet inventory")
            for name, data in packet.items():
                require((output / name).read_bytes() == data, f"Changed hub packet bytes: {name}")
        else:
            output.mkdir(parents=True, exist_ok=False)
            for name, data in packet.items():
                (output / name).write_bytes(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"drafts": len(packet) - 1, "manifest_sha256": digest(packet[MANIFEST]),
                      "verified": args.verify}))


if __name__ == "__main__":
    main()
