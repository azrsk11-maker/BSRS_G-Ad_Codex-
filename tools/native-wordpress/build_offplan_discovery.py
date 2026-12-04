"""Build or verify the separate opt-in WordPress discovery plugin ZIP."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
SLUG = "bsre-offplan-discovery"
FILES = ("bsre-offplan-discovery.php", "offplan-discovery.php", "query-exclusions.php")


def package():
    buffer = BytesIO()
    members = {}
    with ZipFile(buffer, mode="w", compression=ZIP_STORED) as archive:
        for name in FILES:
            contents = (HERE / name).read_bytes()
            member = ZipInfo(f"{SLUG}/{name}")
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, contents)
            members[member.filename] = sha256(contents).hexdigest()
    return buffer.getvalue(), members


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        expected, members = package()
        if args.verify:
            if args.archive.read_bytes() != expected:
                raise ValueError("Discovery ZIP bytes differ from the exact source package")
        else:
            with args.archive.open("xb") as output:
                output.write(expected)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"sha256": sha256(expected).hexdigest(), "member_sha256": members}, sort_keys=True))


if __name__ == "__main__":
    main()
