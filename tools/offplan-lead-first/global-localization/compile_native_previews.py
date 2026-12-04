"""Attach pinned native form overlays to isolated, authenticated WordPress draft previews."""

from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from compile_native_drafts import LOCALE, MANIFEST_NAME as EDITOR_NAME, RELEASE_COUNTRIES, digest, require
from compile_native_forms import ARCHIVE_SHA, GUARD, MANIFEST as FORMS_NAME, NATIVE_FORM_SHA, pinned


EDITOR_SHA = "d056af62b623eaed535eb0d1acccaec2c5d00094ca1030de35423308b21c8490"
FORMS_SHA = "1d94022abc7714f349d9c6b1636daf0b859fa869a5d2537c4fd5497b53dd12c9"
MANIFEST = "ISOLATED-NATIVE-PREVIEWS.private.json"
TEXT_KEYS = {"live_note", "preview", "preview_legend", "privacy_after", "privacy_before", "privacy_link", "privacy_notice",
             "unavailable"}


def replace_one(data, old, new):
    require(data.count(old) == 1, "The pinned native PHP attachment point changed")
    return data.replace(old, new)


def pinned_child(parent, name, expected):
    file = parent / name
    require(file.is_file() and not file.is_symlink() and file.resolve().parent == parent.resolve(),
            "Expected one regular, packet-owned member")
    return pinned(file.read_bytes(), expected, name)


def attach(editor_root, form_root, archive):
    editor = json.loads(pinned_child(editor_root, EDITOR_NAME, EDITOR_SHA))["drafts"]
    forms = json.loads(pinned_child(form_root, FORMS_NAME, FORMS_SHA))["drafts"]
    keys = lambda rows: [(row["locale"], row["path"]) for row in rows]
    require(keys(editor) == keys(forms) and len(set(keys(forms))) == len(forms) == 59,
            "The editor and form route identities must match exactly")
    files, routes, registry, allowed = {}, [], [], []
    for draft, form in zip(editor, forms, strict=True):
        locale, route, country = (form[key] for key in ("locale", "path", "country"))
        require(LOCALE.fullmatch(locale) and route == f"/off-plan-dubai-{locale.lower()}/"
                and country == locale.rsplit("-", 1)[-1] and country not in RELEASE_COUNTRIES | {"BD", "PK"},
                "Unexpected locale or launch-market overlap")
        pinned_child(editor_root, draft["editor_body_file"], draft["editor_body_sha256"])
        title_sha = digest(draft["editor_title"].encode("utf-8"))
        require(title_sha == draft["editor_title_sha256"], "Unbound draft title")
        template = pinned_child(form_root, form["template_file"], form["template_sha256"])
        localized = form["language"] != "en"
        direction = form["direction"]
        require(direction in {"ltr", "rtl"}, "Unexpected form direction")
        if localized:
            require(digest(GUARD + template) == form["protected_template_sha256"], "Unbound protected source")
            html_root = f'<html lang="{locale}"' + (' dir="rtl">' if direction == "rtl" else '>')
            text = form["template_text"]
            text_data = json.dumps(text, ensure_ascii=False).encode("utf-8")
            require(template.startswith(b"<!DOCTYPE html>\n" + html_root.encode() + b"\n") and len(template) <= 40000
                    and set(text) == TEXT_KEYS and all(isinstance(v, str) and v for v in text.values())
                    and len(text_data) <= 4096, "Variant exceeds the native renderer contract")
            member = f"off-plan.{locale}.php"
            allowed.append(f"'{member}'")
            files[f"templates/source/{member}"] = GUARD + template
            files[f"templates/offplan-locales/{locale}.json"] = text_data
        else:
            require(direction == "ltr" and digest(template) == NATIVE_FORM_SHA, "English must use the stock form")
        routes.append({"locale": locale, "path": route, "direction": direction, "localized": localized})
        registry.append(f"    '{route}' => ['locale' => '{locale}', 'localized' => {str(localized).lower()},"
                        f" 'title_sha256' => '{title_sha}', 'body_sha256' => '{draft['editor_body_sha256']}'],")

    require(len(allowed) == 29 and len({row["path"] for row in routes}) == 59, "Unexpected preview roster")
    with ZipFile(BytesIO(pinned(archive.read_bytes(), ARCHIVE_SHA, "native forward archive"))) as package:
        def original(member):
            return package.read(f"bsre-enquiries/includes/{member}").decode("utf-8")

        country = original("offplan-country-pages.php")
        country = replace_one(country, "const OFFPLAN_COUNTRY_PATHS = [",
                              "require_once __DIR__ . '/offplan-global-draft-review.php';\n\nconst OFFPLAN_COUNTRY_PATHS = [")
        country = replace_one(country, "        $path = array_search(managed_native_page_id($match[1]), offplan_country_page_ids(), true);",
                              "        $id = managed_native_page_id($match[1]);\n"
                              "        $path = array_search($id, offplan_country_page_ids(), true);\n"
                              "        if ($path === false) return offplan_global_review_scope($id);")
        country = replace_one(country, "function offplan_country_binding(array $scope, array $held): array {",
                              "function offplan_country_binding(array $scope, array $held): array {\n"
                              "    if (($scope['global_draft_review'] ?? false) === true) return offplan_global_review_binding($scope, $held);")
        variant = replace_one(original("offplan-variant.php"), "    $files = offplan_variant_files($locale);",
                              "    $files = ($binding['scope']['global_draft_review'] ?? false) === true\n"
                              "        ? offplan_global_review_variant_files($binding) : offplan_variant_files($locale);")
        protected = replace_one(original("offplan-protected-source.php"), "'off-plan.hi-IN.php'], true)",
                                "'off-plan.hi-IN.php', " + ", ".join(allowed) + "], true)")

    helper = Path(__file__).with_name("isolated-draft-preview.php").read_text(encoding="utf-8")
    helper = replace_one(helper, "/* REVIEW_DRAFT_REGISTRY */",
                         "const OFFPLAN_GLOBAL_DRAFT_REVIEW = [\n" + "\n".join(registry) + "\n];")
    for member, source in (("offplan-country-pages.php", country), ("offplan-variant.php", variant),
                           ("offplan-protected-source.php", protected), ("offplan-global-draft-review.php", helper)):
        files[f"includes/{member}"] = source.encode("utf-8")
    manifest = {"schema": "bsre.offplan.isolated-native-preview.v1", "installable": False, "deployment_authorized": False,
                "archive_sha256": ARCHIVE_SHA, "editor_manifest_sha256": EDITOR_SHA, "form_manifest_sha256": FORMS_SHA,
                "drafts": routes, "files": {name: digest(raw) for name, raw in sorted(files.items())}}
    files[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    for path in ("editor-packet", "form-packet", "archive", "out"):
        parser.add_argument(f"--{path}", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    output = args.out.resolve()
    try:
        require(all(not output.is_relative_to(path.resolve()) for path in (args.editor_packet, args.form_packet)),
                "Use an output directory outside the retained packets")
        files = attach(args.editor_packet, args.form_packet, args.archive)
        if args.verify:
            require({item.relative_to(output).as_posix() for item in output.rglob("*") if item.is_file()} == files.keys(),
                    "Isolated preview packet inventory changed")
            for name, data in files.items():
                require((output / name).read_bytes() == data, f"Preview packet member changed: {name}")
        else:
            output.mkdir(parents=True)
            for name, data in files.items():
                destination = output / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as stream:
                    stream.write(data)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"verified": args.verify, "drafts": 59, "manifest_sha256": digest(files[MANIFEST])}))


if __name__ == "__main__":
    main()
