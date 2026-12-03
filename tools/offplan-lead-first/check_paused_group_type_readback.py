"""Reconcile newly saved Standard Search groups using complete original v26 Search captures."""

from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from ads_search_pages import complete_rows, search_request
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, require, roster
from check_native_draft_readback import DUBAI, exact_fields
from check_native_paused_child_apply import verify as reconcile_groups
from check_native_paused_children import MAX_BYTES, paused_scope, verify as verify_batch
from check_offplan_activation_scope import CHILD_SCHEMA, valid_group_id
from check_offplan_ad_destinations import capture_time, valid_digest
from check_uae_activation_scope import AD_GROUP_STATUSES
from compile import single_line
from official_ads_url_inventory import STATUSES, check_entity, identifier, lifecycle


SCHEMA = "bsre.offplan.paused-group-type-search.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_TYPE_SEARCH"
CAPTURE_FIELDS = {"schema", "source", "account_id", "changes_made", "started_at_utc", "completed_at_utc", "pages"}
OPERATOR_GATES = {"provider_requests_executed": 0, "provider_preview_verified": False,
                  "import_readiness": "HOLD", "apply_authorized": False, "activation_authorized": False}


def prepare_request(customer, selected_parents):
    parents = ", ".join(sorted(selected_parents))
    statuses = ", ".join(f"'{status}'" for status in STATUSES)
    return search_request(customer, "ad_group", ("resource_name", "id", "name", "status", "type"),
                          f"campaign.id IN ({parents}) AND ad_group.status IN ({statuses})",
                          ("customer.id", "campaign.id", "campaign.status"))


def read_capture(capture, account, request, earliest, now):
    exact_fields(capture, CAPTURE_FIELDS, "Expected complete original group-type Search pages")
    require(capture["schema"] == SCHEMA and capture["source"] == SOURCE
            and capture["account_id"] == account and capture["changes_made"] is False,
            "Expected a read-only group-type Search capture in the Real Estate account")
    started = capture_time(capture["started_at_utc"])
    completed = capture_time(capture["completed_at_utc"])
    require(earliest <= started <= completed <= now, "Group-type Search capture is outside its action window")
    return complete_rows(capture["pages"], request, require_field_mask=True), completed


def project_children(group_rows, account, parents, captured_at):
    captures = {
        market: {"schema": CHILD_SCHEMA, "account_id": account, "campaign_or_ad_group_changes": False,
                 "campaign_state": "Paused", "captured_at_utc": captured_at.strftime(CAPTURE_TIME_FORMAT),
                 "view": {"campaign_id": parent, "ad_group_statuses": AD_GROUP_STATUSES, "other_filters": []},
                 "view_total": 0, "ad_groups": []}
        for parent, market in parents.items()
    }
    group_types = {}
    customer = account.replace("-", "")
    owner = f"customers/{customer}"
    for row in group_rows:
        exact_fields(row, {"customer", "campaign", "adGroup"}, "Unexpected saved group Search row fields")
        parent, group = identifier(row["campaign"]), identifier(row["adGroup"])
        require(valid_group_id(group) and parent in parents and group not in group_types,
                "Unexpected parent or duplicate saved ad-group ID")
        check_entity(row["customer"], {"id"}, set(), owner)
        check_entity(row["campaign"], {"id", "status"}, set(), f"{owner}/campaigns/{parent}")
        check_entity(row["adGroup"], {"resourceName", "id", "name", "status", "type"}, set(),
                     f"{owner}/adGroups/{group}")
        require(identifier(row["customer"]) == customer, "Saved ad group belongs to another account")
        require(lifecycle(row["campaign"]) == lifecycle(row["adGroup"]) == "PAUSED",
                "The selected parent and every saved group must remain expressly Paused")
        require(row["adGroup"]["type"] == "SEARCH_STANDARD", "Expected the native SEARCH_STANDARD ad-group type")
        child = captures[parents[parent]]
        child["ad_groups"].append({"campaign_id": parent, "ad_group_id": group,
                                   "ad_group_name": single_line(row["adGroup"]["name"]), "explicit_status": "Paused"})
        child["view_total"] += 1
        group_types[group] = row["adGroup"]["type"]
    return captures, group_types


def artifact(document):
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    return {"utf8_json": text, "sha256": sha256(text.encode("utf-8")).hexdigest()}


