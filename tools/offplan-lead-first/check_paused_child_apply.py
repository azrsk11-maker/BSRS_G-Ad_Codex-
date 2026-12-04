"""Reconcile an approved paused Ads mutation with its original Search captures."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json

import build_paused_keyword_validation as keyword_validation
import build_paused_rsa_validation as rsa_validation
import check_paused_keyword_inventory as keyword_inventory
import check_paused_rsa_inventory as rsa_inventory
from check_ads_settings_readback import require
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_group_type_readback import artifact
from project_saved_purchase_groups import APPLY_FIELDS, APPROVAL_FIELDS


KINDS = {
    "keyword": (keyword_validation, keyword_inventory, "keywords", "criterion_resource_name"),
    "rsa": (rsa_validation, rsa_inventory, "ads", "ad_group_ad_resource_name"),
}
CHILD_APPROVAL_FIELDS = (APPROVAL_FIELDS - {"first_paid_scope_sha256"}) | {"scope_sha256", "review_sha256"}


def verify(kind, scope, review, children, *, scope_sha256, review_sha256, child_pins, not_before,
           before, before_sha256, validation, validation_sha256, approval, approval_sha256,
           apply, apply_sha256, after, after_sha256, after_not_before, now=None):
    require(kind in KINDS, "Expected keyword or RSA Apply evidence")
    require(all(valid_digest(pin) for pin in (approval_sha256, apply_sha256, validation_sha256, after_sha256)),
            "Expected pinned original Apply, approval, validation and after captures")
    builder, inventory, rows_key, resource_key = KINDS[kind]
    now = datetime.now(timezone.utc) if now is None else now
    baseline = dict(scope_sha256=scope_sha256, review_sha256=review_sha256, not_before=not_before,
                    before=before, before_sha256=before_sha256, now=now)
    pins_arg = "child_pins" if kind == "keyword" else "capture_pins"
    validated = builder.build(scope, review, children, **baseline, **{pins_arg: child_pins},
                              validation=validation, validation_sha256=validation_sha256)
    require(validated["status"] == "MATCHED_VALIDATE_ONLY_RESPONSE", "Expected a matched original validation")
    delta = inventory.verify(scope, review, children, **baseline, child_pins=child_pins, after=after,
                             after_sha256=after_sha256, after_not_before=after_not_before)
    account = validated["account_id"]
    require(isinstance(apply, dict) and apply.keys() == APPLY_FIELDS
            and apply["schema"] == f"bsre.offplan.paused-{kind}-apply-capture.v1"
            and apply["source"] == f"AUTHENTICATED_GOOGLE_ADS_PAUSED_{kind.upper()}_APPLY",
            "Expected the original paused child Apply capture")
    require(isinstance(approval, dict) and approval.keys() == CHILD_APPROVAL_FIELDS
            and approval["schema"] == f"bsre.offplan.paused-{kind}-apply-approval.v1"
            and approval["source"] == f"EXPLICIT_OWNER_PAUSED_{kind.upper()}_APPLY_APPROVAL",
            "Expected the explicit paused child Apply approval record")
    require(apply["account_id"] == approval["account_id"] == delta["account_id"] == account
            and apply["approval_sha256"] == approval_sha256.lower()
            and apply["validation_sha256"] == approval["validation_sha256"] == validation_sha256.lower()
            and approval["before_sha256"] == delta["before_sha256"]
            and approval["scope_sha256"] == scope_sha256.lower()
            and approval["review_sha256"] == review_sha256.lower()
            and valid_digest(approval["decision_evidence_sha256"]),
            "Apply does not bind the approved account, scope, review, baseline and validation")
    request = validated["request"]
    expected = {**request, "body": {**request["body"], "validateOnly": False}}
    request_pin = artifact(expected)["sha256"]
    require(artifact(apply["request"])["sha256"] == approval["apply_request_sha256"] == request_pin,
            "Apply must match the exact approved create-only request with validation switched off")
    approved, expires = (capture_time(approval[key]) for key in ("approved_at_utc", "valid_until_utc"))
    started, completed = (capture_time(apply[key]) for key in ("started_at_utc", "completed_at_utc"))
    require(capture_time(validated["validation_completed_utc"]) <= approved <= started <= completed
            <= min(expires, capture_time(after_not_before)),
            "Apply must follow validation and approval and finish before the after Search")
    response = apply["response"]
    require(type(apply["http_status"]) is int and apply["http_status"] == 200
            and isinstance(response, dict) and response.keys() == {"results"},
            "Expected successful original Apply results")
    rows = delta[rows_key]
    results = response["results"]
    require(isinstance(results, list) and len(results) == len(rows)
            and all(isinstance(row, dict) and row.keys() == {"resourceName"}
                    and isinstance(row["resourceName"], str) for row in results)
            and {row["resourceName"] for row in results} == {row[resource_key] for row in rows},
            "Apply resource IDs differ from the exact paused after Search")
    return {**delta, "status": "MATCHED_PAUSED_CHILD_APPLY_CAPTURE", "kind": kind,
            "provider_apply_capture_matched": True, "provider_provenance_verified_here": False,
            "validation_sha256": validation_sha256.lower(), "approval_sha256": approval_sha256.lower(),
            "apply_sha256": apply_sha256.lower(), "apply_completed_utc": apply["completed_at_utc"],
            "apply_authorized": False, "activation_authorized": False}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=KINDS)
    for name in ("scope", "review", "before", "validation", "approval", "apply", "after"):
        parser.add_argument(f"--{name}", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--children", action="append", nargs=3, metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", required=True)
    parser.add_argument("--after-not-before", required=True)
    args = parser.parse_args()
    try:
        scope, scope_pin = keyword_inventory.read_pinned(args.scope)
        review, review_pin = keyword_inventory.read_pinned(args.review)
        children, child_pins = {}, {}
        for market, path, pin in args.children:
            require(market not in children, "Duplicate native group readback market")
            children[market], child_pins[market] = keyword_inventory.read_pinned((path, pin))
        captures = {}
        for name in ("before", "validation", "approval", "apply", "after"):
            captures[name], captures[f"{name}_sha256"] = keyword_inventory.read_pinned(getattr(args, name))
        result = verify(args.kind, scope, review, children, scope_sha256=scope_pin, review_sha256=review_pin,
                        child_pins=child_pins, not_before=args.not_before, after_not_before=args.after_not_before,
                        **captures)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error),
                          "apply_authorized": False, "activation_authorized": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
