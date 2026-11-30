"""Assemble or verify the pinned off-plan WordPress review kit."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile, ZIP_STORED, ZipFile, ZipInfo

from release_review_common import FORWARD_SHA256, RECOVERY_SHA256, WITHDRAWAL_REVIEW_RELEASE


HERE = Path(__file__).resolve().parent
MAX_ARCHIVE_BYTES = 8 * 1024 * 1024
NOTICE_PATH = "notice-review/NOTICE_ADDENDUM.en.html"
NOTICE_SHA256 = "14d16e50da914f2dcbaceddfa4ab93ae2bdc7a0cb38bede40f76213920352b90"
START = "START-HERE.md"
MANIFEST = "MANIFEST.json"
LEGACY_PROFILE = "r7"
PHONE_PROFILE = "phone-pattern"
WITHDRAWAL_PROFILE = "german-withdrawal"
COMPONENTS = {
    "forward": ("forward/bsre-enquiries-0.2.29.zip", "FORWARD", FORWARD_SHA256),
    "recovery": ("recovery/bsre-enquiries-0.2.30.zip", "SCOPED_RECOVERY_FROM_FORWARD", RECOVERY_SHA256),
    "preimage": ("recovery/dated-preimage-0.2.12.zip", "DATED_PREIMAGE_REFERENCE",
                 "fe7c6d2fd8d6e23d78f77f6a3b08dd12b648fe7731931d42c323019e20b1ab79"),
    "discovery": ("discovery/bsre-offplan-discovery-0.1.2.zip", "OPT_IN_DISCOVERY",
                  "20eb3848ae1b79093226de0aa888550ff2b0425c5f8b52a8c92de80c9de2dc92"),
}
PHONE_COMPONENTS = COMPONENTS | {
    "forward": ("forward/bsre-enquiries-0.2.31.zip", "FORWARD",
                "5316e41a4f6341296624e78b1320af3fb2f10060ae87774b58452b337dc522b8"),
    "recovery": ("recovery/bsre-enquiries-0.2.32.zip", "SCOPED_RECOVERY_FROM_FORWARD",
                 "c3a32b7b664dfd1e0a3c35ac9cd0bebcce2699ffc104ef94733b1e28d61cbec7"),
}
NOTICE_DRAFT_PINS = {
    "de-DE": "e4d86d313ab44e089e188b36d1f8238eed41a0d67579ada60eb5f6fa4dc75c71",
    "fr-FR": "214d352e7c9ff1333656a7944152e35984f093aea70da616d708d8f05744428a",
    "zh-Hant-TW": "4acd571bef3605996b468f6d90faaeb15f4c5dc959c8a8dc0f3311c2918cc3c6",
}
NOTICE_DRAFT_COMPONENTS = {
    f"notice-{locale}": (f"notice-review/PROPERTY-ENQUIRY-NOTICE.{locale}.draft.html",
                        "UNPUBLISHED_LOCALIZED_NOTICE_REVIEW", pin)
    for locale, pin in NOTICE_DRAFT_PINS.items()
}
WITHDRAWAL_COMPONENTS = COMPONENTS | {
    "forward": (f"forward/bsre-enquiries-{WITHDRAWAL_REVIEW_RELEASE.forward_version}.zip", "FORWARD",
                WITHDRAWAL_REVIEW_RELEASE.forward_sha256),
    "recovery": (f"recovery/bsre-enquiries-{WITHDRAWAL_REVIEW_RELEASE.recovery_version}.zip", "SCOPED_RECOVERY_FROM_FORWARD",
                 WITHDRAWAL_REVIEW_RELEASE.recovery_sha256),
} | NOTICE_DRAFT_COMPONENTS


def review_specification(profile):
    if profile == LEGACY_PROFILE:
        return COMPONENTS, "wordpress-review-kit.md", "bsre.offplan.wordpress-review-kit.v1"
    if profile == PHONE_PROFILE:
        return PHONE_COMPONENTS, "wordpress-phone-review-kit.md", "bsre.offplan.wordpress-review-kit.v2"
    if profile == WITHDRAWAL_PROFILE:
        return WITHDRAWAL_COMPONENTS, "wordpress-withdrawal-review-kit.md", "bsre.offplan.wordpress-review-kit.v3"
    raise ValueError("Unknown WordPress review profile")


def digest(body):
    return sha256(body).hexdigest()


def read_bounded(path):
    with path.open("rb") as source:
        body = source.read(MAX_ARCHIVE_BYTES + 1)
    if len(body) > MAX_ARCHIVE_BYTES:
        raise ValueError(f"Review bytes exceed the kit bound: {path.name}")
    return body


def archive_bytes(components, *, profile=LEGACY_PROFILE):
    roles, guide, schema = review_specification(profile)
    if components.keys() != roles.keys():
        raise ValueError("The exact WordPress review components are required")
    notice = (HERE / "privacy-addendum" / "NOTICE_ADDENDUM.en.html").read_bytes()
    if digest(notice) != NOTICE_SHA256:
        raise ValueError("The English notice is outside the pinned review")
    parts = {
        START: ((HERE / guide).read_bytes(), "OPERATOR_REVIEW"),
        NOTICE_PATH: (notice, "UNPUBLISHED_NOTICE_REVIEW"),
    }
    for key, (member, role, pin) in roles.items():
        body = components[key]
        if digest(body) != pin:
            kind = "draft" if key in NOTICE_DRAFT_COMPONENTS else "archive"
            raise ValueError(f"The {key} {kind} does not match the pinned role")
        parts[member] = (body, role)

    manifest = {
        "schema": schema,
        "scope": "PRIVATE_WORDPRESS_RELEASE_REVIEW",
        "site": "https://blackswanrealestate.ae",
        "publication_authorized": False,
        "ads_activation_authorized": False,
        "files": {name: {"role": role, "sha256": digest(body), "bytes": len(body)}
                  for name, (body, role) in parts.items()},
    }
    payloads = {name: body for name, (body, _) in parts.items()}
    payloads[MANIFEST] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        for name in sorted(payloads):
            member = ZipInfo(name)
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, payloads[name])
    return buffer.getvalue()


def verify(raw, *, profile=LEGACY_PROFILE):
    roles, _, _ = review_specification(profile)
    expected = {START, MANIFEST, NOTICE_PATH} | {member for member, _, _ in roles.values()}
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise ValueError("The review kit exceeds the byte bound")
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if (len(entries) != len(expected) or {entry.filename for entry in entries} != expected
                or any(entry.compress_type != ZIP_STORED or entry.flag_bits & 1 for entry in entries)
                or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES):
            raise ValueError("The kit contains an unexpected archive inventory")
        components = {key: archive.read(member) for key, (member, _, _) in roles.items()}
    if archive_bytes(components, profile=profile) != raw:
        raise ValueError("Kit bytes differ from the exact review package")


def main():
    parser = ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="operation", required=True)
    build = actions.add_parser("build")
    build.add_argument("kit", type=Path)
    for name in COMPONENTS:
        build.add_argument(f"--{name}", type=Path, required=True)
    build.add_argument("--notice-drafts-dir", type=Path,
                       help="Directory of the three exact WordPress article drafts for german-withdrawal")
    check = actions.add_parser("verify")
    check.add_argument("kit", type=Path)
    for action in (build, check):
        action.add_argument("--profile", choices=(LEGACY_PROFILE, PHONE_PROFILE, WITHDRAWAL_PROFILE), default=LEGACY_PROFILE)
    args = parser.parse_args()
    try:
        if args.operation == "build":
            if (args.profile == WITHDRAWAL_PROFILE) != (args.notice_drafts_dir is not None):
                raise ValueError("--notice-drafts-dir is required only for the german-withdrawal profile")
            components = {name: read_bounded(getattr(args, name)) for name in COMPONENTS}
            if args.notice_drafts_dir:
                for name, (member, _, _) in NOTICE_DRAFT_COMPONENTS.items():
                    components[name] = read_bounded(args.notice_drafts_dir / Path(member).name)
            raw = archive_bytes(components, profile=args.profile)
            verify(raw, profile=args.profile)
            with args.kit.open("xb") as output:
                output.write(raw)
        else:
            raw = read_bounded(args.kit)
            verify(raw, profile=args.profile)
    except (ValueError, OSError, BadZipFile, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"status": "REVIEW_ARTIFACTS_MATCHED", "sha256": digest(raw),
                      "publication_authorized": False, "ads_activation_authorized": False}, sort_keys=True))


if __name__ == "__main__":
    main()
