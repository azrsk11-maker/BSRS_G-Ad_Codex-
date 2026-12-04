"""Reconcile saved paused groups from pinned before-and-after Ads readbacks."""

from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, read_plan, require
from check_native_draft_readback import exact_fields
from check_native_paused_children import CHILD_FIELDS, GROUP_FIELDS, MAX_BYTES, verify as verify_batch
from check_offplan_activation_scope import check_market_children
from check_offplan_ad_destinations import capture_time, valid_digest


MATCHED = "MATCHED_PAUSED_GROUP_CREATION_DELTA"


def verify(raw, scope, *, scope_sha256, before, before_sha256, after, after_sha256,
           not_before, after_not_before, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    preflight = verify_batch(raw, scope, "groups", scope_sha256=scope_sha256, children=before,
                             children_sha256=before_sha256, not_before=not_before, now=now)
    require(preflight["native_scope_verified"], "Complete native group creation preflight is required")
    require(isinstance(after, dict) and isinstance(after_sha256, dict)
            and after.keys() == after_sha256.keys() == before.keys()
            and all(valid_digest(pin) for pin in after_sha256.values()),
            "Require one pinned after readback per selected market")
    after_start = capture_time(after_not_before)
    require(capture_time(preflight["latest_native_readback_utc"]) < after_start <= now,
            "The after window must start after all before readbacks and by the verification time")

    plan, _ = read_plan()
    uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
    seen = {uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"]}
    expected = {market: set() for market in before}
    for row in scope["groups"]:
        expected[row["country"]].add(row["ad_group_name"])

    saved_ids = {}
    after_times = []
    for market, capture in after.items():
        exact_fields(capture, CHILD_FIELDS, "Incomplete native after readback")
        require(capture["campaign_state"] == "Paused", "The exact parent must remain explicitly Paused")
        observed = capture_time(capture["captured_at_utc"])
        require(after_start <= observed <= now, "Native after readback is outside the verification window")
        after_times.append(observed)
        rows = capture["ad_groups"]
        require(isinstance(rows, list), "Missing native after ad-group rows")
        for row in rows:
            exact_fields(row, GROUP_FIELDS, "Incomplete native after ad-group identity or status")

        prior = before[market]
        observed_ids = check_market_children(capture, preflight["account_id"], prior["view"]["campaign_id"],
                                             set(), "Paused")
        require(not seen.intersection(observed_ids), "An ad-group ID appears under multiple or protected parents")
        seen.update(observed_ids)
        by_id = {row["ad_group_id"]: row for row in rows}
        require(all(by_id.get(row["ad_group_id"]) == row for row in prior["ad_groups"]),
                "A prior native ad-group row is missing or changed")
        prior_ids = {row["ad_group_id"] for row in prior["ad_groups"]}
        added = [by_id[identity] for identity in observed_ids - prior_ids]
        require(len(added) == len(expected[market])
                and {row["ad_group_name"] for row in added if row["explicit_status"] == "Paused"} == expected[market],
                "New native groups differ from the exact reviewed paused additions")
        saved_ids.update({(market, row["ad_group_name"]): row["ad_group_id"] for row in added})

    saved_groups = [dict(row, ad_group_id=saved_ids[row["country"], row["ad_group_name"]]) for row in scope["groups"]]
    saved_scope = dict(scope, groups=saved_groups)
    receipt = {
        "status": MATCHED, "account_id": preflight["account_id"], "groups_added": len(saved_groups),
        "csv_sha256": preflight["csv_sha256"], "scope_sha256": preflight["scope_sha256"],
        "before_sha256": preflight["native_readback_sha256"],
        "after_sha256": {market: pin.lower() for market, pin in sorted(after_sha256.items())},
        "earliest_before_utc": preflight["earliest_native_readback_utc"],
        "latest_before_utc": preflight["latest_native_readback_utc"],
        "after_not_before_utc": after_start.strftime(CAPTURE_TIME_FORMAT),
        "earliest_after_utc": min(after_times).strftime(CAPTURE_TIME_FORMAT),
        "latest_after_utc": max(after_times).strftime(CAPTURE_TIME_FORMAT),
        "provider_preview_verified": False, "import_readiness": "HOLD", "apply_authorized": False,
    }
    return receipt, saved_scope


def pinned_readbacks(arguments):
    captures, pins = {}, {}
    for market, filename, pin in arguments:
        require(market not in pins and valid_digest(pin), "Duplicate child market or invalid capture pin")
        captures[market] = pinned_capture(Path(filename), pin)
        pins[market] = pin
    return captures, pins


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("csv_sha256")
    parser.add_argument("scope", type=Path)
    parser.add_argument("scope_sha256")
    parser.add_argument("--before", nargs=3, action="append", metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--after", nargs=3, action="append", metavar=("MARKET", "FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--after-not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--saved-scope-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.csv.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES and valid_digest(args.csv_sha256)
                and sha256(raw).hexdigest() == args.csv_sha256.lower(), "CSV size or SHA-256 mismatch")
        scope = pinned_capture(args.scope, args.scope_sha256)
        before, before_pins = pinned_readbacks(args.before)
        after, after_pins = pinned_readbacks(args.after)
        receipt, saved_scope = verify(raw, scope, scope_sha256=args.scope_sha256, before=before,
                                      before_sha256=before_pins, after=after, after_sha256=after_pins,
                                      not_before=args.not_before, after_not_before=args.after_not_before)
        scope_bytes = (json.dumps(saved_scope, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        output = args.saved_scope_output.open("xb")
        try:
            with output:
                output.write(scope_bytes)
        except OSError:
            args.saved_scope_output.unlink(missing_ok=True)
            raise
        receipt["saved_scope_sha256"] = sha256(scope_bytes).hexdigest()
    except (OSError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        receipt = {"status": "HOLD", "reason": str(error), "provider_preview_verified": False,
                   "import_readiness": "HOLD", "apply_authorized": False}
    print(json.dumps(receipt))
    return int(receipt["status"] == "HOLD")


if __name__ == "__main__":
    raise SystemExit(main())
