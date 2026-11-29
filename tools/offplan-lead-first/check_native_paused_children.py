"""Preflight a proposed paused-child CSV against the Google Ads web template subset."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import unicodedata

from check_ads_settings_readback import pinned_capture, read_plan, require
from check_native_draft_readback import SITE, exact_fields
from check_offplan_activation_scope import valid_group_id
from check_offplan_ad_destinations import LOCALES, valid_digest
from compile import single_line, units


SCHEMA = "bsre.offplan.native-paused-child-batch-scope.v1"
HEADLINES = tuple(f"Headline {count}" for count in range(1, 16))
DESCRIPTIONS = ("Description", "Description 2", "Description 3", "Description 4")
HEADERS = {
    "groups": ("Action", "Customer ID", "Campaign ID", "Ad group", "Status"),
    "ads": ("Action", "Ad status", "Customer ID", "Ad group ID", "Ad type",
            *HEADLINES, *DESCRIPTIONS, "Final URL"),
    "keywords": ("Action", "Keyword status", "Customer ID", "Ad group ID", "Keyword", "Match Type"),
}
STATUS_FIELDS = {"groups": "Status", "ads": "Ad status", "keywords": "Keyword status"}
MAX_BYTES = 262144


def scope_rows(scope, kind, account, parents, protected_groups):
    exact_fields(scope, {"schema", "account_id", "groups"}, "Expected an exact paused-child batch scope")
    require(scope["schema"] == SCHEMA and scope["account_id"] == account, "Different scope schema or account")
    groups = scope["groups"]
    require(isinstance(groups, list) and 1 <= len(groups) <= 7, "Expected one or more international locale groups")
    identities, placements = {}, set()
    for row in groups:
        exact_fields(row, {"country", "locale", "campaign_id", "ad_group_name", "ad_group_id"},
                     "Incomplete reviewed group identity")
        country, locale = row["country"], row["locale"]
        require(country in parents and row["campaign_id"] == parents[country] and locale in LOCALES[country]
                and locale != "hi-IN", "Group is outside the reviewed international off-plan locale scope")
        name = single_line(row["ad_group_name"])
        group = row["ad_group_id"]
        if kind == "groups":
            require(group is None, "Group-add scope must precede assignment of a saved group ID")
            key = (row["campaign_id"], name)
        else:
            require(valid_group_id(group) and group not in protected_groups,
                    "Use a saved numeric group ID outside the protected UAE groups")
            key = group
        require(key not in identities and (country, locale) not in placements, "Duplicate group or locale scope")
        identities[key] = row
        placements.add((country, locale))
    require(all((country, f"en-{country}") in placements for country, _ in placements),
            "Include reviewed English for each selected market")
    return identities


def check_creative(row, locale):
    require(row["Ad type"] == "Responsive search ad", "Expected a responsive search ad")
    require(row["Final URL"] == f"{SITE}/off-plan-dubai-{locale.lower()}/",
            "The ad destination differs from its exact planned off-plan locale route")
    for fields, minimum, limit in ((HEADLINES, 3, 30), (DESCRIPTIONS, 2, 90)):
        texts = [row[field] for field in fields]
        supplied = [message for message in texts if message]
        require(len(supplied) >= minimum and supplied == texts[:len(supplied)],
                "Insufficient or non-contiguous RSA copy")
        require(all(units(single_line(message)) <= limit for message in supplied),
                "RSA copy exceeds its field limit")


def verify(raw, scope, kind, *, scope_sha256):
    require(kind in HEADERS and valid_digest(scope_sha256), "Expected a supported entity kind and scope pin")
    require(0 < len(raw) <= MAX_BYTES, "Missing or oversized native CSV")
    plan, applied = read_plan()
    account = plan["account_id"]
    parents = {row["country"]: row["id"] for row in applied["campaigns"] if row["country"] != "AE"}
    uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
    protected_groups = {uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"]}
    allowed = scope_rows(scope, kind, account, parents, protected_groups)
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = HEADERS[kind]
    require(next(reader, None) == list(header), "Unexpected columns or a campaign-only import")
    covered, keywords = set(), set()
    matches = 0
    for cells in reader:
        require(len(cells) == len(header), "Incomplete or extra row columns")
        row = dict(zip(header, cells))
        require(row["Action"] == "Add" and row[STATUS_FIELDS[kind]] == "Paused" and row["Customer ID"] == account,
                "Every row must explicitly add an item as Paused in the Real Estate account")
        key = (row["Campaign ID"], row["Ad group"]) if kind == "groups" else row["Ad group ID"]
        require(key in allowed, "Row is outside the reviewed existing parent or saved group scope")
        if kind == "keywords":
            keyword = single_line(row["Keyword"])
            match = row["Match Type"].casefold()
            require(match in ("exact match", "phrase match") and not any(char in keyword for char in '[]"'),
                    "Use plain keyword text and a separate exact or phrase match value")
            identity = (key, match, " ".join(unicodedata.normalize("NFKC", keyword).casefold().split()))
            require(identity not in keywords, "Duplicate keyword placement")
            keywords.add(identity)
        else:
            require(key not in covered, "Duplicate group or responsive search ad row")
            if kind == "ads":
                check_creative(row, allowed[key]["locale"])
        covered.add(key)
        matches += 1
    require(covered == allowed.keys(), "The CSV does not cover the complete reviewed group scope")
    return {"status": "MATCHED_PAUSED_CHILD_CSV_PREFLIGHT", "kind": kind, "rows": matches, "groups": len(covered),
            "account_id": account, "csv_sha256": sha256(raw).hexdigest(), "scope_sha256": scope_sha256.lower(),
            "provider_preview_verified": False, "hosted_destinations_verified": False,
            "keyword_and_creative_approval_verified": False, "apply_authorized": False}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=HEADERS)
    parser.add_argument("csv", type=Path)
    parser.add_argument("csv_sha256")
    parser.add_argument("scope", type=Path)
    parser.add_argument("scope_sha256")
    args = parser.parse_args()
    try:
        with args.csv.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        require(valid_digest(args.csv_sha256) and sha256(raw).hexdigest() == args.csv_sha256.lower(),
                "CSV hash differs from the reviewed bytes")
        scope = pinned_capture(args.scope, args.scope_sha256)
        result = verify(raw, scope, args.kind, scope_sha256=args.scope_sha256)
    except (OSError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        result = {"status": "HOLD", "reason": str(error), "apply_authorized": False}
    print(json.dumps(result))
    return int(result["status"] == "HOLD")


if __name__ == "__main__":
    raise SystemExit(main())
