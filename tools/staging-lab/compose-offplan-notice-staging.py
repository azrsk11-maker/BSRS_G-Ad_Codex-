"""Compose or verify the private, draft-only off-plan WordPress staging inputs."""

import argparse
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile


SOURCE_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_MANIFEST = "OFFPLAN-NOTICE-STAGING.private.json"
SCHEMA = "bsre.offplan.notice-staging.v1"
ORIGIN = "https://blackswanrealestate.ae"
PINS = {
    "regional_editor_manifest_sha256": "a329bd74bd347a07881397c8ff435d0a48e30ebcdef043c860b4dd2203f7a975",
    "website_review_index_sha256": "680de07020b5207ea9de44fe4d330e1189283aca2c0e4426cfd92c3cbdfbf4a6",
    "review_kit_sha256": "10eea6f322c76e886485562d6c9cd45ad8e9453af2539054159177e5e73472e9",
}
AUTHORITY = {
    "draft_creation_authorized": False,
    "publication_authorized": False,
    "ads_or_tracking_change_authorized": False,
}
LANDING_LOCALES = ("de-DE", "en-DE", "en-FR", "fr-FR", "en-TW", "zh-Hant-TW")
NOTICE_LOCALES = ("de-DE", "fr-FR", "zh-Hant-TW")
ENGLISH_NOTICE_PATH = "/property-enquiry-privacy-notice/"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read_pinned(path, pin, label):
    raw = path.read_bytes()
    require(digest(raw) == pin, f"Pinned {label} bytes changed.")
    return raw


