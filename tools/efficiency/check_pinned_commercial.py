"""Run the Commercial Node check from exact committed files without a full checkout."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
from zipfile import BadZipFile, ZipFile

from verify_worktree import OBJECT_ID, VerificationError, git, tree_records


COMMERCIAL = "tools/website-tracking/commercial-system"
MATRIX_TEST = "tools/website-tracking/validate_tracking_matrix.test.mjs"
PATHS = (
    COMMERCIAL, "tools/website-tracking/evidence-json.mjs",
    "tools/website-tracking/validate_tracking_matrix.mjs", MATRIX_TEST,
    "tools/qualification-history",
)
SNAPSHOT_LIMIT = 32 * 1024 * 1024
TEST_TIMEOUT_SECONDS = 90
TAP_RESULT = re.compile(r"^\s*(?:not )?ok \d+ - ")
TAP_COUNTS = re.compile(r"^# (tests|suites|pass|fail|cancelled|skipped|todo) (\d+)$", re.M)
REQUIRED_COUNTS = {"tests", "suites", "pass", "fail", "cancelled", "skipped", "todo"}


def materialize(source, commit, destination):
    records = tree_records(git(source, "ls-tree", "-rzl", "--full-tree", commit, "--", *PATHS))
    total_bytes = sum(size for _, size in records.values())
    if not records or total_bytes > SNAPSHOT_LIMIT:
        raise VerificationError("Commercial source subset is empty or exceeds its verification bound.")
    names = {name.decode("utf-8"): metadata for name, metadata in records.items()}
    contents = git(source, "archive", "--format=zip", commit, "--", *PATHS)
    algorithm = "sha1" if len(commit) == 40 else "sha256"
    with ZipFile(BytesIO(contents)) as bundle:
        members = [member for member in bundle.infolist() if not member.is_dir()]
        if len(members) != len(names) or {member.filename for member in members} != names.keys():
            raise VerificationError("Archive differs from the pinned Commercial file list.")
        for member in members:
            expected, size = names[member.filename]
            relative = PurePosixPath(member.filename)
            if (relative.is_absolute() or relative.as_posix() != member.filename or
                    ".." in relative.parts or "\\" in member.filename or member.file_size != size):
                raise VerificationError("Unexpected Commercial archive path or size.")
            body = bundle.read(member)
            header = f"blob {len(body)}\0".encode("ascii")
            if hashlib.new(algorithm, header + body).hexdigest().encode("ascii") != expected:
                raise VerificationError("Archive file differs from its pinned Git blob.")
            path = destination.joinpath(*relative.parts)
            if not path.resolve().is_relative_to(destination):
                raise VerificationError("Commercial snapshot path escapes its temporary directory.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(body)
    return {"files": len(records), "blob_bytes": total_bytes}


def run_suite(root, node):
    files = sorted(path.relative_to(root).as_posix() for path in (root / COMMERCIAL).glob("*.test.mjs"))
    if not files or not (root / MATRIX_TEST).is_file():
        raise VerificationError("Commercial Node suite is incomplete.")
    files.append(MATRIX_TEST)
    env = {**os.environ, "BSRE_TEST_PYTHON": str(Path(sys.executable).resolve())}
    started = perf_counter()
    result = subprocess.run([node, "--test", "--test-reporter=tap", *files], cwd=root,
                            env=env, capture_output=True, timeout=TEST_TIMEOUT_SECONDS, check=False)
    elapsed = perf_counter() - started
    output = result.stdout.decode("utf-8")
    summary = TAP_COUNTS.findall(output)
    counts = {key: int(value) for key, value in summary}
    cases = [line.strip() for line in output.splitlines() if TAP_RESULT.match(line)]
    if (result.returncode or len(summary) != len(REQUIRED_COUNTS) or counts.keys() != REQUIRED_COUNTS or
            not counts["tests"] or counts["tests"] != len(cases) or counts["tests"] != counts["pass"] or
            any(counts[key] for key in ("fail", "cancelled", "skipped", "todo"))):
        raise VerificationError(f"Commercial Node suite did not produce a complete pass. TAP counts {counts}.")
    return {"test_files": len(files), "counts": counts, "wall_seconds": round(elapsed, 6),
            "tap_result_sha256": hashlib.sha256("\n".join(cases).encode("utf-8")).hexdigest()}


def run(source, commit, node):
    if not OBJECT_ID.fullmatch(commit.encode("ascii")):
        raise VerificationError("Supply a complete pinned Git commit ID.")
    resolved = git(source, "rev-parse", "--verify", "--end-of-options", commit + "^{commit}").strip()
    if resolved != commit.encode("ascii"):
        raise VerificationError("Requested source does not resolve to the exact Git commit.")
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="bsre-pinned-commercial-", dir=parent) as directory:
        target = Path(directory).resolve(strict=True)
        if target.parent != parent or not target.name.startswith("bsre-pinned-commercial-"):
            raise VerificationError("Commercial snapshot is outside the intended temporary directory.")
        started = perf_counter()
        snapshot = materialize(source, commit, target)
        snapshot["wall_seconds"] = round(perf_counter() - started, 6)
        suite = run_suite(target, node)
    return {"status": "PASS", "scope": "LOCAL_PINNED_COMMERCIAL_NODE_CHECK", "commit": commit,
            "snapshot": snapshot, "suite": suite}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="Full reviewed Git commit ID")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--node", default="node", help="Trusted Node executable")
    args = parser.parse_args()
    try:
        node = shutil.which(args.node)
        if node is None:
            raise VerificationError("Trusted Node executable is unavailable.")
        print(json.dumps(run(args.source.resolve(strict=True), args.commit, node), sort_keys=True))
    except (VerificationError, BadZipFile, OSError, subprocess.TimeoutExpired, UnicodeError) as error:
        print(json.dumps({"status": "HELD", "reason": str(error)}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
