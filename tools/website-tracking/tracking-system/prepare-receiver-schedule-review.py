"""Derive one held receiver overlay and its immediate inverse from the exact combined stack."""

from argparse import ArgumentParser
import json
from pathlib import Path
from runpy import run_path
import subprocess


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "prepare-receipt-stack-review.py"))
compose, digest, read_pinned, verify, verify_tree = (
    common[key] for key in ("compose", "digest", "read_pinned", "verify", "verify_tree")
)
BASE_MANIFEST = "f4bcdcbd04e4152cdc5567c3cc7e76a71bb148f05a0785a40df13ccbd3866c8f"
RECEIVER = "receiver/Code.gs"
FORWARD = "review/" + RECEIVER
INVERSE = "rollback/" + RECEIVER
DERIVE = """
import {readFileSync} from 'node:fs';
import {deriveReceiverRetrySchedule} from '../../staging-lab/derive-receiver-retry-schedule.mjs';
process.stdout.write(deriveReceiverRetrySchedule(readFileSync(0)));
"""


def build(stack):
    parent = json.loads(read_pinned(stack / "MANIFEST.json", BASE_MANIFEST))
    members = parent["files"]
    verify_tree(stack, members.keys() | {"MANIFEST.json"})
    full = {name: read_pinned(stack / name, pin) for name, pin in members.items()}
    before = full[FORWARD]
    current = {name.removeprefix("review/"): contents for name, contents in full.items() if name.startswith("review/")}
    after = subprocess.run(["node", "--input-type=module", "-e", DERIVE], cwd=HERE, input=before,
                           capture_output=True, timeout=15, check=True).stdout
    files = {FORWARD: after, INVERSE: before}
    combined, records = compose(current, [("receiver_retry_schedule", files)])
    if records != [{"layer": "receiver_retry_schedule", "add": [], "replace": [RECEIVER]}]:
        raise ValueError("Retry schedule review changed members outside the forward receiver")
    other = {name: digest(contents) for name, contents in combined.items() if name != RECEIVER}
    manifest = {
        "schema": "bsre.offplan.receiver-retry-schedule-review.v1",
        "parent_receipt_stack_sha256": BASE_MANIFEST,
        "installable": False,
        "deployment_authorized": False,
        "files": {name: digest(contents) for name, contents in files.items()},
        "preserved_forward_members": other,
    }
    return files | {"MANIFEST.json": (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stack", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        stack, output = args.stack.resolve(), args.output.resolve()
        if output.is_relative_to(stack):
            raise ValueError("The review must be outside the parent stack")
        files = build(stack)
        if args.verify:
            verify(output, files)
        else:
            output.mkdir(parents=True)
            for name, content in files.items():
                member = output / name
                member.parent.mkdir(parents=True, exist_ok=True)
                with member.open("xb") as stream:
                    stream.write(content)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"manifest_sha256": digest(files["MANIFEST.json"]), "deployment_authorized": False}))


if __name__ == "__main__":
    main()
