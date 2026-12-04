"""Build private native form text overlays for the additional off-plan editor previews."""

from argparse import ArgumentParser
from collections import Counter
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from compile_native_drafts import (
    LOCALE, RELEASE_COUNTRIES, REVIEW_MANIFEST_SHA256, digest, read_pinned_review, require,
)


SCHEMA = "bsre.offplan.global-native-form-overlays.v1"
MANIFEST = "GLOBAL-NATIVE-FORM-OVERLAYS.private.json"
SCOPE = "ISOLATED_NATIVE_FORM_TEXT_ONLY"
KIT_SHA = "10eea6f322c76e886485562d6c9cd45ad8e9453af2539054159177e5e73472e9"
ARCHIVE_MEMBER = "forward/bsre-enquiries-0.2.35.zip"
ARCHIVE_SHA = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
NATIVE_MEMBER = "bsre-enquiries/templates/source/off-plan.html"
NATIVE_FORM_SHA = "6b3cafe04322ca49277199e5f5ad10c71c9fdbe6557d4e55a37531846512fd13"
REVIEWED_FORM_SHA = "1781dc87c8c54e8a08bcd1563156e5bcc076d497cd3ee22574f15440d8116d27"
SOURCE_TEXT_SHA = "5529f42cf628a9858f94b6e5cbe55561128e8cf69b9bcc262e52a6813a3d9f45"
PACK_INVENTORY_SHA = "7f7601810ac63af7be72c8067ebeed55b723f46adc9ebc3f70825cae5a146100"
GUARD = b"<?php\nif (!defined('ABSPATH')) { http_response_code(404); exit; }\n?>\n"
ROOT = '<html lang="en">'
FALLBACK = "html.noscript"
OLD_PATTERN = r'pattern="[+0-9() .-]{7,35}"'
NATIVE_PATTERN = r'pattern="[+0-9\(\) .\-]{7,35}"'
PACK_GROUPS = {
    "a": ("nl", "it", "tr", "ar", "sw", "id"),
    "b": ("zh-Hans", "zh-Hant-HK", "hi", "ja", "ko", "ne"),
    "c": ("ms", "fil", "si", "ta", "th", "vi"),
}
INTEGRATED_PACKS = ("en", "de", "fr", "zh-Hant-TW")
LIMITATIONS = {
    "review_scope": "Private text overlay for an isolated native editor preview",
    "english_content": ["Stock page chrome", "Newer native no-JavaScript fallback", "Privacy notice article"],
    "privacy_notice_article_language": "en",
    "privacy_notice_copy_key": "page.privacy_notice",
    "held_template_keys": ["live_note"],
    "approvals_pending": ["Competent language review", "Country and privacy review", "Hosted release approval"],
    "runtime_scope": "Use the existing disabled-editor form guard. This packet creates no route, endpoint, or measurement binding.",
}


def pinned(data, expected, label):
    require(digest(data) == expected, f"Source hash changed: {label}")
    return data


def read_native_form(path):
    content = path.read_bytes()
    if digest(content) == KIT_SHA:
        with ZipFile(BytesIO(content)) as kit:
            content = kit.read(ARCHIVE_MEMBER)
    content = pinned(content, ARCHIVE_SHA, "native forward archive")
    with ZipFile(BytesIO(content)) as archive:
        return pinned(archive.read(NATIVE_MEMBER), NATIVE_FORM_SHA, NATIVE_MEMBER)


def load_packs(review_root, integrated, canonical):
    reads = {
        name: (f"packs-{group}/{name}.json", review_root / f"packs-{group}/{name}.json")
        for group, names in PACK_GROUPS.items() for name in names
    }
    reads.update({name: (f"integrated/{name}.json", integrated / f"{name}.json") for name in INTEGRATED_PACKS})
    raw = {name: (label, path.read_bytes()) for name, (label, path) in reads.items()}
    hashes = {name: digest(data) for name, (_, data) in raw.items()}
    pins = "".join(f"{name} {hashes[name]}\n" for name in sorted(hashes)).encode("utf-8")
    pinned(pins, PACK_INVENTORY_SHA, "retained language pack inventory")

    packs = {}
    required_keys = {key for key in canonical if not key.startswith("lead.")}
    for name, (label, data) in raw.items():
        pack = json.loads(data)
        require(pack["schema"] == "bsre-global-language-pack-v1" and pack["language_code"] == name
                and pack["source_text_sha256"] == SOURCE_TEXT_SHA
                and pack["status"] == "DRAFT_REQUIRES_COMPETENT_REVIEW"
                and pack["direction"] == ("rtl" if name == "ar" else "ltr")
                and required_keys <= pack["strings"].keys() <= canonical.keys(), f"Language pack changed: {name}")
        packs[name] = (label, hashes[name], pack)
    return packs


