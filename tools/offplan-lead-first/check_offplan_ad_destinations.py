"""Compare reviewed off-plan ad destinations with pinned staged Ads readbacks."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, read_plan, require
from check_native_draft_readback import DUBAI, SITE, exact_fields, strings
from check_offplan_activation_scope import MATCHED as SCOPE_MATCHED, selected_groups, valid_group_id
from check_uae_activation_scope import timestamp


REVIEW_SCHEMA = "bsre.offplan.ad-destination-review.v1"
CAPTURE_SCHEMA = "bsre.offplan.all-ad-destination-readback.v1"
AD_STATUSES = ["Enabled", "Paused", "Removed"]
LOCALES = {
    "AE": ("en-AE", "ar-AE"),
    "DE": ("en-DE", "de-DE"),
    "FR": ("en-FR", "fr-FR"),
    "IN": ("en-IN", "hi-IN"),
    "TW": ("en-TW", "zh-Hant-TW"),
}
HELD_GATES = {
    "actual_destination_delivery_verified": False,
    "inherited_assets_and_url_overrides_verified": False,
    "hosted_measurement_verified": False,
    "launch_authorized": False,
}


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) is not None


def capture_time(value):
    try:
        parsed = timestamp(value)
    except (TypeError, ValueError):
        raise ValueError("Expected an exact readback timestamp in UTC") from None
    require(parsed.strftime(CAPTURE_TIME_FORMAT) == value, "Expected an exact readback timestamp in UTC")
    return parsed


def check_review(review, account, scope_pin, groups):
    exact_fields(review, {"schema", "account_id", "scope_sha256", "ads"},
                 "Expected a reviewed ad destination manifest")
    require(review["schema"] == REVIEW_SCHEMA and review["account_id"] == account
            and review["scope_sha256"] == scope_pin, "Destination review account or scope differs")
    require(isinstance(review["ads"], list), "Missing reviewed ad rows")
    rows = {}
    covered_groups = set()
    english_markets = set()
    for row in review["ads"]:
        exact_fields(row, {"ad_id", "country", "campaign_id", "ad_group_id", "locale", "final_url"},
                     "Incomplete reviewed ad identity, locale or destination")
        group, ad, locale = row["ad_group_id"], row["ad_id"], row["locale"]
        require(valid_group_id(ad) and ad not in rows, "Invalid or duplicate reviewed ad ID")
        require(valid_group_id(group) and groups.get(group) == (row["country"], row["campaign_id"]),
                "Reviewed ad country, parent or group differs from selected scope")
        country = row["country"]
        require(locale in LOCALES[country], "Missing or incorrect reviewed locale for the selected country")
        path = "/enquire/off-plan/" if locale == "en-AE" else f"/off-plan-dubai-{locale.lower()}/"
        require(row["final_url"] == SITE + path, "Reviewed URL differs from the exact off-plan locale route")
        rows[ad] = row
        covered_groups.add(group)
        if locale == f"en-{country}":
            english_markets.add(country)
    require(covered_groups == groups.keys(), "A selected group has no reviewed ad")
    require(english_markets == {country for country, _ in groups.values()},
            "A selected country has no reviewed English ad")
    return rows


def check_capture(capture, account, staged_pin, groups, reviewed, staged_time, now):
    exact_fields(capture, {"schema", "account_id", "staged_sha256", "changes_made", "views"},
                 "Expected a complete normalized all-status Ads readback")
    require(capture["schema"] == CAPTURE_SCHEMA and capture["account_id"] == account
            and capture["staged_sha256"] == staged_pin and capture["changes_made"] is False,
            "Ad readback account, staged binding or read-only status differs")
    require(isinstance(capture["views"], list), "Missing selected group Ads views")
    observed_groups = set()
    observed_ads = set()
    matched = set()
    for view in capture["views"]:
        exact_fields(view, {"source", "campaign_id", "ad_group_id", "ad_statuses", "other_filters",
                            "captured_at_utc", "view_total", "ads"}, "Incomplete all-status Ads view")
        group, parent = view["ad_group_id"], view["campaign_id"]
        require(valid_group_id(group) and group in groups and group not in observed_groups
                and parent == groups[group][1], "Unexpected or duplicate selected group view")
        observed_groups.add(group)
        require(view["source"] == "AUTHENTICATED_GOOGLE_ADS_ADS_VIEW" and view["ad_statuses"] == AD_STATUSES
                and view["other_filters"] == [], "Expected an authenticated all-status Ads view with no extra filters")
        require(staged_time < capture_time(view["captured_at_utc"]) <= now,
                "Ad readback must follow the staged readbacks in the current verification window")
        require(isinstance(view["ads"], list) and type(view["view_total"]) is int
                and view["view_total"] == len(view["ads"]), "Incomplete Ads view total")
        for row in view["ads"]:
            exact_fields(row, {"ad_id", "campaign_id", "ad_group_id", "explicit_status", "final_urls",
                               "final_mobile_urls"}, "Incomplete ad identity, status or URL readback fields")
            ad = row["ad_id"]
            require(valid_group_id(ad) and ad not in observed_ads and row["campaign_id"] == parent
                    and row["ad_group_id"] == group and row["explicit_status"] in AD_STATUSES,
                    "Invalid or duplicate ad readback identity or status")
            require(all(urls is None or strings(urls) for urls in (row["final_urls"], row["final_mobile_urls"])),
                    "Invalid normalized final URL field")
            observed_ads.add(ad)
            require(row["explicit_status"] != "Enabled", "Unexpected enabled ad in a selected group")
            if ad in reviewed:
                expected = reviewed[ad]
                require(expected["ad_group_id"] == group and row["explicit_status"] == "Paused",
                        "Reviewed ad must be paused in its selected group")
                require(row["final_urls"] == [expected["final_url"]]
                        and row["final_mobile_urls"] in ([], [expected["final_url"]]),
                        "Desktop or mobile final URL differs from the reviewed exact URL")
                matched.add(ad)
    require(observed_groups == groups.keys(), "Missing complete Ads readback for a selected group")
    require(matched == reviewed.keys(), "A reviewed ad is missing from the Ads readback")
    return len(observed_ads)


def verify(capture, review, scope, staged, not_before, *, capture_sha256, review_sha256, scope_sha256,
           staged_sha256, now=None):
    pins = (capture_sha256, review_sha256, scope_sha256, staged_sha256)
    require(all(valid_digest(pin) for pin in pins), "Valid Ads, review, scope and staged receipt pins are required")
    capture_pin, review_pin, scope_pin, staged_pin = (pin.lower() for pin in pins)
    plan, applied = read_plan()
    account = plan["account_id"]
    uae = next(row for row in plan["markets"] if row["country_code"] == "AE")
    pools = {row["country"]: row for row in applied["campaigns"]}
    selected = selected_groups(scope, account, pools, uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"])
    groups = {group: (country, pools[country]["id"]) for country, ids in selected.items() for group in ids}
    require(isinstance(staged, dict) and staged.get("status") == SCOPE_MATCHED and staged.get("scope_match") is True
            and staged.get("stage") == "staged" and staged.get("account_id") == account
            and staged.get("scope_sha256") == scope_pin and staged.get("selected_markets") == sorted(selected)
            and staged.get("launch_authorized") is False and type(staged.get("enabled_daily_budget_aed")) is int
            and staged["enabled_daily_budget_aed"] == 0 and staged.get("uae_resale_ad_group_state") == "Paused"
            and valid_digest(staged.get("settings_capture_sha256")) and valid_digest(staged.get("reference_sha256")),
            "Expected a matched, paused staged receipt for the exact reviewed scope")
    now = datetime.now(timezone.utc) if now is None else now
    start, staged_time = capture_time(not_before), capture_time(staged.get("latest_readback_utc"))
    require(start <= staged_time <= now and start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Staged receipt must be current within the verification window on the current Dubai date")

    reviewed = check_review(review, account, scope_pin, groups)
    compared = check_capture(capture, account, staged_pin, groups, reviewed, staged_time, now)
    return {
        "status": "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS",
        "configured_ad_destinations_verified": True,
        "capture_sha256": capture_pin, "review_sha256": review_pin, "scope_sha256": scope_pin,
        "staged_sha256": staged_pin, "selected_groups": len(groups), "ad_rows_compared": compared,
        "reviewed_ads_matched": len(reviewed), **HELD_GATES,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("capture_sha256")
    for name in ("review", "scope", "staged"):
        parser.add_argument(f"--{name}", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    parser.add_argument("--not-before", required=True, metavar="YYYY-MM-DD HH:MM:SS UTC")
    args = parser.parse_args()
    try:
        result = verify(
            pinned_capture(args.capture, args.capture_sha256),
            pinned_capture(args.review, args.review_sha256),
            pinned_capture(args.scope, args.scope_sha256),
            pinned_capture(args.staged, args.staged_sha256),
            args.not_before, capture_sha256=args.capture_sha256, review_sha256=args.review_sha256,
            scope_sha256=args.scope_sha256, staged_sha256=args.staged_sha256,
        )
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, RecursionError):
        result = {"status": "HOLD", "configured_ad_destinations_verified": False, **HELD_GATES,
                  "reason": "Unreadable or malformed private readback input"}
    except ValueError as error:
        result = {"status": "HOLD", "configured_ad_destinations_verified": False, **HELD_GATES, "reason": str(error)}
    print(json.dumps(result))
    return 1 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
