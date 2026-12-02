"""Reproduce an exact country prototype from its retained private review ZIP."""

from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from pack_plugin_review import HASH, PLUGIN, archive_bytes, digest, read_json, valid_member


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2]
MAX_MEMBER_BYTES = 1024 * 1024
PROFILES = {
    "transport": ("COUNTRY_TRANSPORT_REVIEW.json", "OFFPLAN_COUNTRY_TRANSPORT_REVIEW_ONLY", 49, 51),
    "german-advertising": ("GERMAN_ADVERTISING_REVIEW.json", "OFFPLAN_GERMAN_ADVERTISING_REVIEW_ONLY", 51, 53),
    "german-ordered-consent": ("GERMAN_ORDERED_CONSENT_REVIEW.json", "OFFPLAN_GERMAN_ORDERED_CONSENT_REVIEW_ONLY", 53, 53),
    "german-capture-lineage": ("GERMAN_CAPTURE_LINEAGE_REVIEW.json", "OFFPLAN_GERMAN_CAPTURE_LINEAGE_REVIEW_ONLY", 53, 53),
    "german-isolated-frame": ("GERMAN_ISOLATED_FRAME_REVIEW.json", "OFFPLAN_GERMAN_ISOLATED_FRAME_REVIEW_ONLY", 53, 53),
    "owned-opaque-frame": ("OWNED_OPAQUE_FRAME_REVIEW.json", "OFFPLAN_OWNED_OPAQUE_FRAME_REVIEW_ONLY", 53, 53),
    "isolated-cache-version": ("ISOLATED_CACHE_VERSION_REVIEW.json", "OFFPLAN_ISOLATED_CACHE_VERSION_REVIEW_ONLY", 53, 53),
    "owned-combined-0216": ("COMBINED_0216_REVIEW.json", "OFFPLAN_OWNED_COMBINED_VERSION_0216_REVIEW_ONLY", 53, 53),
    "gtm-nonce-0217": ("GTM_NONCE_0217_REVIEW.json", "OFFPLAN_GTM_BOOTSTRAP_NONCE_0217_REVIEW_ONLY", 53, 53),
    "attribution-continuity-0218": ("ATTRIBUTION_CONTINUITY_0218_REVIEW.json", "OFFPLAN_ATTRIBUTION_CONTINUITY_0218_REVIEW_ONLY", 53, 53),
    "english-country-ads-0219": ("COUNTRY_ADS_0219_REVIEW.json", "OFFPLAN_ENGLISH_COUNTRY_ADS_0219_REVIEW_ONLY", 53, 53),
    "country-choice-csrf-0220": ("COUNTRY_CHOICE_CSRF_0220_REVIEW.json", "OFFPLAN_COUNTRY_CHOICE_CSRF_0220_REVIEW_ONLY", 53, 53),
    "english-country-recovery-0221": ("COUNTRY_RECOVERY_0221_REVIEW.json", "OFFPLAN_ENGLISH_COUNTRY_RECOVERY_0221_REVIEW_ONLY", 53, 53),
    "english-recovery-concurrency-0222": ("COUNTRY_RECOVERY_CONCURRENCY_0222_REVIEW.json", "OFFPLAN_ENGLISH_RECOVERY_CONCURRENCY_0222_REVIEW_ONLY", 53, 53),
    "canonical-runtime-query-0223": ("CANONICAL_RUNTIME_QUERY_0223_REVIEW.json", "OFFPLAN_CANONICAL_RUNTIME_QUERY_0223_REVIEW_ONLY", 53, 53),
    "regional-intake-0224": ("REGIONAL_INTAKE_0224_REVIEW.json", "OFFPLAN_REGIONAL_INTAKE_0224_REVIEW_ONLY", 53, 59),
    "regional-recovery-0225": ("REGIONAL_RECOVERY_0225_REVIEW.json", "OFFPLAN_REGIONAL_RECOVERY_0225_REVIEW_ONLY", 59, 59),
    "regional-replay-0226": ("REGIONAL_REPLAY_0226_REVIEW.json", "OFFPLAN_REGIONAL_REPLAY_0226_REVIEW_ONLY", 59, 59),
    "regional-recovery-0227": ("REGIONAL_RECOVERY_0227_REVIEW.json", "OFFPLAN_REGIONAL_RECOVERY_0227_REVIEW_ONLY", 59, 59),
    "scoped-replay-0228": ("SCOPED_REPLAY_0228_REVIEW.json", "OFFPLAN_SCOPED_REPLAY_0228_REVIEW_ONLY", 59, 59),
    "localized-whatsapp-0229": ("LOCALIZED_WHATSAPP_0229_REVIEW.json", "OFFPLAN_LOCALIZED_WHATSAPP_0229_REVIEW_ONLY", 59, 59),
    "localized-whatsapp-recovery-0230": ("LOCALIZED_WHATSAPP_RECOVERY_0230_REVIEW.json", "OFFPLAN_LOCALIZED_WHATSAPP_RECOVERY_0230_REVIEW_ONLY", 59, 59),
    "localized-whatsapp-direct-recovery-0230": ("LOCALIZED_WHATSAPP_RECOVERY_0230_REVIEW.json", "OFFPLAN_LOCALIZED_WHATSAPP_DIRECT_RECOVERY_0230_REVIEW_ONLY", 59, 59),
    "phone-pattern-0231": ("PHONE_PATTERN_0231_REVIEW.json", "OFFPLAN_PHONE_PATTERN_0231_REVIEW_ONLY", 59, 59),
    "phone-pattern-recovery-0232": ("PHONE_PATTERN_RECOVERY_0232_REVIEW.json", "OFFPLAN_PHONE_PATTERN_RECOVERY_0232_REVIEW_ONLY", 59, 59),
    "phone-pattern-direct-recovery-0232": ("PHONE_PATTERN_RECOVERY_0232_REVIEW.json", "OFFPLAN_PHONE_PATTERN_DIRECT_RECOVERY_0232_REVIEW_ONLY", 59, 59),
    "localized-privacy-0233": ("LOCALIZED_PRIVACY_0233_REVIEW.json", "OFFPLAN_LOCALIZED_PRIVACY_0233_REVIEW_ONLY", 59, 60),
    "localized-privacy-recovery-0234": ("LOCALIZED_PRIVACY_RECOVERY_0234_REVIEW.json", "OFFPLAN_LOCALIZED_PRIVACY_RECOVERY_0234_REVIEW_ONLY", 60, 60),
    "german-withdrawal-0235": ("GERMAN_WITHDRAWAL_0235_REVIEW.json", "OFFPLAN_GERMAN_WITHDRAWAL_0235_REVIEW_ONLY", 60, 62),
    "german-withdrawal-recovery-0236": ("GERMAN_WITHDRAWAL_RECOVERY_0236_REVIEW.json", "OFFPLAN_GERMAN_WITHDRAWAL_RECOVERY_0236_REVIEW_ONLY", 60, 62),
    "german-withdrawal-direct-recovery-0236": ("GERMAN_WITHDRAWAL_RECOVERY_0236_REVIEW.json", "OFFPLAN_GERMAN_WITHDRAWAL_DIRECT_RECOVERY_0236_REVIEW_ONLY", 62, 62),
}
DIRECT_LOCALIZED_RECOVERY = "localized-whatsapp-direct-recovery-0230"
LOCALIZED_FORWARD_SHA256 = "6588819c1b559a9ce2686f01dc38da3f85aaebb6ae8a9f644110174cba6283c7"
DIRECT_PHONE_RECOVERY = "phone-pattern-direct-recovery-0232"
PHONE_FORWARD_SHA256 = "5316e41a4f6341296624e78b1320af3fb2f10060ae87774b58452b337dc522b8"
DIRECT_GERMAN_WITHDRAWAL_RECOVERY = "german-withdrawal-direct-recovery-0236"
GERMAN_WITHDRAWAL_FORWARD_SHA256 = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"


