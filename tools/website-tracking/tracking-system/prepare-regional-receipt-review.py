"""Derive and verify the held regional WordPress delta over the exact UAE review."""

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from os.path import abspath
from pathlib import Path, PurePosixPath
import subprocess
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ARCHIVE_SHA = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
UAE_MANIFEST_SHA = "b492cbfa7c12209222901462cd31d819832229bb6e014e67ea9f8c9b969f52fb"
MAX_INPUT_BYTES = 2_000_000
MOUNT = "review/wordpress-plugin/"
ROLLBACK = "rollback/wordpress-plugin/"
SIDECAR = "review/wordpress-sidecar/"
SHARED = "bsre-uae-receipt-recovery/"
REGIONAL_LOADER = "bsre-regional-receipt-recovery.php"
REGIONAL_HANDLER = "regional-receipt-recovery-wordpress.php"
REGIONAL_OPT_IN = "BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED"
PARENT = "includes/parent-isolation.php"
PRESENTATION = "includes/presentation.php"
MOUNT_PREIMAGES = {
    PARENT: "263752bf8a79e8c317a9af3a8cb5b1dd4c70480225e8c3619143ef6ce4b4a3a2",
    PRESENTATION: "8c1e03f99c1719ecf2e5c214d41ccef976daba978a9cd959dc40e83739e5bb3a",
}
LOCALES = {
    "fr-FR": "/off-plan-dubai-fr-fr/",
    "zh-Hant-TW": "/off-plan-dubai-zh-hant-tw/",
}
CLIENTS = {locale: f"assets/{locale}/lead-regional-receipt-recovery.js" for locale in LOCALES}
DERIVED = {
    PARENT: "a91832a572f4c548e9396d8ae25e559251022a7f4061cc2ec0b79944fbdb264e",
    PRESENTATION: "3a81dc99250cdc54e9c67ee904cf8e3c4d55ee797ac4585971208d0a5e757f84",
    CLIENTS["fr-FR"]: "20b42b8eabd247b6d48b31465e05de6d61667519d5ae6366312c456a4a6ae592",
    CLIENTS["zh-Hant-TW"]: "edb43d48c35c20b3f2eaafefa91d4933429c5f08f093ca601d1a63c3d10b0af7",
}
SIDECAR_PINS = {
    REGIONAL_LOADER: "9727d4fc616fb2d19d48ee703b395ae9c95cb5ac617b90c2dca38a4e5a44d5c9",
    REGIONAL_HANDLER: "56bcf9dbfe835ae9a6b5e43489dc5f65474a56def2a8cda26441699720e32091",
}
NODE = """
import {readFileSync} from 'node:fs';
import {buildRegionalReceiptMountCandidate} from './build-regional-receipt-mount-candidate.mjs';
import {buildRegionalReceiptClientCandidate} from './build-regional-receipt-client-candidate.mjs';

const inputs = JSON.parse(readFileSync(0, 'utf8'));
const bytes = key => Buffer.from(inputs[key], 'base64');
const mount = buildRegionalReceiptMountCandidate({parent: bytes('parent'), presentation: bytes('presentation')});
const outputs = {...mount};
for (const locale of ['fr-FR', 'zh-Hant-TW']) {
  outputs[locale] = buildRegionalReceiptClientCandidate(bytes(locale), locale);
}
process.stdout.write(JSON.stringify(Object.fromEntries(
  Object.entries(outputs).map(([key, value]) => [key, Buffer.from(value).toString('base64')])
)));
"""


def digest(content):
    return sha256(content).hexdigest()


def absolute_path(value):
    # Remove relative path components before Windows evaluates the length of nested members.
    return Path(abspath(value))


def is_link(path):
    return path.is_symlink() or path.is_junction()


def read_pinned(path, expected):
    if is_link(path) or not path.is_file():
        raise ValueError(f"Expected a regular input file for {path.name}")
    with path.open("rb") as stream:
        content = stream.read(MAX_INPUT_BYTES + 1)
    if len(content) > MAX_INPUT_BYTES or digest(content) != expected:
        raise ValueError(f"Unexpected input bytes for {path.name}")
    return content


