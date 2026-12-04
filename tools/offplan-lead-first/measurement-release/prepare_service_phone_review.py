"""Create a reversible four-template phone validation review from the pinned website candidate."""

import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from pack_plugin_review import digest, valid_member


BASE_DIGEST = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
PLUGIN_PREFIX = "bsre-enquiries/"
PHONES = {
    "templates/source/let.html": "f10999b657d5f15c27e29a891361f6efc936766bd612fcdfcde14f6c9b18c08e",
    "templates/source/rent.html": "e33e28ce93b742b757de41899e68841e3b3425dc28b0a5955486372aec49e947",
    "templates/source/resale.html": "7419cbd288b4b9331e231afde6709eb26487f417f1e9732334774cb500de3172",
    "templates/source/sell.html": "529d786aafa48cd85a66e05ca43f9997c48c90318051131fc3842efdc4bc50a0",
}
BEFORE = b'pattern="[+0-9() .-]{7,35}"'
AFTER = rb'pattern="[+0-9\(\) .\-]{7,35}"'


def replace_pattern(template):
    if template.count(BEFORE) != 1 or AFTER in template:
        raise ValueError("Expected one original phone pattern")
    return template.replace(BEFORE, AFTER, 1)


def build_review(data):
    if digest(data) != BASE_DIGEST:
        raise ValueError("Expected the exact held website review archive")

    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        paths = [name.removeprefix(PLUGIN_PREFIX) for name in names]
        if (len(names) != 62 or len({path.casefold() for path in paths}) != 62
                or any(not name.startswith(PLUGIN_PREFIX) or not valid_member(path)
                       for name, path in zip(names, paths)) or not PHONES.keys() <= set(paths)):
            raise ValueError("Unexpected website review archive roster")
        members = {path: archive.read(name) for name, path in zip(names, paths)}

    outputs = {}
    for path, expected in PHONES.items():
        original = members[path]
        if digest(original) != expected:
            raise ValueError(f"Unexpected original template bytes for {path}")
        outputs[f"review/{path}"] = replace_pattern(original)
        outputs[f"rollback/{path}"] = original
    manifest = {
        "schema": "bsre.native-service-phone-review.v1",
        "base_archive_sha256": BASE_DIGEST,
        "installable": False,
        "deployment_authorized": False,
        "files": {name: digest(value) for name, value in outputs.items()},
        "unchanged_members": {path: digest(value) for path, value in members.items() if path not in PHONES},
    }
    return outputs | {"MANIFEST.json": (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()}


def verify_review(output, files):
    entries = list(output.rglob("*"))
    if any(path.is_symlink() for path in entries):
        raise ValueError("Unexpected symbolic link in review output")
    inventory = {path.relative_to(output).as_posix() for path in entries if path.is_file()}
    if inventory != files.keys() or any((output / name).read_bytes() != data for name, data in files.items()):
        raise ValueError("The service phone review output does not match the exact build")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_zip", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build_review(args.base_zip.read_bytes())
        if args.verify:
            verify_review(args.output, files)
        else:
            args.output.mkdir(parents=True)
            for name, data in files.items():
                target = args.output / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(data)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"manifest_sha256": digest(files["MANIFEST.json"]), "deployment_authorized": False}))


if __name__ == "__main__":
    main()