def read_profile(profile):
    metadata, scope, _, _ = PROFILES[profile]
    review = read_json(HERE / metadata)
    if profile == DIRECT_LOCALIZED_RECOVERY:
        return direct_recovery(review, scope, "localized-whatsapp-0229", LOCALIZED_FORWARD_SHA256,
                               read_profile("regional-recovery-0227"), "0.2.27", "0.2.30")
    if profile == DIRECT_PHONE_RECOVERY:
        return direct_recovery(review, scope, "phone-pattern-0231", PHONE_FORWARD_SHA256,
                               read_profile(DIRECT_LOCALIZED_RECOVERY), "0.2.30", "0.2.32")
    if profile == "localized-privacy-0233":
        helper = (HERE.parent / "installed-localization/offplan-privacy-notice.php").read_bytes().decode("utf-8")
        review["changes"]["includes/offplan-privacy-notice.php"] = {
            "before": None, "edits": [{"offset": 0, "remove": 0, "lines": [helper]}],
        }
    if profile == "localized-privacy-recovery-0234":
        return localized_privacy_recovery(review)
    if profile == DIRECT_GERMAN_WITHDRAWAL_RECOVERY:
        return direct_recovery(review, scope, "german-withdrawal-0235", GERMAN_WITHDRAWAL_FORWARD_SHA256,
                               read_profile("localized-privacy-recovery-0234"), "0.2.34", "0.2.36")
    if profile in ("german-withdrawal-0235", "german-withdrawal-recovery-0236"):
        for member in ("includes/offplan-german-withdrawal.php", "assets/offplan-german-withdrawal.js"):
            helper = (HERE.parent / "installed-localization" / Path(member).name).read_bytes().decode("utf-8")
            review["changes"][member] = {"before": None, "edits": [{"offset": 0, "remove": 0, "lines": [helper]}]}
    return review


