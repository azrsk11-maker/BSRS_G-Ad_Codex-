"""Prepare scoped Google Ads Search reads and assemble their saved negative inventory offline."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
import re

from ads_search_pages import complete_rows
from check_ads_settings_readback import pinned_capture
from check_official_ads_readback import ACCOUNT, CUSTOMER
from check_offplan_activation_scope import valid_group_id
from check_offplan_ad_destinations import capture_time, valid_digest
from release_review_ads import planned_scope
from release_review_negatives import SCHEMA, SOURCE, criteria, require


CAPTURE_SCHEMA = "bsre.offplan.google-ads-negative-search-pages.v1"
MAX_PAGE_CAPTURE_BYTES = 32 * 1024 * 1024
RESOURCE = re.compile(r"customers/([0-9]{10})/sharedSets/([1-9][0-9]{0,18})")
ACCOUNT_TYPE = "ACCOUNT_LEVEL_NEGATIVE_KEYWORDS"
CAMPAIGN_TYPE = "NEGATIVE_KEYWORDS"
LIST_TYPES = {ACCOUNT_TYPE, CAMPAIGN_TYPE, "BRANDS", "NEGATIVE_PLACEMENTS", "RETAIL_FILTER",
              "VERTICAL_ADS_ITEM_GROUP_RULE_LIST", "WEBPAGES"}
SET_FIELDS = ("resource_name", "id", "type", "status", "member_count")
CRITERION_FIELDS = ("resource_name", "criterion_id", "type", "keyword.text", "keyword.match_type")


def search(owner, resource, fields, condition, attributed=()):
    select = ", ".join([*(f"{resource}.{field}" for field in fields), *attributed])
    query = f"SELECT {select} FROM {resource} WHERE {condition}"
    return {"method": "POST", "url": f"https://googleads.googleapis.com/v26/customers/{owner}/googleAds:search",
            "body": {"query": query, "searchSettings": {"returnTotalResultsCount": True}}}


def resource_name(owner, collection, identity):
    return f"customers/{owner}/{collection}/{identity}"


def values(names):
    return ", ".join(f"'{name}'" for name in sorted(names))


def direct_query(resource, parent, names, attributed=()):
    condition = (f"{resource}.{parent} IN ({values(names)}) AND {resource}.type = 'KEYWORD' "
                 f"AND {resource}.negative = TRUE AND {resource}.status IN ('ENABLED', 'PAUSED')")
    return search(CUSTOMER, resource, (*CRITERION_FIELDS, parent, "negative", "status"), condition, attributed)


def selected_parents(scope):
    account, pools, selected, _ = planned_scope(scope)
    require(account == ACCOUNT, "Only the recorded Real Estate account is supported")
    return {group: pools[country]["id"] for country, groups in selected.items() for group in groups}


def queries(groups):
    return {
        "account_lists": search(CUSTOMER, "customer_negative_criterion",
            ("resource_name", "id", "type", "negative_keyword_list.shared_set"),
            "customer_negative_criterion.type = 'NEGATIVE_KEYWORD_LIST'"),
        "campaign_criteria": direct_query("campaign_criterion", "campaign",
            {resource_name(CUSTOMER, "campaigns", parent) for parent in groups.values()}),
        "group_criteria": direct_query("ad_group_criterion", "ad_group",
            {resource_name(CUSTOMER, "adGroups", group) for group in groups}, ("ad_group.campaign",)),
        "campaign_links": search(CUSTOMER, "campaign_shared_set",
            ("resource_name", "campaign", "shared_set", "status"), "campaign_shared_set.status = 'ENABLED'"),
        "shared_sets": search(CUSTOMER, "shared_set", SET_FIELDS, "shared_set.status = 'ENABLED'"),
    }


def identifier(value):
    result = str(value)
    require(valid_group_id(result), "Invalid native resource ID")
    return result


def shared_id(name):
    match = RESOURCE.fullmatch(name) if isinstance(name, str) else None
    require(match is not None, "Invalid shared list resource name")
    return match.groups()


def install_unique(target, identity, row):
    require(identity not in target, "Duplicate native resource in Search pages")
    target[identity] = row


def captured(capture, requests):
    require(isinstance(capture, dict) and capture.keys() == {
        "schema", "account_id", "scope_sha256", "observed_at_utc", "requests",
    } and capture["schema"] == CAPTURE_SCHEMA and capture["account_id"] == ACCOUNT
            and valid_digest(capture["scope_sha256"]) and isinstance(capture["requests"], dict),
            "Invalid Real Estate Search capture")
    capture_time(capture["observed_at_utc"])
    return {name: complete_rows(capture["requests"][name], request) for name, request in requests.items()}


def bindings(rows):
    account_lists, attached = {}, defaultdict(set)
    criterion_ids, link_ids = set(), set()
    for wrapper in rows["account_lists"]:
        row = wrapper["customerNegativeCriterion"]
        criterion = identifier(row["id"])
        name = row["negativeKeywordList"]["sharedSet"]
        shared_id(name)
        require(row["type"] == "NEGATIVE_KEYWORD_LIST"
                and row["resourceName"] == resource_name(CUSTOMER, "customerNegativeCriteria", criterion)
                and criterion not in criterion_ids,
                "Unexpected account negative-list binding")
        criterion_ids.add(criterion)
        install_unique(account_lists, name, criterion)
    for wrapper in rows["campaign_links"]:
        row = wrapper["campaignSharedSet"]
        parent = identifier(row["campaign"].rsplit("/", 1)[-1])
        name = row["sharedSet"]
        _, list_id = shared_id(name)
        require(row["status"] == "ENABLED" and row["campaign"] == resource_name(CUSTOMER, "campaigns", parent)
                and row["resourceName"] == resource_name(CUSTOMER, "campaignSharedSets", f"{parent}~{list_id}")
                and row["resourceName"] not in link_ids, "Unexpected or duplicate campaign shared-list binding")
        link_ids.add(row["resourceName"])
        attached[name].add(parent)
    return set(account_lists), attached


def metadata(rows, owner):
    sets = {}
    for wrapper in rows:
        row = wrapper["sharedSet"]
        name = row["resourceName"]
        require(shared_id(name) == (owner, identifier(row["id"])) and row["status"] == "ENABLED"
                and row["type"] in LIST_TYPES, "Unexpected shared list metadata")
        count = str(row.get("memberCount", 0))
        require(count == "0" or valid_group_id(count), "Invalid shared list member count")
        install_unique(sets, name, (row["type"], int(count)))
    return sets


def followups(rows, groups, authorized_owners):
    account, attached = bindings(rows)
    own = metadata(rows["shared_sets"], CUSTOMER)
    names = account | attached.keys()
    require(all(shared_id(name)[0] != CUSTOMER or name in own for name in names),
            "A Real Estate list binding has no enabled metadata")
    by_owner = defaultdict(set)
    for name in names:
        by_owner[shared_id(name)[0]].add(name)
    scopes = set(groups.values())
    result, unresolved = {}, []
    for owner, refs in sorted(by_owner.items()):
        if owner != CUSTOMER and owner not in authorized_owners:
            unresolved.append(owner)
            continue
        if owner != CUSTOMER:
            result[f"sets:{owner}"] = search(owner, "shared_set", SET_FIELDS,
                f"shared_set.resource_name IN ({values(refs)}) AND shared_set.status = 'ENABLED'")
        needed = {name for name in refs if name in account or attached[name] & scopes}
        if owner == CUSTOMER:
            needed = {name for name in needed if own[name][0] in {ACCOUNT_TYPE, CAMPAIGN_TYPE}}
        if needed:
            result[f"members:{owner}"] = search(owner, "shared_criterion", (*CRITERION_FIELDS, "shared_set"),
                f"shared_criterion.shared_set IN ({values(needed)}) AND shared_criterion.type = 'KEYWORD'")
    return result, unresolved, by_owner, account, attached, own


def prepare(scope, capture=None, authorized_owners=()):
    groups = selected_parents(scope)
    first = queries(groups)
    if capture is None:
        return {"requests": first, "unresolved_manager_ids": []}
    result, unresolved, *_ = followups(captured(capture, first), groups, authorized_owners)
    return {"requests": result, "unresolved_manager_ids": unresolved}


def view(rows):
    return {"total": len(rows), "other_filters": [], "rows": rows}


def keyword(row):
    return {"text": row["keyword"]["text"], "match_type": row["keyword"]["matchType"]}


def direct(rows, ids, *, by_group=False):
    projected = {identity: {} for identity in ids}
    seen = set()
    collection = "adGroups" if by_group else "campaigns"
    resource = "adGroupCriteria" if by_group else "campaignCriteria"
    key = "adGroupCriterion" if by_group else "campaignCriterion"
    parent_key = "adGroup" if by_group else "campaign"
    for wrapper in rows:
        row = wrapper[key]
        identity = identifier(row[parent_key].rsplit("/", 1)[-1])
        number = identifier(row["criterionId"])
        name = row["resourceName"]
        require(identity in ids and row[parent_key] == resource_name(CUSTOMER, collection, identity)
                and name == resource_name(CUSTOMER, resource, f"{identity}~{number}") and name not in seen
                and row["negative"] is True and row["type"] == "KEYWORD" and row["status"] in {"ENABLED", "PAUSED"},
                "Unexpected or duplicate direct keyword criterion")
        if by_group:
            require(wrapper["adGroup"]["campaign"] == resource_name(CUSTOMER, "campaigns", ids[identity]),
                    "Ad group parent differs from reviewed scope")
        seen.add(name)
        if row["status"] == "ENABLED":
            projected[identity][number] = keyword(row)
    return {identity: view(data) for identity, data in projected.items()}


def members(rows, sets, expected):
    by_list = {name: {} for name in expected}
    for key, segment in rows.items():
        if not key.startswith("members:"):
            continue
        owner = key.split(":", 1)[1]
        for wrapper in segment:
            row = wrapper["sharedCriterion"]
            name = row["sharedSet"]
            source, list_id = shared_id(name)
            number = identifier(row["criterionId"])
            require(source == owner and name in expected and row["type"] == "KEYWORD"
                    and row["resourceName"] == resource_name(owner, "sharedCriteria", f"{list_id}~{number}"),
                    "Shared member is outside the exact list scope")
            install_unique(by_list[name], number, keyword(row))
    for name, segment in by_list.items():
        require(len(segment) == sets[name][1], "Shared member count differs from list metadata")
    return by_list


def assemble(scope, scope_pin, keyword_pin, url_pin, capture, authorized_owners=()):
    require(all(valid_digest(pin) for pin in (scope_pin, keyword_pin, url_pin)), "Missing evidence digests")
    require(capture["scope_sha256"] == scope_pin, "Native capture belongs to a different release scope")
    groups = selected_parents(scope)
    first = queries(groups)
    rows = captured(capture, first)
    next_reads, unresolved, by_owner, account, attached, sets = followups(rows, groups, authorized_owners)
    require(not unresolved, "An effective shared list needs an authorized manager capture")
    require(capture["requests"].keys() == first.keys() | next_reads.keys(), "Missing or unexpected request pages")
    followup_rows = captured(capture, next_reads)
    for owner, expected in by_owner.items():
        if owner != CUSTOMER:
            owner_sets = metadata(followup_rows[f"sets:{owner}"], owner)
            require(owner_sets.keys() == expected, "Manager list metadata is incomplete")
            sets.update(owner_sets)
    require(all(sets[name][0] == ACCOUNT_TYPE for name in account)
            and all(sets[name][0] != ACCOUNT_TYPE for name in attached if attached[name]),
            "Shared list attachment has a different applicability type")
    selected = set(groups.values())
    applicable = {name for name in sets if sets[name][0] == CAMPAIGN_TYPE and attached[name] & selected}
    shared_members = members(followup_rows, sets, account | applicable)
    account_rows, shared_rows = {}, {}
    for name in sorted(account):
        for number, row in shared_members[name].items():
            install_unique(account_rows, number, row)
    for name, (kind, _) in sorted(sets.items()):
        if kind == CAMPAIGN_TYPE:
            _, list_id = shared_id(name)
            install_unique(shared_rows, list_id, {"attachment_total": len(attached[name]),
                "campaign_ids": sorted(attached[name]), "criteria": view(shared_members[name]) if name in applicable else None})
    inventory = {"schema": SCHEMA, "source": SOURCE, "account_id": ACCOUNT, "scope_sha256": scope_pin,
        "keyword_review_sha256": keyword_pin, "keyword_url_capture_sha256": url_pin,
        "observed_at_utc": capture["observed_at_utc"], "changes_made": False, "account": view(account_rows),
        "campaigns": direct(rows["campaign_criteria"], selected),
        "ad_groups": direct(rows["group_criteria"], groups, by_group=True), "shared_lists": view(shared_rows)}
    for result in (inventory["account"], *inventory["campaigns"].values(), *inventory["ad_groups"].values(),
                   *(row["criteria"] for row in shared_rows.values() if row["criteria"] is not None)):
        criteria(result)
    return inventory


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("queries", "assemble"))
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--capture-sha256")
    parser.add_argument("--approved-manager", action="append", default=[])
    parser.add_argument("--keyword-review-sha256")
    parser.add_argument("--keyword-url-capture-sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        require(bool(args.capture) == bool(args.capture_sha256), "A capture path and hash are required together")
        scope = pinned_capture(args.scope, args.scope_sha256)
        capture = (pinned_capture(args.capture, args.capture_sha256, max_bytes=MAX_PAGE_CAPTURE_BYTES)
                   if args.capture else None)
        require(capture is None or capture["scope_sha256"] == args.scope_sha256, "Capture scope hash differs")
        if args.command == "queries":
            print(json.dumps(prepare(scope, capture, args.approved_manager), indent=2))
            return
        require(capture is not None and args.output is not None, "Assembly requires a pinned capture and new output path")
        inventory = assemble(scope, args.scope_sha256, args.keyword_review_sha256, args.keyword_url_capture_sha256,
                             capture, args.approved_manager)
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(inventory, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        parser.exit(1, "Offline negative inventory held. Check private scope, native pages and list evidence.\n")


if __name__ == "__main__":
    main()
