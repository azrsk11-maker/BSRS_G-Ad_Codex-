"""Project the pinned seven-group packet onto the rehearsed first paid scope."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from check_ads_settings_readback import require, unique_fields
from check_native_paused_children import HEADERS, MAX_BYTES, paused_scope, verify as verify_batch
from check_paused_group_type_readback import OPERATOR_GATES, artifact


ORIGINAL_CSV_SHA256 = "fdc6d127d3926a56d643b6beb88f3ea0ce4282e57a5b92bbf2551b86a7aed7a7"
ORIGINAL_SCOPE_SHA256 = "4c23e1df8a24c1d6904ef12d57a54e779d2d90166099c8122c7c0ff0ff3c1fb8"
PAID_LOCALES = frozenset(("de-DE", "en-DE", "en-FR", "en-IN", "en-TW"))
INTAKE_ONLY_LOCALES = frozenset(("fr-FR", "zh-Hant-TW"))
GROUP_CSV = "FIRST_PAID_GROUPS_HELD.private.csv"
GROUP_SCOPE = "FIRST_PAID_GROUP_SCOPE.private.json"
MANIFEST = "MANIFEST.json"


def bounded_read(path):
    with path.open("rb") as stream:
        return stream.read(MAX_BYTES + 1)


def project(original_csv, original_scope):
    require(0 < len(original_csv) <= MAX_BYTES and sha256(original_csv).hexdigest() == ORIGINAL_CSV_SHA256,
            "Expected the exact reviewed seven-group CSV")
    require(0 < len(original_scope) <= MAX_BYTES and sha256(original_scope).hexdigest() == ORIGINAL_SCOPE_SHA256,
            "Expected the exact reviewed seven-group scope")
    scope = json.loads(original_scope, object_pairs_hook=unique_fields)
    verify_batch(original_csv, scope, "groups", scope_sha256=ORIGINAL_SCOPE_SHA256)
    account, _, _, _, groups = paused_scope(scope, "groups")
    require(len(groups) == 7 and {row["locale"] for row in groups.values()} == PAID_LOCALES | INTAKE_ONLY_LOCALES,
            "The reviewed source must contain all seven locale groups")

    selected = {key: row for key, row in groups.items() if row["locale"] in PAID_LOCALES}
    data = StringIO(newline="")
    writer = csv.DictWriter(data, fieldnames=HEADERS["groups"], lineterminator="\n")
    writer.writeheader()
    reader = csv.DictReader(StringIO(original_csv.decode("utf-8-sig"), newline=""), strict=True)
    writer.writerows(row for row in reader if (row["Campaign ID"], row["Ad group"]) in selected)
    projected_csv = data.getvalue().encode("utf-8")
    projected_scope = {**scope, "groups": list(selected.values())}
    encoded_scope = artifact(projected_scope)
    verified = verify_batch(projected_csv, projected_scope, "groups", scope_sha256=encoded_scope["sha256"])
    require(verified["rows"] == len(PAID_LOCALES), "The projected CSV is missing reviewed locale groups")

    manifest = {"schema": "bsre.offplan.first-paid-paused-group-packet.v1", "account_id": account,
                "original_csv_sha256": ORIGINAL_CSV_SHA256, "original_scope_sha256": ORIGINAL_SCOPE_SHA256,
                "files": {GROUP_CSV: verified["csv_sha256"], GROUP_SCOPE: encoded_scope["sha256"]},
                "selected_locales": sorted(PAID_LOCALES), "intake_only_locales": sorted(INTAKE_ONLY_LOCALES),
                "original_all_status_group_baseline_required": True, **OPERATOR_GATES}
    return {GROUP_CSV: projected_csv, GROUP_SCOPE: encoded_scope["utf8_json"].encode("utf-8"),
            MANIFEST: (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        outputs = project(bounded_read(args.csv), bounded_read(args.scope))
        if args.verify:
            require({path.name for path in args.out.iterdir()} == outputs.keys(), "Projected output roster changed")
            require(all(bounded_read(args.out / name) == data for name, data in outputs.items()),
                    "Projected output bytes changed")
        else:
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
