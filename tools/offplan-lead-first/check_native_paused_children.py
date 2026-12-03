"""Check paused-child CSV shape and, with current readbacks, native group identity."""

from argparse import ArgumentParser
from collections import defaultdict
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import unicodedata

from check_account_group_inventory import verify_empty_account_parents
from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, read_plan, require
from check_native_draft_readback import DUBAI, SITE, exact_fields
from check_offplan_activation_scope import check_market_children, valid_group_id
from check_offplan_ad_destinations import LOCALES, capture_time, valid_digest
from compile import single_line, units
from purchase_keyword_review import verify_reviewed_keywords


SCHEMA = "bsre.offplan.native-paused-child-batch-scope.v1"
RSA_REVIEW_SCHEMA = "bsre.offplan.paused-rsa-copy-review.v1"
SHAPE_MATCHED = "MATCHED_PAUSED_CHILD_CSV_SHAPE_ONLY"
NATIVE_MATCHED = "MATCHED_PAUSED_CHILD_CSV_AND_NATIVE_SCOPE"
CHILD_FIELDS = {"schema", "account_id", "campaign_or_ad_group_changes", "campaign_state", "captured_at_utc",
                "view", "view_total", "ad_groups"}
GROUP_FIELDS = {"campaign_id", "ad_group_id", "ad_group_name", "explicit_status"}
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