class NoticeHeading(HTMLParser):
    """Find the single title in the pinned Gutenberg article."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.article_languages = []
        self.headings = []
        self.parts = None

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.article_languages.append(dict(attrs).get("lang"))
        if tag == "h1":
            self.parts = []

    def handle_endtag(self, tag):
        if tag == "h1" and self.parts is not None:
            self.headings.append("".join(self.parts).strip())
            self.parts = None

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)


def notice_title(body, locale):
    require(body.startswith(b"<!-- wp:html -->") and body.rstrip().endswith(b"<!-- /wp:html -->")
            and body.count(b"<!-- wp:html -->") == body.count(b"<!-- /wp:html -->") == 1,
            "Notice must retain one Custom HTML block.")
    heading = NoticeHeading()
    heading.feed(body.decode("utf-8"))
    heading.close()
    require(heading.article_languages == [locale] and heading.parts is None and len(heading.headings) == 1
            and heading.headings[0] and "\n" not in heading.headings[0],
            "Notice requires one article heading in the pinned locale.")
    return heading.headings[0]


def draft_row(kind, locale, ordinal, slug, title, body, title_source):
    return {
        "proposal_id": f"{kind}:{locale}", "kind": kind, "locale": locale,
        "path": f"/{slug}/", "slug": slug, "post_type": "page", "post_parent": 0,
        "post_status": "draft", "page_template": "default", "cms_page_id": None,
        "editor_title": title, "editor_title_sha256": digest(title.encode("utf-8")),
        "editor_title_source": title_source, "editor_copy_approved": False,
        "editor_body_file": f"{slug}.private.html", "editor_body_sha256": digest(body),
        "editor_body_bytes": len(body), "fixture_post_date": f"2000-01-01 00:00:{ordinal:02d}",
    }


def landing_drafts(regional, index, body_root):
    require(regional["schema"] == "bsre.offplan.native-editor-review-packet.v1"
            and regional["status"] == "PRIVATE_EDITOR_REVIEW_HOLD" and regional["site_origin"] == ORIGIN
            and all(regional.get(field) is False for field in AUTHORITY), "Unexpected regional review authority.")
    indexed = {row["locale"]: row for row in regional["drafts"]}
    require(len(indexed) == len(regional["drafts"]) == len(LANDING_LOCALES)
            and indexed.keys() == set(LANDING_LOCALES), "Regional landing set differs from #210.")
    for ordinal, locale in enumerate(LANDING_LOCALES, 1):
        source = indexed[locale]
        slug = f"off-plan-dubai-{locale.lower()}"
        frozen = index["routes"][f"/{slug}/"]
        expected_notice = f"/property-enquiry-privacy-notice-{locale.lower()}/" if locale in NOTICE_LOCALES else ENGLISH_NOTICE_PATH
        require(source["editor_body_file"] == f"{slug}.private.html"
                and frozen["editor_body_sha256"] == source["editor_body_sha256"]
                and frozen["editor_title_sha256"] == source["editor_title_sha256"]
                and frozen["locale"] == locale and frozen["notice_path"] == expected_notice
                and frozen["status"] == "private_editor_proposal"
                and frozen["historical_cms_id"] is frozen["new_verified_cms_id"] is None,
                "Regional landing and website index disagree.")
        body = read_pinned(body_root / source["editor_body_file"], source["editor_body_sha256"], "landing body")
        row = draft_row("landing", locale, ordinal, slug, source["editor_title"], body, "pinned_regional_editor_manifest")
        check_fields = row.keys() - {"proposal_id", "kind", "editor_title_source", "fixture_post_date"}
        require(all(source.get(field) == row[field] for field in check_fields)
                and "cms_page_id" in source, "Regional draft content, identity or state changed.")
        row["notice_path"] = expected_notice
        yield row, body


def notice_drafts(index, kit_raw):
    with ZipFile(BytesIO(kit_raw)) as kit:
        manifest = json.loads(kit.read("MANIFEST.json"))
        members = manifest["files"]
        require(manifest["schema"] == "bsre.offplan.wordpress-review-kit.v3"
                and manifest["site"] == ORIGIN and manifest["publication_authorized"] is False
                and manifest["ads_activation_authorized"] is False
                and len(kit.namelist()) == 10 and set(kit.namelist()) == {*members, "MANIFEST.json"},
                "Unexpected review kit scope.")
        for ordinal, locale in enumerate(NOTICE_LOCALES, len(LANDING_LOCALES) + 1):
            slug = f"property-enquiry-privacy-notice-{locale.lower()}"
            frozen = index["notices"][f"/{slug}/"]
            member = f"notice-review/PROPERTY-ENQUIRY-NOTICE.{locale}.draft.html"
            body = kit.read(member)
            require(frozen["member"] == member and frozen["actual_cms_id"] is None
                    and frozen["editor_fragment_sha256"] == members[member]["sha256"] == digest(body)
                    and members[member]["bytes"] == len(body), "Localized notice differs from the review pins.")
            yield draft_row("notice", locale, ordinal, slug, notice_title(body, locale), body,
                            "localized_notice_article_h1_review_only"), body


def existing_controls(index):
    result = []
    for name, path, locale, status, cms_id in (
        ("existing_uae_landing", "/enquire/off-plan/", "en-AE", "publish", 26751),
        ("existing_india_landing", "/off-plan-dubai-en-in/", "en-IN", "draft", 26865),
    ):
        source = index["routes"][path]
        expected_status = "observed_published" if status == "publish" else "observed_draft"
        require(source["locale"] == locale and source["status"] == expected_status
                and source["historical_cms_id"] == cms_id and source["new_verified_cms_id"] is None,
                "Existing landing control changed.")
        result.append({
            "control_id": name, "path": path, "locale": locale, "observed_post_status": status,
            "observed_cms_page_id": cms_id, "included_in_drafts": False,
            "editor_body_sha256": source["editor_body_sha256"], "editor_fragment_sha256": None,
        })
    english = index["notices"][ENGLISH_NOTICE_PATH]
    require(english["member"] == "notice-review/NOTICE_ADDENDUM.en.html" and english["actual_cms_id"] is None,
            "Existing English notice control changed.")
    result.append({
        "control_id": "existing_english_notice", "path": ENGLISH_NOTICE_PATH, "locale": "en",
        "observed_post_status": "publish", "observed_cms_page_id": english["actual_cms_id"],
        "included_in_drafts": False, "editor_body_sha256": None,
        "editor_fragment_sha256": english["editor_fragment_sha256"],
    })
    return result


def compose(regional_manifest, review_index, review_kit):
    index = json.loads(read_pinned(review_index, PINS["website_review_index_sha256"], "review index"))
    regional = json.loads(read_pinned(regional_manifest, PINS["regional_editor_manifest_sha256"], "regional editor manifest"))
    kit = read_pinned(review_kit, PINS["review_kit_sha256"], "review kit")
    require(index["schema"] == "bsre.offplan.website-private-review-index.v1"
            and index["status"] == "PRIVATE_REVIEW_ONLY" and index["site"] == ORIGIN
            and index["publication_authorized_by_this_index"] is False
            and index["ads_change_authorized_by_this_index"] is False
            and index["inputs"]["kit"]["sha256"] == PINS["review_kit_sha256"]
            and index["inputs"]["regional_editor"]["sha256"] == PINS["regional_editor_manifest_sha256"],
            "Unexpected frozen review index scope.")
    subjects = [*landing_drafts(regional, index, regional_manifest.parent), *notice_drafts(index, kit)]
    drafts = [row for row, _ in subjects]
    controls = existing_controls(index)
    require(len({row["path"] for row in [*drafts, *controls]}) == 12
            and len({row["proposal_id"] for row in drafts}) == len({row["fixture_post_date"] for row in drafts}) == 9,
            "Duplicate proposal, route or fixture date.")
    manifest = {
        "schema": SCHEMA, "status": "PRIVATE_DRAFT_STAGING_REVIEW_ONLY", "site_origin": ORIGIN,
        **AUTHORITY, "inputs": PINS, "existing_controls": controls, "drafts": drafts,
    }
    outputs = {row["editor_body_file"]: body for row, body in subjects}
    outputs[OUTPUT_MANIFEST] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regional-manifest", required=True, type=Path)
    parser.add_argument("--review-index", required=True, type=Path)
    parser.add_argument("--review-kit", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path, help="Private directory outside this source checkout.")
    parser.add_argument("--verify", action="store_true", help="Compare the existing packet to the exact source inputs.")
    options = parser.parse_args()
    try:
        output = options.output_dir.resolve()
        require(not output.is_relative_to(SOURCE_ROOT), "Keep the private staging packet outside the source checkout.")
        outputs = compose(options.regional_manifest, options.review_index, options.review_kit)
        if options.verify:
            require({entry.name for entry in output.iterdir()} == outputs.keys(), "Private packet inventory changed.")
            for name, expected in outputs.items():
                item = output / name
                require(item.is_file() and not item.is_symlink() and item.read_bytes() == expected,
                        "Private staging packet bytes changed.")
        else:
            output.mkdir()
            for name, raw in outputs.items():
                with (output / name).open("xb") as item:
                    item.write(raw)
    except (BadZipFile, ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({
        "status": "VERIFIED" if options.verify else "COMPOSED",
        "manifest_sha256": digest(outputs[OUTPUT_MANIFEST]), "drafts": 9, "existing_controls": 3,
    }))


if __name__ == "__main__":
    main()