def localized_privacy_recovery(review):
    forward = read_profile("localized-privacy-0233")["candidate_members"]
    changes = read_profile(DIRECT_PHONE_RECOVERY)["changes"].copy()
    changes.update(review["changes"])

    entry = "bsre-enquiries.php"
    edits = changes[entry]["edits"]
    if [edit["lines"] for edit in edits[:2]] != [[" * Version: 0.2.32\n"], ["const PLUGIN_VERSION = '0.2.32';\n"]]:
        raise ValueError("Unexpected predecessor recovery versions")
    changes[entry] = {"before": forward[entry], "edits": [
        edit | {"lines": [line.replace("0.2.32", "0.2.34").replace("$english_recovery", "$country_recovery")
                          for line in edit["lines"]]} for edit in edits
    ]}

    transport = "includes/offplan-country-transport.php"
    edits = changes[transport]["edits"]
    needle = "const OFFPLAN_COUNTRY_RECOVERY_NOTICES = [\n"
    lines = edits[0]["lines"]
    if lines.count(needle) != 1:
        raise ValueError("Unexpected predecessor country recovery roster")
    index = lines.index(needle) + 1
    german = "    '/off-plan-dubai-de-de/' => 'bsre-de-offplan-ads-local-notice-v2',\n"
    roster = edits[0] | {"lines": lines[:index] + [german] + lines[index:]}
    changes[transport] = changes[transport] | {"edits": [roster] + edits[1:]}
    target = review["candidate_members"]
    if forward.keys() != target.keys() or set(changes) != {name for name in target if target[name] != forward[name]}:
        raise ValueError("Localized recovery must preserve the approved archive roster")
    if any(change["before"] != forward[name] for name, change in changes.items()):
        raise ValueError("Localized recovery has a mismatched preimage")
    return review | {"changes": changes}


def direct_recovery(review, scope, forward_profile, forward_sha256, previous_recovery, old_version, new_version):
    forward = read_profile(forward_profile)["candidate_members"]
    target = review["candidate_members"]
    changes = previous_recovery["changes"].copy()
    entry = "bsre-enquiries.php"
    if forward.keys() != target.keys() or set(changes) != {path for path in target if target[path] != forward[path]}:
        raise ValueError("The localized pair does not preserve the original recovery change roster")

    edits = changes[entry]["edits"]
    if [edit["lines"] for edit in edits[:2]] != [
        [f" * Version: {old_version}\n"], [f"const PLUGIN_VERSION = '{old_version}';\n"],
    ]:
        raise ValueError("The original recovery version declarations differ")
    changes[entry] = {
        "before": forward[entry],
        "edits": [edit | {"lines": [edit["lines"][0].replace(old_version, new_version)]} for edit in edits[:2]]
                 + edits[2:],
    }
    if any(change["before"] != forward[path] for path, change in changes.items()):
        raise ValueError("Recovery edits do not match the exact localized forward inventory")
    return review | {"base_archive_sha256": forward_sha256, "base_member_count": len(forward),
                     "changes": changes, "scope": scope}