def native_text_spans(localizer, reviewed, native):
    old_form = localizer["form_fragment"](reviewed)
    native_form = localizer["form_fragment"](native)
    old_records = localizer["TextSpans"](old_form).records
    records = localizer["TextSpans"](native_form).records
    require(Counter(key for _, _, key in old_records) == Counter(key for _, _, key in records)
            and len(records) == 49 and native.count(native_form) == native.count(ROOT) == 1,
            "Native form text-span identity changed")
    old_fallback = [old_form[offset:offset + width] for offset, width, key in old_records if key == FALLBACK]
    new_fallback = [native_form[offset:offset + width] for offset, width, key in records if key == FALLBACK]
    require(len(old_fallback) == len(new_fallback) == 1 and old_fallback != new_fallback
            and old_form.count(OLD_PATTERN) == 1 and native_form.count(NATIVE_PATTERN) == 1,
            "Known native validation or fallback delta changed")
    require(old_form.replace(OLD_PATTERN, NATIVE_PATTERN, 1).replace(old_fallback[0], new_fallback[0], 1)
            == native_form, "The archived native form has an unreviewed markup or text delta")
    return native_form, records


def translate_spans(fragment, records, strings):
    result = []
    inverse = []
    cursor = 0
    output_cursor = 0
    for offset, width, key in sorted(records):
        if key == FALLBACK:
            continue
        original = fragment[offset:offset + width]
        replacement = escape(strings[key], quote=True)
        require(cursor <= offset and width > 0 and bool(replacement), f"Invalid localized span: {key}")
        unchanged = fragment[cursor:offset]
        result.extend((unchanged, replacement))
        output_cursor += len(unchanged)
        inverse.append((output_cursor, replacement, original))
        output_cursor += len(replacement)
        cursor = offset + width
    rendered = "".join(result) + fragment[cursor:]
    restored = rendered
    for offset, replacement, original in reversed(inverse):
        end = offset + len(replacement)
        require(restored[offset:end] == replacement, "Localized text offset changed")
        restored = restored[:offset] + original + restored[end:]
    require(restored == fragment and len(inverse) == 48, "The overlay did not restore the original native form")
    return rendered, len(inverse)


def prove_preview(localizer, reviewed, preview, locale, direction, strings):
    raw_form = localizer["localize_form"](reviewed, strings, locale)
    inert, count = re.subn(r"<form\b[^>]*>", '<div aria-labelledby="form-title">', raw_form)
    require(count == inert.count("</form>") == 1, f"Invalid review form boundary: {locale}")
    inert = inert.replace("</form>", "</div>", 1).encode("utf-8")
    root = f'<html lang="{locale}" dir="{direction}">'.encode("utf-8")
    require(preview.count(root) == preview.count(inert) == 1, f"Retained form copy and preview differ: {locale}")


