"""Exercise the local readback against a disposable copy of the exact private archive."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path, PurePosixPath
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ARCHIVE_SHA = "6b5390fe368f4543a15c8c3ca849575fef44ad7426492ca1b6a31d013e1895dc"
MANIFEST_SHA = "e478619cf6f38a4ca6603cfaec890ace36f48cf2b0071c173d18f6969e569d2f"
PROFILES = {
    "admission": (ARCHIVE_SHA, MANIFEST_SHA, ("enabled", "disabled")),
    "parent-csp": (
        "39341489a744925669c8466a1fcf770ab363be213f1ebaf9dfbcdb22495eb332",
        "df7399edb6c1261480d6fd150c8e2568d521f97b09a39b87853cee64306daf48",
        ("enabled", "disabled"),
    ),
    "receipt-recovery": (
        "e2f514942a6f32d5d3bb9990f975aee003897cff5907886c5415c0031e0d4016",
        "d35fa9aa62b4698cdb3f8c19ddd47445937be9ec578457e3c59740576756f4d0",
        ("recovery-enabled", "enabled", "disabled-recovery-requested"),
    ),
    "joined-retry": (
        "af5daffc0e8b60ac0dd3ccd317e225e715d11cb4901195e391423a0f512a5990",
        "e99b2af29796b4834ad2e805bde1cf1952af965acd8b18c28d7aa341dc2fc8f9",
        ("recovery-enabled", "enabled", "disabled-recovery-requested"),
    ),
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--php", default="php")
    parser.add_argument("--profile", choices=PROFILES, default="admission")
    args = parser.parse_args()
    archive_sha, manifest_sha, modes = PROFILES[args.profile]
    manifest = args.manifest.resolve(strict=True)
    for source, expected in ((args.archive, archive_sha), (manifest, manifest_sha)):
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError("REVIEW_INPUT_CHANGED")
    with TemporaryDirectory(prefix="bsre-local-readback-") as scratch, ZipFile(args.archive) as archive:
        target = Path(scratch) / "bsre-archive-readback-fixture"
        for name in archive.namelist():
            path = PurePosixPath(name)
            if not name.startswith("bsre-enquiries/") or ".." in path.parts or "\\" in name:
                raise ValueError("ARCHIVE_PATH_CHANGED")
            file = target.joinpath(*path.parts)
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as output:
                output.write(archive.read(name))
        for mode in modes:
            command = [args.php, "-n", str(HERE / "archive-admission-readback.test.php"),
                       str(target / "bsre-enquiries"), str(manifest), mode]
            if args.profile != "admission":
                command.append(args.profile)
            subprocess.run(command, timeout=20, check=True)


if __name__ == "__main__":
    main()
