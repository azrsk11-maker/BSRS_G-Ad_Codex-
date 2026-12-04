"""List held first-paid copy options and project explicit choices for offline review."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from check_ads_settings_readback import require, unique_fields
from check_native_paused_children import RSA_REVIEW_SCHEMA, SITE, paused_scope
from check_paused_group_type_readback import OPERATOR_GATES, artifact
from project_saved_purchase_groups import FIRST_PAID_LOCALES, FIRST_PAID_SCOPE_SHA256, bounded_read


LEDGER_SHA256 = "b6236df1b39f0c56ddd6a151d62d1fe459dfc572b16d8df179a51010a5a0ae96"
ROUTE_RECEIPT_SHA256 = "78ce6d437db2adf0d53939aa72735808a8297736d1a1d716b7739beca3bfb041"
MANIFEST = "MANIFEST.json"
REVIEW = "FIRST_PAID_RSA_REVIEW.private.json"


def read_exact(raw, pin, description):
    require(sha256(raw).hexdigest() == pin, f"Expected the exact {description}")
    return json.loads(raw, object_pairs_hook=unique_fields)


def project(scope_raw, ledger_raw, route_receipt_raw, *, choices=None):
    scope = read_exact(scope_raw, FIRST_PAID_SCOPE_SHA256, "first-paid group scope")
    ledger = read_exact(ledger_raw, LEDGER_SHA256, "held RSA ledger")
    routes = read_exact(route_receipt_raw, ROUTE_RECEIPT_SHA256, "isolated paid route receipt")
    account, _, _, _, planned = paused_scope(scope, "groups")
    require(ledger["schema"] == "bsre.offplan.held-rsa-candidates.v1" and ledger["account_id"] == account
            and ledger["provider_payloads"] == ledger["approved_variants"] == 0 and routes["status"] == "PASS",
            "Expected held copy and isolated route evidence for the Real Estate account")
    require(len(planned) == len(FIRST_PAID_LOCALES)
            and {row["locale"] for row in planned.values()} == FIRST_PAID_LOCALES, "Unexpected first-paid group scope")
    slots = {row["locale"]: row for row in ledger["slots"]}
    require(len(slots) == len(ledger["slots"]) == 7 and FIRST_PAID_LOCALES <= slots.keys(),
            "Expected the seven original held locale slots")
    if choices is not None:
        require(isinstance(choices, dict) and choices.keys() == FIRST_PAID_LOCALES,
                "Supply an explicit choice for each of the five paid locales")

    options, selected = {}, []
    for group in planned.values():
        locale = group["locale"]
        slot = slots[locale]
        identity = {key: group[key] for key in ("country", "locale", "campaign_id", "ad_group_name")}
        path = slot["proposed_root_path"]
        observed = routes["profile_routes"][path]
        require(all(slot[key] == value for key, value in identity.items())
                and slot["selected_variant"] is slot["ad_group_id"] is slot["authorized_final_url"] is None
                and path == f"/off-plan-dubai-{locale.lower()}/" and observed["ads_configured"] is True
                and observed["intake_available"] is True and observed["default_denied"] is True,
                "Held copy does not match the exact rehearsed paid group and route")
        variants = slot["variants"]
        options[locale] = {"proposed_root_path": path,
                           "available_variants": sorted(variants),
                           "selected_for_rehearsal": None if choices is None else choices[locale]}
        if choices is not None:
            variant = choices[locale]
            require(isinstance(variant, str) and variant in variants, "Selected copy is outside its exact held slot")
            copy_fields = {key: variants[variant][key] for key in ("source_sha256", "headlines", "descriptions")}
            selected.append({**identity, "final_url": SITE + path, **copy_fields})

    outputs = {}
    manifest = {"schema": "bsre.offplan.first-paid-rsa-review-options.v1", "account_id": account,
                "group_scope_sha256": FIRST_PAID_SCOPE_SHA256, "rsa_ledger_sha256": LEDGER_SHA256,
                "isolated_route_receipt_sha256": ROUTE_RECEIPT_SHA256, "options": options,
                "rsa_review_sha256": None, "copy_approval_verified": False, "hosted_destinations_verified": False,
                **OPERATOR_GATES}
    if selected:
        product = artifact({"schema": RSA_REVIEW_SCHEMA, "account_id": account, "status": "HOLD",
                            "apply_authorized": False, "ads": selected})
        outputs[REVIEW] = product["utf8_json"].encode("utf-8")
        manifest["rsa_review_sha256"] = product["sha256"]
    outputs[MANIFEST] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return outputs


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("scope", "ledger", "route-receipt", "choices", "out"):
        parser.add_argument(f"--{name}", type=Path, required=name != "choices")
    args = parser.parse_args()
    try:
        choices = None if args.choices is None else json.loads(bounded_read(args.choices), object_pairs_hook=unique_fields)
        require(args.choices is None or choices is not None, "Missing explicit copy choices")
        outputs = project(bounded_read(args.scope), bounded_read(args.ledger), bounded_read(args.route_receipt),
                          choices=choices)
        args.out.mkdir()
        for name, data in outputs.items():
            (args.out / name).write_bytes(data)
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **OPERATOR_GATES}))
        return 1
    print(outputs[MANIFEST].decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
