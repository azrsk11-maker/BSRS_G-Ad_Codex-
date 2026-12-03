"""Build or verify the private commercial type extension and exact inverse members."""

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
    common[name] for name in ("absolute_path", "digest", "read_pinned", "verify", "verify_tree")
)
ARCHIVE = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
STACK = "f4bcdcbd04e4152cdc5567c3cc7e76a71bb148f05a0785a40df13ccbd3866c8f"
MEMBERS = {
    "protocol": "wordpress-plugin/includes/protocol.php",
    "parent": "wordpress-plugin/includes/parent-isolation.php",
    "receiver": "receiver/Code.gs",
}
NODE = """
import {readFileSync} from 'node:fs';
import {buildCommercialProtocol,buildCommercialParent,buildCommercialReceiver} from './build-commercial-property-review.mjs';
const original = JSON.parse(readFileSync(0, 'utf8'));
const build = {protocol:buildCommercialProtocol, parent:buildCommercialParent, receiver:buildCommercialReceiver};
const next = Object.fromEntries(Object.entries(original).map(([name, bytes]) =>
  [name, Buffer.from(build[name](Buffer.from(bytes, 'base64'))).toString('base64')]));
process.stdout.write(JSON.stringify(next));
"""


def build(archive_path, stack_directory):
    stack = absolute_path(stack_directory)
    prior = json.loads(read_pinned(stack / "MANIFEST.json", STACK))
    verify_tree(stack, prior["files"].keys() | {"MANIFEST.json"})
    if prior["installable"] is not False or prior["deployment_authorized"] is not False:
        raise ValueError("Expected the exact held WordPress and receipt stack")
    reviewed = {name: read_pinned(stack / name, pin) for name, pin in prior["files"].items()}
    with ZipFile(BytesIO(read_pinned(absolute_path(archive_path), ARCHIVE))) as archive:
        protocol = archive.read("bsre-enquiries/includes/protocol.php")
    previous = {"protocol": protocol, **{name: reviewed["review/" + MEMBERS[name]] for name in ("parent", "receiver")}}
    if any(digest(contents) != prior["combined_roster"][MEMBERS[name]] for name, contents in previous.items()):
        raise ValueError("Three-member preimage differs from the held stack roster")
    encoded = json.dumps({name: b64encode(contents).decode() for name, contents in previous.items()}).encode()
    result = subprocess.run(["node", "--input-type=module", "-e", NODE], input=encoded, cwd=HERE,
                            capture_output=True, timeout=15, check=True)
    replacement = json.loads(result.stdout)
    if replacement.keys() != previous.keys():
        raise ValueError("Commercial derivation emitted an unexpected member set")
    files = {"review/" + path: b64decode(replacement[name], validate=True) for name, path in MEMBERS.items()}
    files.update({"rollback/" + path: previous[name] for name, path in MEMBERS.items()})
    receipt = {
        "schema": "bsre.commercial-property-review.v1", "installable": False, "deployment_authorized": False,
        "roles": ["resale", "tenant"], "wire_version": 1, "lead_columns": 26,
        "input_sha256": {"wordpress_archive": ARCHIVE, "receipt_stack_manifest": STACK},
        "files": {path: digest(contents) for path, contents in files.items()},
        "flags": {"wordpress_options": "BSRE_COMMERCIAL_OPTIONS_ENABLED", "receiver_intake": "COMMERCIAL_INTAKE_ENABLED"},
        "rollback": {"first": "Disable native options and fresh commercial receiver intake while retaining both decoders.",
                     "preserve": "Existing rows, queued mail, exact receipt retries and status lookups.",
                     "restore_files_when": "Use the exact inverse only after reconciling outstanding commercial receipts."},
    }
    files["MANIFEST.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    parser.add_argument("receipt_stack", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, args.receipt_stack)
        if args.verify:
            verify(args.output, files)
        else:
            args.output.mkdir()
            for path, data in files.items():
                destination = args.output / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as stream:
                    stream.write(data)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
