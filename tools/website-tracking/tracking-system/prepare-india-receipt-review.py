"""Build and verify the held India English receipt recovery overlay and inverse."""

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
PAID_MANIFEST_SHA = "492d8b6bc88daa42d0b47c88a824311fc3cedebf6cb96a4b154b1c7cb136b0f2"
MOUNT, ROLLBACK, SIDECAR, SHARED = (common[key] for key in ("MOUNT", "ROLLBACK", "SIDECAR", "SHARED"))
INPUT_ARCHIVE = {
    "plugin": "bsre-enquiries.php",
    "consent": "includes/consent.php",
    "store": "includes/consent-store.php",
    "client": "assets/en-IN/lead.js",
}
INPUT_PAID = {"parent": common["PARENT"], "presentation": common["PRESENTATION"]}
OUTPUT = INPUT_ARCHIVE | INPUT_PAID | {"client": "assets/en-IN/lead-india-receipt-recovery.js"}
DERIVED = {
    "plugin": "a9bfdb5bdc6f5ba9eb325f8f96a08f5b85b6f0ec139f771d9cef9820bb31bd3c",
    "consent": "315c82d4cd1ff6f30de9ea61c264f7c9f4b7c6abf9f87ad2f73c6954e9a5117c",
    "store": "d8929e032b5b34168a7182a28d166356c668f00aada1860943e0c7e003768938",
    "parent": "451962e0062d659e89b06912181306fb64e8030b547f7439b01aa4d0626c83e6",
    "presentation": "62b22ddf4ef8d7dbbfb322705d7e78b4b08b92dfbe18ba0573dc53bb177ce079",
    "client": "7f3c84e0a69e38db401e6d579cc50ab628d16d1734be1afb24b0d863ffdde56b",
}
LOADER = "bsre-india-receipt-recovery.php"
HANDLER = "india-receipt-recovery-wordpress.php"
NEW_SIDECAR = {
    LOADER: ("", "9ba2a0f7df9c830df91fc9a0a31aa369cdef458d6abbf561604d029306584dfc"),
    HANDLER: (SHARED, "d9b6a32021432ed7ef59834dba8def7729323822ebe1cfa09f5e1bc72c13027a"),
}
NODE = """
import {readFileSync} from 'node:fs';
import {buildIndiaReceiptIntakeCandidate} from './build-india-receipt-intake-candidate.mjs';
import {buildIndiaReceiptMountCandidate} from './build-india-receipt-mount-candidate.mjs';
import {buildIndiaReceiptClientCandidate} from './build-india-receipt-client-candidate.mjs';
const values = JSON.parse(readFileSync(0, 'utf8'));
const input = Object.fromEntries(Object.entries(values).map(([name, raw]) => [name, Buffer.from(raw, 'base64')]));
const output = {
  ...buildIndiaReceiptIntakeCandidate(input), ...buildIndiaReceiptMountCandidate(input),
  client: buildIndiaReceiptClientCandidate(input.client),
};
process.stdout.write(JSON.stringify(Object.fromEntries(
  Object.entries(output).map(([name, content]) => [name, Buffer.from(content).toString('base64')])
)));
"""


def build(archive_path, paid_path):
    stock = read_pinned(absolute_path(archive_path), ARCHIVE_SHA)
    paid = absolute_path(paid_path)
    manifest = json.loads(read_pinned(paid / "MANIFEST.json", PAID_MANIFEST_SHA))
    verify_tree(paid, manifest["files"].keys() | {"MANIFEST.json"})
    previous = {name: read_pinned(paid / name, pin) for name, pin in manifest["files"].items()}
    with ZipFile(BytesIO(stock)) as archive:
        inputs = {key: archive.read("bsre-enquiries/" + name) for key, name in INPUT_ARCHIVE.items()}
    inputs.update({key: previous[MOUNT + name] for key, name in INPUT_PAID.items()})
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE], cwd=HERE, check=True, timeout=15, capture_output=True,
        input=json.dumps({key: b64encode(raw).decode("ascii") for key, raw in inputs.items()}).encode("ascii"),
    )
    decoded = {key: b64decode(raw, validate=True) for key, raw in json.loads(result.stdout).items()}
    if {key: digest(raw) for key, raw in decoded.items()} != DERIVED:
        raise ValueError("Review output differs from the pinned India candidates")
    files = {MOUNT + OUTPUT[key]: raw for key, raw in decoded.items()}
    restores = {key: raw for key, raw in inputs.items() if key != "client"}
    files.update({ROLLBACK + OUTPUT[key]: raw for key, raw in restores.items()})
    for name, (prefix, pin) in NEW_SIDECAR.items():
        files[SIDECAR + prefix + name] = read_pinned(HERE / name, pin)
    receipt = {
        "schema": "bsre.offplan.india-english-receipt-recovery-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "scope": "https://blackswanrealestate.ae/off-plan-dubai-en-in/",
        "input_sha256": {"wordpress_archive": ARCHIVE_SHA, "paid_locale_review_manifest": PAID_MANIFEST_SHA},
        "files": {name: digest(raw) for name, raw in files.items()},
        "review_opt_in": "BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED",
        "rollback": {
            "restore_plugin_members": [OUTPUT[key] for key in restores],
            "remove_new_asset": OUTPUT["client"],
            "remove_new_sidecar_members": [prefix + name for name, (prefix, _) in NEW_SIDECAR.items()],
            "retain": ["shared loaders and sidecar", "accepted receipts", "receiver", "logically expiring marker buckets"],
        },
    }
    files["MANIFEST.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    parser.add_argument("paid_review", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, args.paid_review)
        if args.verify:
            verify(args.output, files)
        else:
            args.output.mkdir()
            for name, raw in files.items():
                path = args.output / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(raw)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
