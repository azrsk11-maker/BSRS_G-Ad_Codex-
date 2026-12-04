"""Check pinned off-plan Search URL options for configured overrides."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from check_ads_settings_readback import pinned_capture, read_plan, require
from check_native_draft_readback import DUBAI, exact_fields
from check_offplan_activation_scope import selected_groups, valid_group_id
from check_offplan_ad_destinations import AD_STATUSES, capture_time, check_review, valid_digest


SCHEMA = "bsre.offplan.static-url-options-readback.v1"
SCHEMA_V2 = "bsre.offplan.static-url-options-readback.v2"
KEYWORD_REVIEW_SCHEMA = "bsre.offplan.positive-keyword-review.v1"
LOCALE_KEYWORD_REVIEW_SCHEMA = "bsre.offplan.positive-keyword-review.v2"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_URL_OPTIONS"
OPTIONS = {"tracking_url_template": "", "final_url_suffix": "", "url_custom_parameters": []}
KEYWORD_URLS = {"final_urls": [], "final_mobile_urls": []}
KEYWORD_CRITERION_FIELDS = {"text", "match_type", "status"}


def check_options(row, identity_fields, level, options=OPTIONS):
    exact_fields(row, identity_fields | options.keys(), f"Incomplete {level} fields")
    for field, expected in options.items():
        require(row[field] == expected, f"{level} has a configured or unobserved {field}")


def check_keyword_review(keyword_review, account, scope_pin, groups, *, reviewed_ads=None):
    exact_fields(keyword_review, {"schema", "account_id", "scope_sha256", "groups"},
                 "Expected an exact positive keyword review")
    require(keyword_review["schema"] in (KEYWORD_REVIEW_SCHEMA, LOCALE_KEYWORD_REVIEW_SCHEMA)
            and keyword_review["account_id"] == account
            and valid_digest(scope_pin) and keyword_review["scope_sha256"] == scope_pin,
            "Positive keyword review account or scope binding differs")
    placements = keyword_review["groups"]
    require(isinstance(placements, dict) and placements.keys() == groups.keys(),
            "Positive keyword review must cover exactly the selected groups")
    locale_bound = keyword_review["schema"] == LOCALE_KEYWORD_REVIEW_SCHEMA
    placement_fields = {"campaign_id", "criteria"}
    if locale_bound:
        require(isinstance(reviewed_ads, dict), "Locale review requires the exact reviewed ad destinations")
        placement_fields.add("locale")
        ad_locales = {group: set() for group in groups}
        for ad in reviewed_ads.values():
            ad_locales[ad["ad_group_id"]].add(ad["locale"])
    reviewed = {}
    for group, placement in placements.items():
        exact_fields(placement, placement_fields, "Incomplete positive keyword review placement")
        require(placement["campaign_id"] == groups[group][1], "Positive keyword review campaign differs")
        if locale_bound:
            require(isinstance(placement["locale"], str) and ad_locales[group] == {placement["locale"]},
                    "The reviewed keyword group locale must match all its ads and destinations")
        criteria = placement["criteria"]
        require(isinstance(criteria, dict) and bool(criteria) and all(valid_group_id(key) for key in criteria),
                "Each selected group requires a nonempty reviewed positive keyword roster")
        for criterion in criteria.values():
            exact_fields(criterion, KEYWORD_CRITERION_FIELDS, "Incomplete reviewed positive keyword criterion")
            require(isinstance(criterion["text"], str) and criterion["text"].strip()
                    and criterion["match_type"] in ("EXACT", "PHRASE")
                    and criterion["status"] in ("Enabled", "Paused"),
                    "Each reviewed keyword requires text, Exact or Phrase match, and Enabled or Paused status")
        reviewed[group] = criteria
    return reviewed


def verify(capture, configured, review, scope, not_before, *, capture_sha256, configured_sha256,
           review_sha256, scope_sha256, now=None, keyword_review=None, keyword_review_sha256=None):
    version_two = isinstance(capture, dict) and capture.get("schema") == SCHEMA_V2
    pins = {"capture_sha256": capture_sha256, "configured_sha256": configured_sha256,
            "review_sha256": review_sha256, "scope_sha256": scope_sha256}
    if version_two:
        require(keyword_review is not None and valid_digest(keyword_review_sha256),
                "A pinned positive keyword review is required for this capture")
        pins["keyword_review_sha256"] = keyword_review_sha256
    else:
        require(keyword_review is None and keyword_review_sha256 is None,
                "A positive keyword review requires a v2 URL-option capture")
    require(all(valid_digest(value) for value in pins.values()), "Valid capture and review pins are required")
    pins = {key: value.lower() for key, value in pins.items()}
    plan, applied = read_plan()
    account = plan["account_id"]
    uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
    pools = {row["country"]: row for row in applied["campaigns"]}
    selected = selected_groups(scope, account, pools, uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"])
    groups = {group: (country, pools[country]["id"]) for country, ids in selected.items() for group in ids}
    reviewed = check_review(review, account, pins["scope_sha256"], groups)
    require(isinstance(configured, dict)
            and configured.get("status") == "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS"
            and configured.get("configured_ad_destinations_verified") is True
            and configured.get("launch_authorized") is False
            and configured.get("account_id") == account
            and configured.get("scope_sha256") == pins["scope_sha256"]
            and configured.get("review_sha256") == pins["review_sha256"]
            and valid_digest(configured.get("capture_sha256"))
            and valid_digest(configured.get("staged_sha256"))
            and type(configured.get("selected_groups")) is int and configured["selected_groups"] == len(groups)
            and type(configured.get("reviewed_ads_matched")) is int
            and configured["reviewed_ads_matched"] == len(reviewed),
            "Expected a matched staged destination receipt for the exact reviewed scope")

    capture_fields = {"schema", "source", "account_id", "configured_sha256", "changes_made",
                      "started_at_utc", "completed_at_utc", "customer", "campaigns", "groups",
                      "ads", "positive_keyword_views"}
    keyword_fields = {"status"}
    if version_two:
        capture_fields.add("keyword_review_sha256")
        keyword_fields = KEYWORD_CRITERION_FIELDS
    exact_fields(capture, capture_fields, "Incomplete URL-option capture")
    require(capture["schema"] in (SCHEMA, SCHEMA_V2) and capture["source"] == SOURCE
            and capture["account_id"] == account and capture["configured_sha256"] == pins["configured_sha256"]
            and capture["changes_made"] is False, "URL-option capture account, source or binding differs")
    if version_two:
        require(capture["keyword_review_sha256"] == pins["keyword_review_sha256"],
                "Positive keyword review SHA-256 differs from the capture binding")
        reviewed_keywords = check_keyword_review(keyword_review, account, pins["scope_sha256"], groups,
                                                 reviewed_ads=reviewed)
    now = now if now is not None else datetime.now(timezone.utc)
    require(configured.get("not_before_utc") == not_before, "Configured ad readback has a different verification window")
    start, ad_time, first, last = map(capture_time, (
        not_before, configured.get("latest_ad_readback_utc"), capture["started_at_utc"], capture["completed_at_utc"],
    ))
    require(start <= ad_time <= first <= last <= now
            and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Configured ad and URL options readbacks must share the current Dubai-date verification window")

    check_options(capture["customer"], {"auto_tagging_enabled"}, "Account",
                  {"tracking_url_template": "", "final_url_suffix": ""})
    require(type(capture["customer"]["auto_tagging_enabled"]) is bool,
            "Account auto-tagging must be observed separately")
    campaigns = {pools[country]["id"]: {"ai_max_enabled": False} for country in selected}
    group_fields = {group: {"campaign_id": campaign, "type": "SEARCH_STANDARD"}
                    for group, (_, campaign) in groups.items()}
    ad_fields = {ad: {"ad_group_id": row["ad_group_id"], "type": "RESPONSIVE_SEARCH_AD"}
                 for ad, row in reviewed.items()}
    for key, expected in (("campaigns", campaigns), ("groups", group_fields), ("ads", ad_fields)):
        rows = capture[key]
        require(isinstance(rows, dict) and rows.keys() == expected.keys(), f"Wrong or incomplete {key} scope")
        for identity, fields in expected.items():
            row = rows[identity]
            check_options(row, fields.keys(), key)
            require(all(type(row[field]) is type(value) and row[field] == value for field, value in fields.items()),
                    f"{key} placement, type or AI Max setting differs")

    views = capture["positive_keyword_views"]
    require(isinstance(views, dict) and views.keys() == groups.keys(),
            "Every selected group requires a complete positive keyword view")
    counts = 0
    for group, view in views.items():
        exact_fields(view, {"campaign_id", "ad_group_id", "criterion_type", "negative", "statuses", "other_filters",
                            "total", "rows"}, "Incomplete positive keyword view")
        require(view["ad_group_id"] == group and view["campaign_id"] == groups[group][1],
                "Positive keyword view belongs to a different group or campaign")
        require(view["criterion_type"] == "KEYWORD"
                and view["negative"] is False and view["statuses"] == AD_STATUSES and view["other_filters"] == [],
                "Expected all-status positive keywords with no additional filters")
        rows = view["rows"]
        require(isinstance(rows, dict) and all(valid_group_id(key) for key in rows)
                and type(view["total"]) is int and view["total"] == len(rows), "Incomplete positive keyword total")
        observed_keywords = {}
        for criterion_id, row in rows.items():
            exact_fields(row, keyword_fields | OPTIONS.keys() | KEYWORD_URLS.keys(), "Incomplete keyword URL fields")
            require(row["status"] in AD_STATUSES, "Unknown keyword status")
            if row["status"] != "Removed":
                check_options(row, keyword_fields, "Positive keyword", OPTIONS | KEYWORD_URLS)
                if version_two:
                    observed_keywords[criterion_id] = {field: row[field] for field in KEYWORD_CRITERION_FIELDS}
                counts += 1
        if version_two:
            require(observed_keywords == reviewed_keywords[group],
                    "Current positive keyword IDs, text, match types or statuses differ from review")

    report = {"status": "MATCHED_OFFPLAN_STATIC_URL_OPTIONS", **pins,
              "account_id": account, "selected_groups": len(groups), "reviewed_ads": len(reviewed),
              "nonremoved_positive_keywords_compared": counts,
              "account_auto_tagging_enabled": capture["customer"]["auto_tagging_enabled"],
              "scope": "REVIEWED_STANDARD_SEARCH_ADS_AND_POSITIVE_KEYWORD_URL_OPTIONS",
              "inherited_sitelinks_verified": False, "actual_destination_delivery_verified": False,
              "hosted_measurement_verified": False, "launch_authorized": False}
    if version_two:
        report["reviewed_positive_keyword_roster_matched"] = True
        if keyword_review["schema"] == LOCALE_KEYWORD_REVIEW_SCHEMA:
            report["reviewed_positive_keyword_locales_matched"] = True
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("capture_sha256")
    for name in ("configured", "review", "scope"):
        parser.add_argument(f"--{name}", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    parser.add_argument("--keyword-review", type=Path)
    parser.add_argument("--keyword-review-sha256")
    parser.add_argument("--not-before", required=True, metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    names = ("capture", "configured", "review", "scope")
    pins = {f"{name}_sha256": getattr(args, f"{name}_sha256") for name in names}
    try:
        documents = [pinned_capture(getattr(args, name), pins[f"{name}_sha256"]) for name in names]
        require((args.keyword_review is None) == (args.keyword_review_sha256 is None),
                "Keyword review path and SHA-256 must be supplied together")
        keyword_review = None
        if args.keyword_review is not None:
            require(valid_digest(args.keyword_review_sha256), "Valid keyword review SHA-256 is required")
            keyword_review = pinned_capture(args.keyword_review, args.keyword_review_sha256)
        report = verify(*documents, args.not_before, **pins, keyword_review=keyword_review,
                        keyword_review_sha256=args.keyword_review_sha256)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        report = {"status": "HOLD", "launch_authorized": False, "reason": str(error)}
    print(json.dumps(report))
    return int(report["status"] == "HOLD")


if __name__ == "__main__":
    raise SystemExit(main())