def verify_tree(root, names):
    expected = {PurePosixPath(name) for name in names}
    expected_dirs = {parent for name in expected for parent in name.parents}
    observed = set()
    remaining = [(root, PurePosixPath("."))]
    while remaining:
        directory, relative = remaining.pop()
        if is_link(directory) or not directory.is_dir() or relative not in expected_dirs:
            raise ValueError(f"Review directory {root.name} contains a link or unexpected directory at {relative}")
        for path in directory.iterdir():
            name = relative / path.name
            if is_link(path):
                raise ValueError(f"Review directory {root.name} contains a link at {name}")
            if path.is_dir():
                remaining.append((path, name))
            elif path.is_file() and name in expected:
                observed.add(name)
            else:
                raise ValueError(f"Review directory {root.name} contains an unexpected member at {name}")
    if observed != expected:
        raise ValueError(f"Review directory {root.name} is missing an expected member")


def read_uae_mount(directory):
    if is_link(directory) or not directory.is_dir():
        raise ValueError("Expected a regular UAE review directory")
    manifest = json.loads(read_pinned(directory / "MANIFEST.json", UAE_MANIFEST_SHA))
    files = manifest["files"]
    verify_tree(directory, files.keys() | {"MANIFEST.json"})
    if manifest["input_sha256"]["wordpress_archive"] != ARCHIVE_SHA or any(
        files[MOUNT + member] != pin for member, pin in MOUNT_PREIMAGES.items()
    ):
        raise ValueError("UAE review lineage differs from the pinned composition inputs")
    verified = {name: read_pinned(directory / name, pin) for name, pin in files.items()}
    return {member: verified[MOUNT + member] for member in MOUNT_PREIMAGES}


def build(stock_zip, uae_review):
    stock = read_pinned(absolute_path(stock_zip), ARCHIVE_SHA)
    preimages = read_uae_mount(absolute_path(uae_review))
    with ZipFile(BytesIO(stock)) as archive:
        clients = {locale: archive.read(f"bsre-enquiries/assets/{locale}/lead.js") for locale in LOCALES}
    inputs = {"parent": preimages[PARENT], "presentation": preimages[PRESENTATION], **clients}
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE], cwd=HERE, check=True, timeout=15, capture_output=True,
        input=json.dumps({key: b64encode(content).decode("ascii") for key, content in inputs.items()}).encode("ascii"),
    )
    derived = json.loads(result.stdout)
    keys = {"parent": PARENT, "presentation": PRESENTATION, **CLIENTS}
    if derived.keys() != keys.keys():
        raise ValueError("Regional derivation returned an unexpected roster")
    mount = {keys[key]: b64decode(encoded, validate=True) for key, encoded in derived.items()}
    if {name: digest(content) for name, content in mount.items()} != DERIVED:
        raise ValueError("Review output differs from the pinned regional candidates")

    sidecar_paths = (REGIONAL_LOADER, SHARED + REGIONAL_HANDLER)
    files = {MOUNT + member: content for member, content in mount.items()}
    files[SIDECAR + sidecar_paths[0]] = read_pinned(HERE / REGIONAL_LOADER, SIDECAR_PINS[REGIONAL_LOADER])
    files[SIDECAR + sidecar_paths[1]] = read_pinned(HERE / REGIONAL_HANDLER, SIDECAR_PINS[REGIONAL_HANDLER])
    files.update({ROLLBACK + member: content for member, content in preimages.items()})
    manifest = {
        "schema": "bsre.offplan.regional-receipt-recovery-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "scope": LOCALES,
        "input_sha256": {"wordpress_archive": ARCHIVE_SHA, "uae_review_manifest": UAE_MANIFEST_SHA},
        "files": {name: digest(content) for name, content in files.items()},
        "wordpress_review": {
            "mount_opt_in": REGIONAL_OPT_IN,
            "replace_plugin_members": list(MOUNT_PREIMAGES),
            "add_plugin_members": list(CLIENTS.values()),
            "add_sidecar_members": list(sidecar_paths),
        },
        "wordpress_rollback": {
            "disable_mount": REGIONAL_OPT_IN,
            "restore_plugin_members": list(MOUNT_PREIMAGES),
            "remove_plugin_members": list(CLIENTS.values()),
            "remove_sidecar_members": list(sidecar_paths),
            "retain": ["UAE mount and opt-in", "shared UAE sidecar and receipt-status setting", "receipt rows", "receiver"],
        },
    }
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def verify(output, files):
    output = absolute_path(output)
    verify_tree(output, files)
    for name, expected in files.items():
        path = output / name
        if path.stat().st_size != len(expected) or path.read_bytes() != expected:
            raise ValueError(f"Review directory differs from the exact derivation for {name}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    parser.add_argument("uae_review", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, args.uae_review)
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