def verify(raw, scope, campaign_roster, *, csv_sha256, scope_sha256, roster_sha256, not_before,
           before=None, before_sha256=None, after=None, after_sha256=None, after_not_before=None, now=None):
    require(valid_digest(csv_sha256) and sha256(raw).hexdigest() == csv_sha256.lower(), "Group CSV SHA-256 mismatch")
    require(valid_digest(roster_sha256), "Expected the pinned complete account Settings roster")
    require((before is None) == (before_sha256 is None) and (before is None or valid_digest(before_sha256)),
            "Expected the original before capture and its SHA-256 together")
    require((after is None) == (after_sha256 is None) == (after_not_before is None)
            and (after is None or before is not None and valid_digest(after_sha256)),
            "Reconciliation requires original before and after captures, SHA-256 pins and a separate after window")
    preflight = verify_batch(raw, scope, "groups", scope_sha256=scope_sha256)
    account, _, protected_parent, _, groups = paused_scope(scope, "groups")
    selected_parents = {group["campaign_id"]: group["country"] for group in groups.values()}
    campaigns = roster(campaign_roster, account)
    require(protected_parent not in selected_parents
            and all(campaigns.get(parent, {}).get("campaign_state") == "Paused"
                    for parent in (*selected_parents, protected_parent)),
            "Every chosen parent and the protected UAE parent must exist and remain Paused")
    now = datetime.now(timezone.utc) if now is None else now
    start = capture_time(not_before)
    roster_time = capture_time(campaign_roster["captured_at_utc"])
    require(start <= roster_time <= now and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Complete account Settings roster must be inside the current Dubai-day action window")
    request = prepare_request(account.replace("-", ""), selected_parents)
    result = {"account_id": account, "csv_sha256": preflight["csv_sha256"],
              "scope_sha256": scope_sha256.lower(), "campaign_roster_sha256": roster_sha256.lower(),
              "selected_groups": len(groups), **OPERATOR_GATES}
    if before is None:
        return {**result, "status": "GROUP_TYPE_SEARCH_REQUEST_ONLY", "capture_schema": SCHEMA,
                "capture_source": SOURCE, "request": request}
    old_rows, before_time = read_capture(before, account, request, roster_time, now)
    require(not old_rows, "Chosen paused parents already contain an ad group in the all-status baseline")
    result.update(original_before_sha256=before_sha256.lower(), latest_before_utc=before_time.strftime(CAPTURE_TIME_FORMAT))
    if after is None:
        return {**result, "status": "MATCHED_EMPTY_PAUSED_GROUP_TYPE_BASELINE"}
    after_start = capture_time(after_not_before)
    require(before_time < after_start <= now, "After window must begin after the complete original before capture")
    new_rows, after_time = read_capture(after, account, request, after_start, now)
    previous, _ = project_children(old_rows, account, selected_parents, before_time)
    current, types = project_children(new_rows, account, selected_parents, after_time)
    previous_artifacts = {market: artifact(capture) for market, capture in previous.items()}
    current_artifacts = {market: artifact(capture) for market, capture in current.items()}
    delta, saved_scope = reconcile_groups(
        raw, scope, scope_sha256=scope_sha256, before=previous,
        before_sha256={market: data["sha256"] for market, data in previous_artifacts.items()},
        after=current, after_sha256={market: data["sha256"] for market, data in current_artifacts.items()},
        not_before=not_before, after_not_before=after_not_before, now=now,
    )
    return {**result, "status": "MATCHED_PAUSED_SEARCH_STANDARD_GROUP_DELTA",
            "original_after_sha256": after_sha256.lower(), "latest_after_utc": after_time.strftime(CAPTURE_TIME_FORMAT),
            "group_types_by_id": types, "native_group_delta": delta, "saved_scope": artifact(saved_scope),
            "native_group_readbacks": current_artifacts}


def read_pinned(arguments):
    path, pin = arguments
    require(valid_digest(pin), "Invalid scope or capture SHA-256")
    return pinned_capture(Path(path), pin), pin


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--csv", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--scope", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--campaign-roster", nargs=2, metavar=("FILE", "SHA256"), required=True)
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC", required=True)
    parser.add_argument("--request", action="store_true", help="Print the exact read-only Search request")
    parser.add_argument("--before", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--after-not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    try:
        require(args.request != (args.before is not None) and (not args.request or args.after is None),
                "Choose request preparation or supply an original before capture")
        csv_file, csv_pin = args.csv
        with Path(csv_file).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        scope, scope_pin = read_pinned(args.scope)
        campaign_roster, roster_pin = read_pinned(args.campaign_roster)
        before, before_pin = read_pinned(args.before) if args.before is not None else (None, None)
        after, after_pin = read_pinned(args.after) if args.after is not None else (None, None)
        result = verify(raw, scope, campaign_roster, csv_sha256=csv_pin, scope_sha256=scope_pin,
                        roster_sha256=roster_pin, not_before=args.not_before, before=before, before_sha256=before_pin,
                        after=after, after_sha256=after_pin, after_not_before=args.after_not_before)
    except (OSError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error), **OPERATOR_GATES}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
