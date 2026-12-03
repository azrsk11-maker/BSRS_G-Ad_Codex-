"""Build the held paid-locale receipt recovery overlay and exact inverse."""

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from io import BytesIO
import json
from pathlib import Path
from runpy import run_path
import subprocess
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "prepare-regional-receipt-review.py"))
absolute_path, digest, read_pinned, verify, verify_tree = (
    common[key] for key in ("absolute_path", "digest", "read_pinned", "verify", "verify_tree")
)
ARCHIVE_SHA = common["ARCHIVE_SHA"]
REGIONAL_MANIFEST_SHA = "359653f3edc70f29c9e6c933a24ac34b419ce7a702f82d8bedf65e9e89467994"
MOUNT = common["MOUNT"]
ROLLBACK = common["ROLLBACK"]
HANDLER = common["SIDECAR"] + common["SHARED"] + common["REGIONAL_HANDLER"]
HANDLER_SHA = "18dd6f47b9a03b37eecdbbd6c00ad655e864871099eff261f5a0451a0a4f2449"
PARENT, PRESENTATION = common["PARENT"], common["PRESENTATION"]
LOCALES = {
    "de-DE": "/off-plan-dubai-de-de/", "en-DE": "/off-plan-dubai-en-de/",
    "en-FR": "/off-plan-dubai-en-fr/", "en-TW": "/off-plan-dubai-en-tw/",
}
CLIENTS = {locale: f"assets/{locale}/lead-regional-receipt-recovery.js" for locale in LOCALES}
DERIVED = {
    PARENT: "2c598ff891a416afa93d4db41926731e4d29dd3bd94b9c40d37eb9734805f8d4",
    PRESENTATION: "4d427a9e81df16bc55f0c8cc1152bee49c9e22ee6260e51e17b59002c0505822",
    CLIENTS["de-DE"]: "be1edc73e8fbb6dc21af971cc81bf18a729e59d83181c859231b212b180acf37",
    CLIENTS["en-DE"]: "199e94c5b2d28e4e2c5e4717683610b6c76ea1b9800556624b9719a7016909b4",
    CLIENTS["en-FR"]: "ffa0f7c9d345ad2c3f67ea719116d7f7a183a96fe01396821a4994167cf3be4e",
    CLIENTS["en-TW"]: "60890a232696da061e989c723a763d76a337089bbf9b4081b3ecce4f239bcaf3",
}
PAID_OPT_IN = "BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED"
NODE = """
import {readFileSync} from 'node:fs';
import {buildPaidLocaleReceiptMountCandidate} from './build-paid-locale-receipt-mount-candidate.mjs';
import {buildRegionalReceiptClientCandidate} from './build-regional-receipt-client-candidate.mjs';
const {parent, presentation, clients} = JSON.parse(readFileSync(0, 'utf8'));
const bytes = value => Buffer.from(value, 'base64');
const output = {...buildPaidLocaleReceiptMountCandidate({parent: bytes(parent), presentation: bytes(presentation)})};
for (const [locale, source] of Object.entries(clients)) {
  output[locale] = buildRegionalReceiptClientCandidate(bytes(source), locale);
}
process.stdout.write(JSON.stringify(Object.fromEntries(
  Object.entries(output).map(([name, content]) => [name, Buffer.from(content).toString('base64')])
)));
"""


def build(archive_path, regional_path):
    stock = read_pinned(absolute_path(archive_path), ARCHIVE_SHA)
    regional = absolute_path(regional_path)
    manifest = json.loads(read_pinned(regional / "MANIFEST.json", REGIONAL_MANIFEST_SHA))
    verify_tree(regional, manifest["files"].keys() | {"MANIFEST.json"})
    previous = {name: read_pinned(regional / name, pin) for name, pin in manifest["files"].items()}
    with ZipFile(BytesIO(stock)) as archive:
        localized = archive.read("bsre-enquiries/assets/de-DE/lead.js")
        english = archive.read("bsre-enquiries/assets/lead.js")
    encode = lambda value: b64encode(value).decode("ascii")
    inputs = {
        "parent": encode(previous[MOUNT + PARENT]), "presentation": encode(previous[MOUNT + PRESENTATION]),
        "clients": {locale: encode(localized if locale == "de-DE" else english) for locale in LOCALES},
    }
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE], cwd=HERE, check=True, timeout=15, capture_output=True,
        input=json.dumps(inputs).encode("ascii"),
    )
    outputs = json.loads(result.stdout)
    names = {"parent": PARENT, "presentation": PRESENTATION, **CLIENTS}
    if outputs.keys() != names.keys():
        raise ValueError("Paid-locale derivation returned an unexpected roster")
    mount = {names[name]: b64decode(content, validate=True) for name, content in outputs.items()}
    if {name: digest(content) for name, content in mount.items()} != DERIVED:
        raise ValueError("Review output differs from the pinned paid-locale candidates")
    files = {MOUNT + name: content for name, content in mount.items()}
    files[HANDLER] = read_pinned(HERE / common["REGIONAL_HANDLER"], HANDLER_SHA)
    files[ROLLBACK + PARENT] = previous[MOUNT + PARENT]
    files[ROLLBACK + PRESENTATION] = previous[MOUNT + PRESENTATION]
    files["rollback/" + HANDLER.removeprefix("review/")] = previous[HANDLER]
    receipt = {
        "schema": "bsre.offplan.paid-locale-receipt-recovery-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "scope": LOCALES,
        "input_sha256": {"wordpress_archive": ARCHIVE_SHA, "regional_review_manifest": REGIONAL_MANIFEST_SHA},
        "files": {name: digest(content) for name, content in files.items()},
        "review_opt_in": PAID_OPT_IN,
        "rollback": {
            "disable_mount": PAID_OPT_IN,
            "restore_plugin_members": [PARENT, PRESENTATION],
            "restore_sidecar_member": common["SHARED"] + common["REGIONAL_HANDLER"],
            "remove_new_locale_assets": list(CLIENTS.values()),
            "retain": ["UAE and intake-only regional opt-ins", "shared loaders", "accepted receipts", "receiver"],
        },
    }
    files["MANIFEST.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    parser.add_argument("regional_review", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, args.regional_review)
        if args.verify:
            verify(args.output, files)
        else:
            args.output.mkdir()
            for name, content in files.items():
                path = args.output / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(content)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
