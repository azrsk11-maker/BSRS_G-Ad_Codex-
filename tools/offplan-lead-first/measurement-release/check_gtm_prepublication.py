"""Validate a reviewed GTM draft and current rollback before a tracking cutover."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path

from check_gtm_exports import (
    DRAFT_WORKSPACE_ID, LIVE_VERSION_ID, PUBLIC_ID, VerificationError, check_export, read_capture, read_json, require,
)
from check_gtm_publication import GTM_CAPTURE_SHA256


PREPUBLICATION_SCOPE = "BSRE_OFFPLAN_GTM_PREPUBLICATION_READBACK"
FORWARD_SHA256 = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
READBACK_FIELDS = {
    "scope", "account_id", "container_id", "public_id", "observed_at_utc", "live_version_id",
    "draft_workspace_id", "live_export_sha256", "draft_export_sha256", "reviewed_forward_archive_sha256",
}


def instant(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise VerificationError("invalid GTM prepublication UTC time") from None
    require(parsed.strftime("%Y-%m-%dT%H:%M:%SZ") == value, "invalid GTM prepublication UTC time")
    return parsed


def verify_prepublication(live_path, draft_path, forward_archive, observation_path, observation_sha256,
                          original_capture, not_before, *, now=None):
    capture, _ = read_capture(original_capture, GTM_CAPTURE_SHA256)
    observation, digest = read_json(observation_path)
    require(digest == observation_sha256, "prepublication observation SHA-256 mismatch")
    require(observation.keys() == READBACK_FIELDS and observation["scope"] == PREPUBLICATION_SCOPE
            and all(observation[key] == capture[key] for key in ("account_id", "container_id", "public_id"))
            and observation["live_version_id"] == LIVE_VERSION_ID
            and observation["draft_workspace_id"] == DRAFT_WORKSPACE_ID,
            "prepublication observation scope, container, version or workspace differs")
    current = now if now is not None else datetime.now(timezone.utc)
    require(instant(not_before) <= instant(observation["observed_at_utc"]) <= current,
            "prepublication observation is outside the action window")

    with forward_archive.open("rb") as stream:
        archive_digest = file_digest(stream, "sha256").hexdigest()
    require(archive_digest == observation["reviewed_forward_archive_sha256"] == FORWARD_SHA256,
            "prepublication forward archive differs from the reviewed website candidate")
    live, live_digest = read_json(live_path)
    draft, draft_digest = read_json(draft_path)
    require(live_digest == observation["live_export_sha256"] and draft_digest == observation["draft_export_sha256"],
            "prepublication export SHA-256 mismatch")
    return {
        "status": "MATCHED_PREPUBLICATION_INPUTS", "public_id": PUBLIC_ID,
        "observed_at_utc": observation["observed_at_utc"], "observation_sha256": digest,
        "reviewed_forward_archive_sha256": archive_digest,
        "rollback": {"version_id": LIVE_VERSION_ID, "sha256": live_digest, **check_export(live, capture, draft=False)},
        "draft": {"workspace_id": DRAFT_WORKSPACE_ID, "sha256": draft_digest, **check_export(draft, capture, draft=True)},
        "provider_state_independently_checked": False,
        "provider_conversion_verified": False,
        "publication_authorized": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("live_export", type=Path)
    parser.add_argument("draft_export", type=Path)
    parser.add_argument("forward_archive", type=Path)
    parser.add_argument("observation", type=Path)
    parser.add_argument("observation_sha256", help="Trusted SHA-256 of the authenticated readback record")
    parser.add_argument("original_capture", type=Path)
    parser.add_argument("not_before_utc", help="Start of the authorized cutover window in UTC, with seconds and Z")
    args = parser.parse_args()
    try:
        result = verify_prepublication(args.live_export, args.draft_export, args.forward_archive,
                                       args.observation, args.observation_sha256, args.original_capture,
                                       args.not_before_utc)
    except (OSError, TypeError, ValueError, KeyError) as error:
        reason = str(error) if isinstance(error, VerificationError) else "invalid prepublication inputs"
        print(json.dumps({"status": "HOLD", "reason": reason, "publication_authorized": False}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