def canonical_text(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def scope_rows(scope, kind, account, parents, protected_groups):
    exact_fields(scope, {"schema", "account_id", "groups"}, "Expected an exact paused-child batch scope")
    require(scope["schema"] == SCHEMA and scope["account_id"] == account, "Different scope schema or account")
    groups = scope["groups"]
    require(isinstance(groups, list) and 1 <= len(groups) <= 7, "Expected one or more international locale groups")
    identities, placements, names = {}, set(), set()
    for row in groups:
        exact_fields(row, {"country", "locale", "campaign_id", "ad_group_name", "ad_group_id"},
                     "Incomplete reviewed group identity")
        country, locale = row["country"], row["locale"]
        require(country in parents and row["campaign_id"] == parents[country] and locale in LOCALES[country]
                and locale != "hi-IN", "Group is outside the reviewed international off-plan locale scope")
        name = single_line(row["ad_group_name"])
        parent_name = (row["campaign_id"], canonical_text(name))
        group = row["ad_group_id"]
        if kind == "groups":
            require(group is None, "Group-add scope must precede assignment of a saved group ID")
            key = (row["campaign_id"], name)
        else:
            require(valid_group_id(group) and group not in protected_groups,
                    "Use a saved numeric group ID outside the protected UAE groups")
            key = group
        require(key not in identities and (country, locale) not in placements and parent_name not in names,
                "Duplicate group name, ID or locale scope")
        identities[key] = row
        placements.add((country, locale))
        names.add(parent_name)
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


def reviewed_rsa_assets(assets, *, minimum, maximum, limit, positions):
    require(isinstance(assets, list) and minimum <= len(assets) <= maximum,
            "Incorrect number of reviewed RSA assets")
    texts, has_pins = [], False
    for asset in assets:
        exact_fields(asset, {"text", "pinned_field"}, "Expected exact reviewed RSA text and pin")
        text = single_line(asset["text"])
        require(units(text) <= limit, "Reviewed RSA copy exceeds its field limit")
        position = asset["pinned_field"]
        require(position is None or position in positions, "Invalid reviewed RSA asset position")
        texts.append(text)
        has_pins |= position is not None
    require(len({canonical_text(text) for text in texts}) == len(texts), "Duplicate reviewed RSA asset")
    return texts, has_pins


def reviewed_ads_by_group(groups, review, account):
    exact_fields(review, {"schema", "account_id", "status", "apply_authorized", "ads"},
                 "Expected an exact held RSA copy review")
    require(review["schema"] == RSA_REVIEW_SCHEMA and review["account_id"] == account
            and review["status"] == "HOLD" and review["apply_authorized"] is False,
            "RSA copy review must be held and belong to the Real Estate account")
    ads = review["ads"]
    require(isinstance(ads, list) and len(ads) == len(groups),
            "Review must cover the complete staged RSA group scope")
    group_by_locale = {group["locale"]: group for group in groups.values()}
    reviewed = {}
    for ad in ads:
        exact_fields(ad, {"country", "locale", "campaign_id", "ad_group_name", "final_url",
                          "source_sha256", "headlines", "descriptions"}, "Incomplete reviewed RSA identity or copy")
        locale = ad["locale"]
        require(isinstance(locale, str) and locale in group_by_locale, "Duplicate or unexpected reviewed RSA locale")
        group = group_by_locale[locale]
        group_id = group["ad_group_id"]
        require(group_id not in reviewed, "Duplicate or unexpected reviewed RSA locale")
        require(all(ad[key] == group[key] for key in ("country", "campaign_id", "ad_group_name"))
                and ad["final_url"] == f"{SITE}/off-plan-dubai-{locale.lower()}/"
                and valid_digest(ad["source_sha256"]),
                "Reviewed RSA must bind the exact group, destination and source digest")
        headlines, headline_pins = reviewed_rsa_assets(
            ad["headlines"], minimum=3, maximum=len(HEADLINES), limit=30,
            positions=("HEADLINE_1", "HEADLINE_2", "HEADLINE_3"),
        )
        descriptions, description_pins = reviewed_rsa_assets(
            ad["descriptions"], minimum=2, maximum=len(DESCRIPTIONS), limit=90,
            positions=("DESCRIPTION_1", "DESCRIPTION_2"),
        )
        reviewed[group_id] = (ad, headlines, descriptions, headline_pins or description_pins)
    return reviewed


def verify_reviewed_ads(rows, groups, review, review_sha256, account):
    reviewed = reviewed_ads_by_group(groups, review, account)
    for row in rows:
        ad, headlines, descriptions, pinned = reviewed[row["Ad group ID"]]
        require(ad["final_url"] == row["Final URL"], "Reviewed RSA destination differs from the CSV")
        require(not pinned,
                "This paused RSA CSV cannot preserve the reviewed asset pinning")
        for fields, texts in ((HEADLINES, headlines), (DESCRIPTIONS, descriptions)):
            require([row[field] for field in fields] == texts + [""] * (len(fields) - len(texts)),
                    "Paused RSA asset text or order differs from the exact copy review")
    return {"rsa_copy_matches_review": True, "rsa_review_sha256": review_sha256.lower(), "reviewed_rsa_count": len(reviewed)}


def check_native_readbacks(kind, groups, children, pins, not_before, now, account, parents, protected_groups):
    by_market = defaultdict(list)
    for row in groups:
        by_market[row["country"]].append(row)
    require(isinstance(children, dict) and isinstance(pins, dict) and children.keys() == pins.keys() == by_market.keys()
            and all(valid_digest(pin) for pin in pins.values()), "Require one pinned child readback per selected market")
    start = capture_time(not_before)
    require(start <= now and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Native readback window must begin today in Dubai and by the verification time")
    seen = set(protected_groups)
    observed_times = []
    for market, expected in by_market.items():
        capture = children[market]
        exact_fields(capture, CHILD_FIELDS, "Incomplete native paused-child readback")
        require(capture["campaign_state"] == "Paused", "The exact parent must be explicitly Paused")
        observed = capture_time(capture["captured_at_utc"])
        require(start <= observed <= now, "Native child readback is outside the current verification window")
        observed_times.append(observed)
        rows = capture["ad_groups"]
        require(isinstance(rows, list), "Missing native ad-group rows")
        observed_by_name = defaultdict(list)
        for row in rows:
            exact_fields(row, GROUP_FIELDS, "Incomplete native ad-group identity or status")
            observed_by_name[canonical_text(single_line(row["ad_group_name"]))].append(row)
        expected_ids = {row["ad_group_id"] for row in expected} if kind != "groups" else set()
        observed_ids = check_market_children(capture, account, parents[market], expected_ids, "Paused")
        require(not seen.intersection(observed_ids), "An ad-group ID appears under multiple or protected parents")
        seen.update(observed_ids)
        for row in expected:
            name = row["ad_group_name"]
            found = observed_by_name[canonical_text(name)]
            if kind == "groups":
                require(not found, "A proposed group name already exists in the native all-status view")
            else:
                require(len(found) == 1 and found[0]["ad_group_name"] == name
                        and found[0]["ad_group_id"] == row["ad_group_id"],
                        "The reviewed locale group name and saved ID differ from the native readback")
    return {
        "status": NATIVE_MATCHED,
        "native_scope_verified": True,
        "native_readback_sha256": {market: pin.lower() for market, pin in sorted(pins.items())},
        "earliest_native_readback_utc": min(observed_times).strftime(CAPTURE_TIME_FORMAT),
        "latest_native_readback_utc": max(observed_times).strftime(CAPTURE_TIME_FORMAT),
    }


def paused_scope(scope, kind):
    plan, applied = read_plan()
    account = plan["account_id"]
    parents = {row["country"]: row["id"] for row in applied["campaigns"] if row["country"] != "AE"}
    uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
    protected = {uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"]}
    return account, parents, uae["campaign_id"], protected, scope_rows(scope, kind, account, parents, protected)


def verify(raw, scope, kind, *, scope_sha256, children=None, children_sha256=None,
           account_readback=None, account_readback_sha256=None, not_before=None, now=None,
           keyword_review=None, keyword_review_sha256=None, rsa_review=None, rsa_review_sha256=None):
    require(kind in HEADERS and valid_digest(scope_sha256), "Expected a supported entity kind and scope pin")
    require((keyword_review is not None) == (keyword_review_sha256 is not None)
            and (keyword_review is None or kind == "keywords"), "Purchase review evidence applies only to keywords")
    require((rsa_review is not None) == (rsa_review_sha256 is not None)
            and (rsa_review is None or kind == "ads" and valid_digest(rsa_review_sha256)),
            "An exact RSA review and its SHA-256 apply only to ads")
    require(0 < len(raw) <= MAX_BYTES, "Missing or oversized native CSV")
    account, parents, protected_parent, protected_groups, allowed = paused_scope(scope, kind)
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = HEADERS[kind]
    require(next(reader, None) == list(header), "Unexpected columns or a campaign-only import")
    covered, keywords = set(), set()
    keyword_rows = []
    rsa_rows = []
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
            identity = (key, match, canonical_text(keyword))
            require(identity not in keywords, "Duplicate keyword placement")
            keywords.add(identity)
            if keyword_review is not None:
                keyword_rows.append(row)
        else:
            require(key not in covered, "Duplicate group or responsive search ad row")
            if kind == "ads":
                check_creative(row, allowed[key]["locale"])
                if rsa_review is not None:
                    rsa_rows.append(row)
        covered.add(key)
        matches += 1
    require(covered == allowed.keys(), "The CSV does not cover the complete reviewed group scope")
    result = {"status": SHAPE_MATCHED, "kind": kind, "rows": matches, "groups": len(covered),
              "account_id": account, "csv_sha256": sha256(raw).hexdigest(), "scope_sha256": scope_sha256.lower(),
              "native_scope_verified": False, "import_readiness": "HOLD",
              "provider_preview_verified": False, "hosted_destinations_verified": False,
              "keyword_and_creative_approval_verified": False, "apply_authorized": False}
    if keyword_review is not None:
        result.update(verify_reviewed_keywords(keyword_rows, allowed, keyword_review, keyword_review_sha256))
    scoped_inputs = (children is not None, children_sha256 is not None)
    account_inputs = (account_readback is not None, account_readback_sha256 is not None)
    require(not any(scoped_inputs) or all(scoped_inputs), "Native child readbacks and SHA-256 pins are required together")
    require(not any(account_inputs) or all(account_inputs), "Account-wide readbacks and SHA-256 pins are required together")
    require(not (all(scoped_inputs) and all(account_inputs)), "Choose scoped or account-wide readbacks")
    require((not_before is not None) == (all(scoped_inputs) or all(account_inputs)),
            "Readbacks require a current verification window")
    if all(scoped_inputs):
        now = now if now is not None else datetime.now(timezone.utc)
        result.update(check_native_readbacks(kind, allowed.values(), children, children_sha256, not_before,
                                            now, account, parents, protected_groups))
    if all(account_inputs):
        require(kind == "groups", "Account-wide empty-parent proof applies only to group creation")
        evidence_fields = {"groups", "roster"}
        exact_fields(account_readback, evidence_fields, "Require complete account-wide group and roster readbacks")
        exact_fields(account_readback_sha256, evidence_fields, "Require both account-wide SHA-256 pins")
        require(all(valid_digest(pin) for pin in account_readback_sha256.values()), "Invalid account-wide capture pin")
        now = now if now is not None else datetime.now(timezone.utc)
        result.update(verify_empty_account_parents(
            account_readback["groups"], account_readback["roster"], account_id=account,
            parent_ids={row["campaign_id"] for row in allowed.values()}, protected_parent_id=protected_parent,
            protected_group_ids=protected_groups, not_before=not_before, now=now,
        ))
        result.update({"status": NATIVE_MATCHED, "native_scope_verified": True,
                       "native_account_readback_sha256": {key: pin.lower() for key, pin in account_readback_sha256.items()}})
    if rsa_review is not None:
        require(result["native_scope_verified"], "Exact RSA review requires current native paused group readbacks")
        result.update(verify_reviewed_ads(rsa_rows, allowed, rsa_review, rsa_review_sha256, account))
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=HEADERS)
    parser.add_argument("csv", type=Path)
    parser.add_argument("csv_sha256")
    parser.add_argument("scope", type=Path)
    parser.add_argument("scope_sha256")
    parser.add_argument("--children", nargs=3, action="append", metavar=("MARKET", "FILE", "SHA256"))
    parser.add_argument("--account-groups", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--campaign-roster", nargs=2, metavar=("FILE", "SHA256"))
    parser.add_argument("--purchase-review", nargs=2, metavar=("FILE", "SHA256"),
                        help="compare the 18 paused purchase placements to the exact held review")
    parser.add_argument("--rsa-review", nargs=2, metavar=("FILE", "SHA256"),
                        help="check exact RSA group, ordered copy and pin requirements using current group readbacks")
    parser.add_argument("--not-before", metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    try:
        with args.csv.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        require(valid_digest(args.csv_sha256) and sha256(raw).hexdigest() == args.csv_sha256.lower(),
                "CSV hash differs from the reviewed bytes")
        scope = pinned_capture(args.scope, args.scope_sha256)
        review = review_pin = None
        if args.purchase_review is not None:
            review_path, review_pin = args.purchase_review
            review = pinned_capture(Path(review_path), review_pin)
        rsa_review = rsa_review_pin = None
        if args.rsa_review is not None:
            rsa_review_path, rsa_review_pin = args.rsa_review
            require(valid_digest(rsa_review_pin), "RSA review SHA-256 is invalid")
            rsa_review = pinned_capture(Path(rsa_review_path), rsa_review_pin)
        children = pins = None
        account_readback = account_pins = None
        if args.children is not None:
            children, pins = {}, {}
            for market, path, pin in args.children:
                require(market not in pins and valid_digest(pin), "Duplicate child market or invalid capture pin")
                children[market] = pinned_capture(Path(path), pin)
                pins[market] = pin
        require((args.account_groups is None) == (args.campaign_roster is None),
                "Provide both account-wide group and campaign roster captures")
        if args.account_groups is not None:
            account_readback, account_pins = {}, {}
            for key, (path, pin) in (("groups", args.account_groups), ("roster", args.campaign_roster)):
                require(valid_digest(pin), "Invalid account-wide capture pin")
                account_readback[key] = pinned_capture(Path(path), pin)
                account_pins[key] = pin
        result = verify(raw, scope, args.kind, scope_sha256=args.scope_sha256, children=children,
                        children_sha256=pins, account_readback=account_readback,
                        account_readback_sha256=account_pins, not_before=args.not_before,
                        keyword_review=review, keyword_review_sha256=review_pin,
                        rsa_review=rsa_review, rsa_review_sha256=rsa_review_pin)
    except (OSError, KeyError, TypeError, ValueError, csv.Error, RecursionError) as error:
        result = {"status": "HOLD", "reason": str(error), "native_scope_verified": False,
                  "import_readiness": "HOLD", "apply_authorized": False}
    print(json.dumps(result))
    return int(result["status"] == "HOLD")


if __name__ == "__main__":
    raise SystemExit(main())
