"""Build the held selective-read receiver and verify its exact inverse."""

from argparse import ArgumentParser
import json
from pathlib import Path
from runpy import run_path
import subprocess


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "prepare-regional-receipt-review.py"))
absolute_path, digest, read_pinned, verify, verify_tree = (
    common[key] for key in ("absolute_path", "digest", "read_pinned", "verify", "verify_tree")
)
STACK_SHA = "2a001221172e2a07292f57ad2831429e34f7c9a88c3a917370e098936b8d5fb8"
PREIMAGE_SHA = "27a0aac2b0af3c65c52748b89f9573c85d6dd457736424cf1142733e83a91b50"
REVIEW_SHA = "6308d5a7c050de5c54695bfaaeeaff6a5e5f09e890ac60e7d037fadbf0ff5b02"
REVIEW = "review/receiver/Code.gs"
ROLLBACK = "rollback/receiver/Code.gs"
NODE = """
import {readFileSync} from 'node:fs';
import {buildReceiptStatusNarrowReadCandidate} from './build-receipt-status-narrow-read-candidate.mjs';
process.stdout.write(buildReceiptStatusNarrowReadCandidate(readFileSync(0)));
"""


def build(stack_dir):
    stack = absolute_path(stack_dir)
    manifest = json.loads(read_pinned(stack / "MANIFEST.json", STACK_SHA))
    verify_tree(stack, manifest["files"].keys() | {"MANIFEST.json"})
    if manifest["files"][REVIEW] != PREIMAGE_SHA or manifest["deployment_authorized"] is not False:
        raise ValueError("Unexpected held receiver lineage")
    verified = {name: read_pinned(stack / name, pin) for name, pin in manifest["files"].items()}
    original = verified[REVIEW]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE], cwd=HERE, input=original,
        capture_output=True, timeout=15, check=True,
    )
    if digest(result.stdout) != REVIEW_SHA:
        raise ValueError("Narrow status output differs from the exact candidate")
    files = {REVIEW: result.stdout, ROLLBACK: original}
    review = {
        "schema": "bsre.offplan.receipt-status-narrow-read-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "input_sha256": {"receipt_stack_manifest": STACK_SHA, "status_receiver": PREIMAGE_SHA},
        "files": {name: digest(contents) for name, contents in files.items()},
        "scope": "Authenticated receipt status Sheet reads only",
        "rollback": {
            "restore_source_from": ROLLBACK,
            "restore_source_sha256": PREIMAGE_SHA,
            "version_2_restore_requires_separate_stack_inverse": True,
            "preserve_state": ["accepted capture rows", "queues", "email ledgers", "configuration", "credentials"],
        },
    }
    files["MANIFEST.json"] = (json.dumps(review, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stack_review", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.stack_review)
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