def apply_edits(previous, edits):
    """Offsets refer to original bytes, including line endings and Unicode."""
    result = bytearray()
    cursor = 0
    for edit in edits:
        start, removal = edit["offset"], edit["remove"]
        if type(start) is not int or type(removal) is not int or not cursor <= start <= len(previous):
            raise ValueError("Invalid or overlapping original offsets")
        if removal < 0 or start + removal > len(previous):
            raise ValueError("Edit extends beyond the original member")
        result.extend(previous[cursor:start])
        lines = edit["lines"]
        if not isinstance(lines, list) or any(not isinstance(line, str) for line in lines):
            raise ValueError("Replacement must be an ordered list of text lines")
        result.extend("".join(lines).encode("utf-8"))
        cursor = start + removal
    result.extend(previous[cursor:])
    if len(result) > MAX_MEMBER_BYTES:
        raise ValueError("Reproduced member is oversized")
    return bytes(result)


def compose(base, review, profile="transport"):
    _, scope, base_count, result_count = PROFILES[profile]
    if review["scope"] != scope or digest(base) != review["base_archive_sha256"]:
        raise ValueError("Input is not the pinned private forward review ZIP")
    approved = review["candidate_members"]
    if (len(approved) != review["candidate_member_count"] or len(approved) != result_count
        or len({name.casefold() for name in approved}) != len(approved)
        or any(not valid_member(name) or not HASH.fullmatch(sha) for name, sha in approved.items())):
        raise ValueError("Invalid reviewed country inventory")

    files = {}
    prefix = PLUGIN + "/"
    with ZipFile(BytesIO(base)) as archive:
        if len(archive.infolist()) != review["base_member_count"] or len(archive.infolist()) != base_count:
            raise ValueError("Wrong baseline member count")
        for member in archive.infolist():
            path = member.filename.removeprefix(prefix)
            if (not member.filename.startswith(prefix) or path not in approved or path in files
                or not valid_member(path) or member.file_size > MAX_MEMBER_BYTES):
                raise ValueError("Invalid baseline member")
            files[path] = archive.read(member)

    originals = files.copy()
    for path, change in review["changes"].items():
        source = change.get("derived_from", path)
        if "derived_from" in change and (path in originals or not isinstance(source, str) or source not in originals):
            raise ValueError("Derived member must use an original source and a new destination")
        previous = originals.get(source)
        expected = digest(previous) if previous is not None else None
        if path not in approved or expected != change["before"]:
            raise ValueError("Change identity does not match its preimage")
        files[path] = apply_edits(previous or b"", change["edits"])
    if {path: digest(body) for path, body in files.items()} != approved:
        raise ValueError("Candidate does not match the tested byte inventory")
    return archive_bytes(dict(sorted(files.items())))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base_zip", type=Path)
    parser.add_argument("output_zip", type=Path)
    parser.add_argument("--profile", choices=PROFILES, default="transport")
    args = parser.parse_args()
    try:
        out = args.output_zip.resolve()
        if out.is_relative_to(SOURCE) or out.suffix.lower() != ".zip":
            raise ValueError("Use a new private ZIP path outside the Source worktree")
        with args.base_zip.open("rb") as stream:
            base = stream.read(MAX_MEMBER_BYTES + 1)
        if len(base) > MAX_MEMBER_BYTES:
            raise ValueError("Baseline ZIP outside review bounds")
        _, _, _, member_count = PROFILES[args.profile]
        result = compose(base, read_profile(args.profile), args.profile)
        with out.open("xb") as stream:
            stream.write(result)
    except (OSError, ValueError, KeyError, TypeError, BadZipFile) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error)}))
        return 1
    print(json.dumps({"status": "MATCHED_TESTED_PRIVATE_REVIEW", "members": member_count, "sha256": digest(result),
                      "ready_to_install": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
