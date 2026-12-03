"""Derive and verify the held UAE receipt recovery review files."""

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ARCHIVE_SHA = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
RECEIVER_SHA = "6669cb28e5267a49e061427b736cdbdbad87bee6cbb946e99483d9439f61fa38"
PARENT = "includes/parent-isolation.php"
PRESENTATION = "includes/presentation.php"
CLIENT = "assets/lead.js"
RECOVERY_CLIENT = "assets/lead-receipt-recovery.js"
LOADER = "bsre-uae-receipt-recovery.php"
LOADER_SHA = "a698467a3fe8c6717b2ad32140f3d3f3bb6ab90c595a6b7febaec29782fb37a9"
SIDECAR = {
    "receipt-recovery.php": "b6ef6dacbb35823b4a2c52040b190d5ce8e57fbab355ba4a48d3c411fbd07ddd",
    "receipt-status.php": "dc4d07d6adc573c0a6a88013cb91cdb3babdd06ad3a3cb3a6da9761b013496e1",
    "receipt-recovery-wordpress.php": "de72e87d9dce89e9511607cb3447fbc9216ceafe33b011f7b2ffd58ab02518f4",
}
MOUNT = "review/wordpress-plugin/"
SIDECAR_ROOT = "review/wordpress-sidecar/"
STATUS = "review/receiver/Code.gs"
STATUS_WITH_QUARANTINE_SHA = "31a7f8fee44e713367ffc71f0128bed1a3eccce83febdb485ec75e17728a6882"
DERIVED = {
    MOUNT + PARENT: "263752bf8a79e8c317a9af3a8cb5b1dd4c70480225e8c3619143ef6ce4b4a3a2",
    MOUNT + PRESENTATION: "8c1e03f99c1719ecf2e5c214d41ccef976daba978a9cd959dc40e83739e5bb3a",
    MOUNT + RECOVERY_CLIENT: "f8d72f763a64ac6fe36ba9de4aa984c6e75ec13f1ae2ce9442a02dc51ad30712",
    STATUS: "27a0aac2b0af3c65c52748b89f9573c85d6dd457736424cf1142733e83a91b50",
}
NODE = """
import {readFileSync} from 'node:fs';
import {buildUaeReceiptMountCandidate} from './build-uae-receipt-mount-candidate.mjs';
import {buildReceiptClientCandidate} from './build-receipt-client-candidate.mjs';
import {buildReceiptStatusCandidate} from './build-receipt-status-candidate.mjs';

const inputs = JSON.parse(readFileSync(0, 'utf8'));
const bytes = key => Buffer.from(inputs[key], 'base64');
const mount = buildUaeReceiptMountCandidate({parent: bytes('parent'), presentation: bytes('presentation')});
const outputs = {
  ...mount,
  client: buildReceiptClientCandidate(bytes('client')),
  status: buildReceiptStatusCandidate(bytes('receiver'), {quarantineInvalidAttempts: inputs.quarantine_invalid_attempts}),
};
process.stdout.write(JSON.stringify(Object.fromEntries(
  Object.entries(outputs).map(([key, value]) => [key, Buffer.from(value).toString('base64')])
)));
"""


def digest(content):
    return sha256(content).hexdigest()


def read_pinned(path, expected):
    with path.open("rb") as stream:
        content = stream.read(2_000_001)
    if len(content) > 2_000_000 or digest(content) != expected:
        raise ValueError(f"Unexpected input bytes for {path.name}")
    return content


def build(stock_zip, receiver_path, quarantine_invalid_attempts=False):
    stock = read_pinned(stock_zip, ARCHIVE_SHA)
    receiver = read_pinned(receiver_path, RECEIVER_SHA)
    with ZipFile(BytesIO(stock)) as archive:
        parent = archive.read("bsre-enquiries/" + PARENT)
        presentation = archive.read("bsre-enquiries/" + PRESENTATION)
        client = archive.read("bsre-enquiries/" + CLIENT)

    inputs = {"parent": parent, "presentation": presentation, "client": client, "receiver": receiver}
    encoded_inputs = {key: b64encode(content).decode("ascii") for key, content in inputs.items()}
    encoded_inputs["quarantine_invalid_attempts"] = quarantine_invalid_attempts
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE],
        cwd=HERE, check=True, timeout=15, capture_output=True,
        input=json.dumps(encoded_inputs).encode("ascii"),
    )
    derived = json.loads(result.stdout)
    outputs = {
        MOUNT + PARENT: b64decode(derived["parent"], validate=True),
        MOUNT + PRESENTATION: b64decode(derived["presentation"], validate=True),
        MOUNT + RECOVERY_CLIENT: b64decode(derived["client"], validate=True),
        STATUS: b64decode(derived["status"], validate=True),
    }
    expected = DERIVED | {STATUS: STATUS_WITH_QUARANTINE_SHA} if quarantine_invalid_attempts else DERIVED
    if {name: digest(content) for name, content in outputs.items()} != expected:
        raise ValueError("Review output differs from the tested recovery candidates")
    outputs[SIDECAR_ROOT + LOADER] = read_pinned(HERE / LOADER, LOADER_SHA)
    for name, pin in SIDECAR.items():
        outputs[SIDECAR_ROOT + "bsre-uae-receipt-recovery/" + name] = read_pinned(HERE / name, pin)
    rollback = {
        "rollback/wordpress-plugin/" + PARENT: parent,
        "rollback/wordpress-plugin/" + PRESENTATION: presentation,
        "rollback/receiver/Code.gs": receiver,
    }
    outputs.update(rollback)
    manifest = {
        "schema": "bsre.offplan.uae-receipt-recovery-review.v2",
        "installable": False,
        "deployment_authorized": False,
        "scope": "/enquire/off-plan/",
        "input_sha256": {"wordpress_archive": ARCHIVE_SHA, "receiver_version_2": RECEIVER_SHA},
        "files": {name: digest(content) for name, content in outputs.items()},
        "wordpress_rollback": {
            "disable_mount": "BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED",
            "deactivated_loader": LOADER,
            "restore_members": [PARENT, PRESENTATION],
            "remove_new_member": RECOVERY_CLIENT,
        },
        "receiver_rollback": {
            "disable_wordpress_lookup": "BSRE_RECEIPT_STATUS_ENABLED",
            "restore_source_from": "rollback/receiver/Code.gs",
        },
    }
    if quarantine_invalid_attempts:
        manifest["schema"] = "bsre.offplan.uae-receipt-recovery-review.v3"
        manifest["quarantine_invalid_attempts"] = True
    outputs["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return outputs


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    parser.add_argument("receiver_version_2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--quarantine-invalid-attempts", action="store_true",
                        help="derive the separate status receiver with the outbox attempt guard")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, args.receiver_version_2, args.quarantine_invalid_attempts)
        if args.verify:
            observed = {path.relative_to(args.output).as_posix()
                        for path in args.output.rglob("*") if path.is_file()}
            if observed != files.keys() or any(
                (args.output / name).stat().st_size != len(data) or (args.output / name).read_bytes() != data
                for name, data in files.items()
            ):
                raise ValueError("Review directory differs from the exact derivation")
        else:
            args.output.mkdir()
            for name, data in files.items():
                output = args.output / name
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(data)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
