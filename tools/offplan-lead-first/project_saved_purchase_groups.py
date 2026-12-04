"""Prepare held keyword inputs from the exact first-paid group capture chain."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path

from build_paused_group_validation import build as verify_validation
from check_ads_settings_readback import require, unique_fields
from check_native_paused_children import MAX_BYTES
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_group_type_readback import OPERATOR_GATES, artifact, read_pinned, verify as verify_groups
from project_first_paid_group_scope import PAID_LOCALES as FIRST_PAID_LOCALES
from purchase_keyword_review import REVIEW_GROUPS


FIRST_PAID_CSV_SHA256 = "dc2df002a8b0f0ab1b6ae10112cbacd98fb6ac6fcd052f79ccde8e9f1604f194"
FIRST_PAID_SCOPE_SHA256 = "9598c0ddc443b70c1d227c90bf5ffacbd8e4b10a3a111b0b7b664b7b9d342a74"
SCOPE_FILE = "PURCHASE_GROUP_SCOPE.private.json"
MANIFEST = "MANIFEST.json"
APPLY_SCHEMA = "bsre.offplan.paused-group-apply-capture.v1"
APPLY_SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_APPLY"
APPROVAL_SCHEMA = "bsre.offplan.paused-group-apply-approval.v1"
APPROVAL_SOURCE = "EXPLICIT_OWNER_PAUSED_GROUP_APPLY_APPROVAL"
APPLY_FIELDS = {
    "schema", "source", "account_id", "approval_sha256", "validation_sha256",
    "started_at_utc", "completed_at_utc", "request", "http_status", "response",
}
APPROVAL_FIELDS = {
    "schema", "source", "account_id", "first_paid_scope_sha256", "before_sha256", "validation_sha256",
    "apply_request_sha256", "decision_evidence_sha256", "approved_at_utc", "valid_until_utc",
}


def verify_apply(apply, apply_pin, approval, approval_pin, validation, delta, saved, after_not_before):
    require(isinstance(apply, dict) and apply.keys() == APPLY_FIELDS
            and apply["schema"] == APPLY_SCHEMA and apply["source"] == APPLY_SOURCE,
            "Expected the original paused-group Apply capture")
    require(isinstance(approval, dict) and approval.keys() == APPROVAL_FIELDS
            and approval["schema"] == APPROVAL_SCHEMA and approval["source"] == APPROVAL_SOURCE,
            "Expected separate explicit approval for the paused-group Apply")
    require(apply["account_id"] == approval["account_id"] == delta["account_id"]
            and apply["approval_sha256"] == approval_pin.lower()
            and apply["validation_sha256"] == approval["validation_sha256"] == validation["validation_capture_sha256"]
            and approval["before_sha256"] == delta["original_before_sha256"]
            and approval["first_paid_scope_sha256"] == FIRST_PAID_SCOPE_SHA256
            and valid_digest(approval["decision_evidence_sha256"]),
            "Apply and its approval must bind the same account, scope and original before and validation captures")

    validated = validation["request"]
    expected_request = {**validated, "body": {**validated["body"], "validateOnly": False}}
    request = apply["request"]
    require(request == expected_request and request["body"]["validateOnly"] is False
            and request["body"]["partialFailure"] is False
            and approval["apply_request_sha256"] == artifact(request)["sha256"],
            "Apply request must match the approved paused operations and differ from validation only by validateOnly")
    approved, expires = (capture_time(approval[key]) for key in ("approved_at_utc", "valid_until_utc"))
    started, completed = (capture_time(apply[key]) for key in ("started_at_utc", "completed_at_utc"))
    require(capture_time(validation["validation_completed_utc"]) <= approved <= started <= completed
            <= min(expires, capture_time(after_not_before)),
            "Apply must follow validation and approval, complete within its authority window, and precede the after Search")

    response = apply["response"]
    require(type(apply["http_status"]) is int and apply["http_status"] == 200
            and isinstance(response, dict) and response.keys() == {"results"},
            "Expected a successful Apply response without partial failure or error fields")
    results = response["results"]
    require(isinstance(results, list) and len(results) == len(saved["groups"])
            and all(isinstance(row, dict) and row.keys() == {"resourceName"}
                    and isinstance(row["resourceName"], str) for row in results),
            "Expected one exact resource result per paused group")
    customer = delta["account_id"].replace("-", "")
    expected = {f"customers/{customer}/adGroups/{row['ad_group_id']}" for row in saved["groups"]}
    require({row["resourceName"] for row in results} == expected,
            "Apply resource IDs differ from the exact paused after Search")
    return {"provider_apply_capture_matched": True, "group_apply_sha256": apply_pin.lower(),
            "apply_approval_sha256": approval_pin.lower(), "apply_completed_utc": apply["completed_at_utc"]}


def project(raw, scope_raw, roster, *, roster_sha256, not_before, before, before_sha256,
            group_validation, group_validation_sha256, after, after_sha256, after_not_before,
            group_apply=None, group_apply_sha256=None, apply_approval=None, apply_approval_sha256=None, now=None):
    require(0 < len(raw) <= MAX_BYTES and sha256(raw).hexdigest() == FIRST_PAID_CSV_SHA256,
            "Expected the exact first-paid group CSV")
    require(0 < len(scope_raw) <= MAX_BYTES and sha256(scope_raw).hexdigest() == FIRST_PAID_SCOPE_SHA256,
            "Expected the exact first-paid group scope")
    require(group_validation is not None and after is not None, "Original validation and after captures are required")
    apply_inputs = (group_apply, group_apply_sha256, apply_approval, apply_approval_sha256)
    has_apply = any(value is not None for value in apply_inputs)
    require(not has_apply or (all(value is not None for value in apply_inputs)
                              and valid_digest(group_apply_sha256) and valid_digest(apply_approval_sha256)),
            "Apply reconciliation requires both original Apply and separate approval captures with SHA-256 pins")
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
    if has_apply:
        manifest.update(verify_apply(group_apply, group_apply_sha256, apply_approval, apply_approval_sha256,
                                     validation, delta, saved, after_not_before))
        manifest["schema"] = "bsre.offplan.saved-purchase-group-handoff.v2"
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
    for capture in ("group-apply", "apply-approval"):
        parser.add_argument(f"--{capture}", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--not-before", required=True)
    parser.add_argument("--after-not-before", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        roster, roster_pin = read_pinned(args.campaign_roster)
        before, before_pin = read_pinned(args.before)
        validation, validation_pin = read_pinned(args.group_validation)
        after, after_pin = read_pinned(args.after)
        group_apply, group_apply_pin = read_pinned(args.group_apply) if args.group_apply else (None, None)
        approval, approval_pin = read_pinned(args.apply_approval) if args.apply_approval else (None, None)
        outputs = project(bounded_read(args.csv), bounded_read(args.scope), roster, roster_sha256=roster_pin,
                          not_before=args.not_before, before=before, before_sha256=before_pin,
                          group_validation=validation, group_validation_sha256=validation_pin,
                          after=after, after_sha256=after_pin, after_not_before=args.after_not_before,
                          group_apply=group_apply, group_apply_sha256=group_apply_pin,
                          apply_approval=approval, apply_approval_sha256=approval_pin)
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
