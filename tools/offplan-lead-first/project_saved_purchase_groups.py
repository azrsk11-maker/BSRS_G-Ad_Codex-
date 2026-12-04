"""Prepare held keyword inputs from the exact first-paid group capture chain."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path

from build_paused_group_validation import build as verify_validation
from check_ads_settings_readback import require, unique_fields
from check_native_paused_children import MAX_BYTES
from check_offplan_ad_destinations import capture_time
from check_paused_group_type_readback import OPERATOR_GATES, artifact, read_pinned, verify as verify_groups
from project_first_paid_group_scope import PAID_LOCALES as FIRST_PAID_LOCALES
from purchase_keyword_review import REVIEW_GROUPS


FIRST_PAID_CSV_SHA256 = "dc2df002a8b0f0ab1b6ae10112cbacd98fb6ac6fcd052f79ccde8e9f1604f194"
FIRST_PAID_SCOPE_SHA256 = "9598c0ddc443b70c1d227c90bf5ffacbd8e4b10a3a111b0b7b664b7b9d342a74"
SCOPE_FILE = "PURCHASE_GROUP_SCOPE.private.json"
MANIFEST = "MANIFEST.json"


def project(raw, scope_raw, roster, *, roster_sha256, not_before, before, before_sha256,
            group_validation, group_validation_sha256, after, after_sha256, after_not_before, now=None):
    require(0 < len(raw) <= MAX_BYTES and sha256(raw).hexdigest() == FIRST_PAID_CSV_SHA256,
            "Expected the exact first-paid group CSV")
    require(0 < len(scope_raw) <= MAX_BYTES and sha256(scope_raw).hexdigest() == FIRST_PAID_SCOPE_SHA256,
            "Expected the exact first-paid group scope")
    require(group_validation is not None and after is not None, "Original validation and after captures are required")
    scope = json.loads(scope_raw, object_pairs_hook=unique_fields)
    inputs = {"csv_sha256": FIRST_PAID_CSV_SHA256, "scope_sha256": FIRST_PAID_SCOPE_SHA256,
              "roster_sha256": roster_sha256, "not_before": not_before, "before": before,
              "before_sha256": before_sha256, "now": now}
    validation = verify_validation(raw, scope, roster, **inputs, validation=group_validation,
                                   validation_sha256=group_validation_sha256)
    require(validation["status"] == "MATCHED_VALIDATE_ONLY_RESPONSE" and validation["provider_validation_capture_matched"],
            "Expected the matched original first-paid validate-only response")
    require(capture_time(validation["validation_completed_utc"]) < capture_time(after_not_before),
            "The group after window must start after the validate-only response")
    delta = verify_groups(raw, scope, roster, **inputs, after=after, after_sha256=after_sha256,
                          after_not_before=after_not_before)
    require(delta["status"] == "MATCHED_PAUSED_SEARCH_STANDARD_GROUP_DELTA", "Expected the exact saved group delta")
    saved = json.loads(delta["saved_scope"]["utf8_json"])
    require(len(saved["groups"]) == len(FIRST_PAID_LOCALES)
            and {row["locale"] for row in saved["groups"]} == FIRST_PAID_LOCALES, "Unexpected first-paid group identities")
    selected = [row for row in saved["groups"] if row["locale"] in REVIEW_GROUPS]
    keyword_scope = artifact({**saved, "groups": selected})
    inputs_for_keywords = {SCOPE_FILE: keyword_scope}
    for market in sorted({row["country"] for row in selected}):
        inputs_for_keywords[f"NATIVE_GROUPS_{market}.private.json"] = delta["native_group_readbacks"][market]
    manifest = {"schema": "bsre.offplan.saved-purchase-group-handoff.v1", "account_id": delta["account_id"],
                "first_paid_csv_sha256": FIRST_PAID_CSV_SHA256, "first_paid_scope_sha256": FIRST_PAID_SCOPE_SHA256,
                "roster_sha256": delta["campaign_roster_sha256"], "before_sha256": delta["original_before_sha256"],
                "validation_sha256": validation["validation_capture_sha256"],
                "validation_completed_utc": validation["validation_completed_utc"],
                "after_sha256": delta["original_after_sha256"], "after_not_before_utc": after_not_before,
                "latest_after_utc": delta["latest_after_utc"], "five_saved_scope_sha256": delta["saved_scope"]["sha256"],
                "selected_locales": sorted(REVIEW_GROUPS), "keyword_baseline_required": True,
                "files": {name: value["sha256"] for name, value in inputs_for_keywords.items()},
                "provider_provenance_verified_here": False, **OPERATOR_GATES}
    outputs = {name: value["utf8_json"].encode("utf-8") for name, value in inputs_for_keywords.items()}
    outputs[MANIFEST] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return outputs


def bounded_read(path):
    with path.open("rb") as stream:
        return stream.read(MAX_BYTES + 1)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True)
    for capture in ("campaign-roster", "before", "group-validation", "after"):
        parser.add_argument(f"--{capture}", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", required=True)
    parser.add_argument("--after-not-before", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        roster, roster_pin = read_pinned(args.campaign_roster)
        before, before_pin = read_pinned(args.before)
        validation, validation_pin = read_pinned(args.group_validation)
        after, after_pin = read_pinned(args.after)
        outputs = project(bounded_read(args.csv), bounded_read(args.scope), roster, roster_sha256=roster_pin,
                          not_before=args.not_before, before=before, before_sha256=before_pin,
                          group_validation=validation, group_validation_sha256=validation_pin,
                          after=after, after_sha256=after_pin, after_not_before=args.after_not_before)
        args.out.mkdir()
        for name, data in outputs.items():
            (args.out / name).write_bytes(data)
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **OPERATOR_GATES}))
        return 1
    print(outputs[MANIFEST].decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