def compile_packet(review_root, archive, reviewed_form, compiler, integrated):
    review = read_pinned_review(review_root / "review")
    pages = json.loads(review["page-review.json"])
    preview_files = {name for name in review if name.startswith("pages/")}
    require(len(pages) == len(preview_files) == 69 and {page["preview"] for page in pages} == preview_files,
            "The retained preview roster changed")
    native_bytes = read_native_form(archive)
    native = native_bytes.decode("utf-8")
    reviewed = pinned(reviewed_form.read_bytes(), REVIEWED_FORM_SHA, "prior review template").decode("utf-8")
    source_text = json.loads(pinned((review_root / "SOURCE_TEXT.json").read_bytes(), SOURCE_TEXT_SHA, "source text"))
    compiler_sha = source_text["source_form_compiler_sha256"]
    compiler_bytes = pinned(compiler.read_bytes(), compiler_sha, "review text-span compiler")
    localizer = {"__file__": str(compiler), "__name__": "retained_form_localizer"}
    exec(compile(compiler_bytes, str(compiler), "exec"), localizer)
    require(set(source_text["form_keys"]) == localizer["REQUIRED"], "Retained form key set changed")
    native_form, spans = native_text_spans(localizer, reviewed, native)
    packs = load_packs(review_root, integrated, source_text["strings"])

    files = {"FORM-en.private.html": native_bytes}
    drafts = []
    for page in pages:
        locale, country, language, preview_file = (page[key] for key in ("locale", "country", "language", "preview"))
        route = f"/off-plan-dubai-{locale.lower()}/"
        language_code, locale_country = locale.rsplit("-", 1)
        expected_language = locale if locale in {"zh-Hant-HK", "zh-Hant-TW"} else language_code
        require(LOCALE.fullmatch(locale) and language == expected_language and locale_country == country
                and country not in {"BD", "PK"}
                and preview_file == f"pages/{country.lower()}/{locale}.html" and page["proposed_wordpress_path"] == route,
                f"The retained route identity changed: {locale}")
        pack_source, pack_sha, pack = packs[language]
        direction, strings = pack["direction"], pack["strings"]
        preview = review[preview_file]
        prove_preview(localizer, reviewed, preview, locale, direction, strings)
        if country in RELEASE_COUNTRIES:
            continue

        template_file = "FORM-en.private.html"
        protected_sha = template_text = None
        replacements = 0
        if language != "en":
            localized, replacements = translate_spans(native_form, spans, strings)
            direction_attr = ' dir="rtl"' if direction == "rtl" else ""
            root = f'<html lang="{locale}"{direction_attr}>'
            overlay = native.replace(native_form, localized, 1).replace(ROOT, root, 1).encode("utf-8")
            template_file = f"FORM-{locale}.private.html"
            files[template_file] = overlay
            protected_sha = digest(GUARD + overlay)
            template_text = {key: strings["template." + key] for key in localizer["TEMPLATE_KEYS"]}
            template_text["privacy_notice"] = strings["page.privacy_notice"]

        drafts.append({
            "locale": locale,
            "country": country,
            "path": route,
            "language": language,
            "direction": direction,
            "preview_file": preview_file,
            "preview_sha256": digest(preview),
            "language_pack_source": pack_source,
            "language_pack_sha256": pack_sha,
            "template_file": template_file,
            "template_sha256": digest(files[template_file]),
            "protected_template_sha256": protected_sha,
            "localized_text_spans": replacements,
            "template_text": template_text,
        })

    require(len(drafts) == len({row["locale"] for row in drafts}) == 59 and len(files) == 30
            and len({row["country"] for row in drafts}) == 30, "Additional native form roster changed")
    manifest = {
        "schema": SCHEMA,
        "scope": SCOPE,
        "sources": {
            "review_manifest_sha256": REVIEW_MANIFEST_SHA256,
            "source_text_sha256": SOURCE_TEXT_SHA,
            "native_archive_sha256": ARCHIVE_SHA,
            "native_member": NATIVE_MEMBER,
            "native_member_sha256": NATIVE_FORM_SHA,
            "reviewed_form_sha256": REVIEWED_FORM_SHA,
            "text_spans_compiler_sha256": compiler_sha,
            "language_pack_inventory_sha256": PACK_INVENTORY_SHA,
            "guard_prefix_sha256": digest(GUARD),
        },
        "limitations": LIMITATIONS,
        "source_previews": len(pages),
        "withheld_previews": len(pages) - len(drafts),
        "drafts": drafts,
    }
    files[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files, manifest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--review-root", required=True, type=Path, help="retained review, source text, and raw packs")
    parser.add_argument("--archive", required=True, type=Path, help="exact native forward ZIP or its pinned review kit")
    parser.add_argument("--reviewed-form", required=True, type=Path, help="prior off-plan source template used by the review")
    parser.add_argument("--text-spans-compiler", required=True, type=Path, help="pinned retained compile_form.py")
    parser.add_argument("--integrated-packs", required=True, type=Path, help="retained translations supplying en, de, fr, and zh-Hant-TW")
    parser.add_argument("--out", required=True, type=Path, help="private packet directory")
    parser.add_argument("--verify", action="store_true", help="recompute and compare without writing")
    args = parser.parse_args()
    source, output = args.review_root.resolve(), args.out.resolve()
    try:
        require(not output.is_relative_to(source), "Write the packet outside the retained review directory")
        files, manifest = compile_packet(source, args.archive, args.reviewed_form, args.text_spans_compiler,
                                         args.integrated_packs)
        if args.verify:
            require({path.name for path in output.iterdir()} == files.keys(), "Native overlay packet inventory changed")
            for name, data in files.items():
                require((output / name).read_bytes() == data, f"Native overlay packet file changed: {name}")
        else:
            output.mkdir(parents=True)
            for name, data in files.items():
                with (output / name).open("xb") as target:
                    target.write(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"verified": args.verify, "source_previews": manifest["source_previews"],
                      "withheld_previews": manifest["withheld_previews"], "drafts": len(manifest["drafts"]),
                      "templates": len(files) - 1, "manifest_sha256": digest(files[MANIFEST])}))


if __name__ == "__main__":
    main()
