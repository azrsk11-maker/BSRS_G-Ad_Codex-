"""Compare reviewed off-plan Ads readbacks at staging, serving and rollback."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, pinned_capture, read_plan, require
from check_native_draft_readback import DUBAI, SITE, exact_fields, strings
from check_offplan_activation_scope import MATCHED as SCOPE_MATCHED, STAGES, selected_groups, valid_group_id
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


def check_capture(capture, account, binding, groups, reviewed, after, now, stage):
    exact_fields(capture, {"schema", "account_id", "changes_made", "views"} | binding.keys(),
                 "Expected a complete normalized all-status Ads readback")
    require(capture["schema"] == CAPTURE_SCHEMA and capture["account_id"] == account
            and all(capture[key] == expected for key, expected in binding.items())
            and capture["changes_made"] is False, "Ad readback account, staged binding or read-only status differs")
    require(isinstance(capture["views"], list), "Missing selected group Ads views")
    observed_groups = set()
    observed_ads = {}
    view_times = []
    matched = set()
    expected_status = "Enabled" if stage == "serving" else "Paused"
    for view in capture["views"]:
        exact_fields(view, {"source", "campaign_id", "ad_group_id", "ad_statuses", "other_filters",
                            "captured_at_utc", "view_total", "ads"}, "Incomplete all-status Ads view")
        group, parent = view["ad_group_id"], view["campaign_id"]
        require(valid_group_id(group) and group in groups and group not in observed_groups
                and parent == groups[group][1], "Unexpected or duplicate selected group view")
        observed_groups.add(group)
        require(view["source"] == "AUTHENTICATED_GOOGLE_ADS_ADS_VIEW" and view["ad_statuses"] == AD_STATUSES
                and view["other_filters"] == [], "Expected an authenticated all-status Ads view with no extra filters")
        observed_time = capture_time(view["captured_at_utc"])
        require(after < observed_time <= now,
                f"Ad readback must follow the {stage} readbacks in the current verification window")
        view_times.append(observed_time)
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
            observed_ads[ad] = row
            require(row["explicit_status"] != "Enabled" or (stage == "serving" and ad in reviewed),
                    "Unexpected enabled ad in a selected group")
            if ad in reviewed:
                expected = reviewed[ad]
                require(expected["ad_group_id"] == group and row["explicit_status"] == expected_status,
                        f"Reviewed ad must be {expected_status.lower()} in its selected group")
                require(row["final_urls"] == [expected["final_url"]]
                        and row["final_mobile_urls"] in ([], [expected["final_url"]]),
                        "Desktop or mobile final URL differs from the reviewed exact URL")
                matched.add(ad)
    require(observed_groups == groups.keys(), "Missing complete Ads readback for a selected group")
    require(matched == reviewed.keys(), "A reviewed ad is missing from the Ads readback")
    return observed_ads, max(view_times)


def staged_receipt(pins, groups, reviewed, ads, account, start, latest):
    return {
        "status": "MATCHED_OFFPLAN_CONFIGURED_AD_DESTINATIONS",
        "configured_ad_destinations_verified": True,
        "account_id": account, "not_before_utc": start.strftime(CAPTURE_TIME_FORMAT),
        "latest_ad_readback_utc": latest.strftime(CAPTURE_TIME_FORMAT),
        **pins, "selected_groups": len(groups), "ad_rows_compared": len(ads),
        "reviewed_ads_matched": len(reviewed), **HELD_GATES,
    }


def verify(capture, review, scope, staged, not_before, *, capture_sha256, review_sha256, scope_sha256,
           staged_sha256, now=None, stage="staged", activation=None, activation_sha256=None,
           staged_ad_capture=None, staged_ad_capture_sha256=None, staged_ad_receipt=None,
           staged_ad_receipt_sha256=None):
    require(stage in STAGES, "Unknown ad readback stage")
    pins = (capture_sha256, review_sha256, scope_sha256, staged_sha256)
    require(all(valid_digest(pin) for pin in pins), "Valid Ads, review, scope and staged receipt pins are required")
    capture_pin, review_pin, scope_pin, staged_pin = (pin.lower() for pin in pins)
    receipt_pins = {"capture_sha256": capture_pin, "review_sha256": review_pin, "scope_sha256": scope_pin,
                    "staged_sha256": staged_pin}
    staged_binding = {"staged_sha256": staged_pin}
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
    start = capture_time(not_before)
    staged_first = capture_time(staged.get("earliest_readback_utc"))
    staged_time = capture_time(staged.get("latest_readback_utc"))
    reviewed = check_review(review, account, scope_pin, groups)
    transition_documents = (activation, staged_ad_capture, staged_ad_receipt)
    transition_pins = (activation_sha256, staged_ad_capture_sha256, staged_ad_receipt_sha256)
    current_date = start.astimezone(DUBAI).date() == now.astimezone(DUBAI).date()
    if stage == "staged":
        require(all(value is None for value in (*transition_documents, *transition_pins)),
                "Transition inputs are only valid for serving or rollback")
        require(current_date and start <= staged_first <= staged_time <= now,
                "Staged receipt must be current within the verification window on the current Dubai date")
        ads, latest = check_capture(capture, account, staged_binding, groups, reviewed, staged_time, now, stage)
        return staged_receipt(receipt_pins, groups, reviewed, ads, account, start, latest)

    require(all(isinstance(document, dict) for document in transition_documents)
            and all(valid_digest(pin) for pin in transition_pins),
            "Serving and rollback require a pinned activation receipt, staged ad capture and staged ad receipt")
    activation_pin, baseline_pin, baseline_receipt_pin = (pin.lower() for pin in transition_pins)
    require(current_date and staged_time < start <= now,
            "The action-time window must follow staging and begin on the current Dubai date")
    baseline, baseline_time = check_capture(staged_ad_capture, account, staged_binding, groups, reviewed,
                                            staged_time, start, "staged")
    metadata = {"account_id", "not_before_utc", "latest_ad_readback_utc"}
    legacy = staged_ad_receipt.keys().isdisjoint(metadata)
    require(legacy or metadata <= staged_ad_receipt.keys(), "Incomplete staged ad receipt metadata")
    staged_start = staged_first if legacy else capture_time(staged_ad_receipt["not_before_utc"])
    require(staged_start <= staged_first <= staged_time and baseline_time < start
            and staged_start.astimezone(DUBAI).date() == baseline_time.astimezone(DUBAI).date(),
            "All staged ad readbacks must precede the action-time window on the staged Dubai date")
    expected_receipt = staged_receipt(dict(receipt_pins, capture_sha256=baseline_pin), groups, reviewed,
                                      baseline, account, staged_start, baseline_time)
    if legacy:
        for key in metadata:
            del expected_receipt[key]
    require(json.dumps(staged_ad_receipt, sort_keys=True) == json.dumps(expected_receipt, sort_keys=True),
            "The staged ad receipt differs from the retained capture, review, scope or staged activation receipt")

    expected_budget = sum(pools[country]["average_daily_budget_AED"] for country in selected) if stage == "serving" else 0
    require(activation.get("status") == SCOPE_MATCHED and activation.get("scope_match") is True
            and activation.get("stage") == stage and activation.get("account_id") == account
            and activation.get("scope_sha256") == scope_pin
            and activation.get("reference_sha256") == staged["reference_sha256"]
            and activation.get("selected_markets") == sorted(selected)
            and activation.get("child_readback_markets") == sorted(selected.keys() | {"AE"})
            and activation.get("launch_authorized") is False and activation.get("actual_serving_verified") is False
            and type(activation.get("enabled_daily_budget_aed")) is int
            and activation["enabled_daily_budget_aed"] == expected_budget
            and activation.get("uae_resale_ad_group_state") == "Paused"
            and valid_digest(activation.get("settings_capture_sha256"))
            and activation["settings_capture_sha256"].lower() != staged["settings_capture_sha256"].lower(),
            "Expected a matched current activation receipt for the same account, scope, reference and requested stage")
    activation_first = capture_time(activation.get("earliest_readback_utc"))
    activation_time = capture_time(activation.get("latest_readback_utc"))
    require(start <= activation_first <= activation_time <= now,
            "Current activation receipt is outside the action-time window")
    binding = {**staged_binding, "stage": stage, "activation_sha256": activation_pin,
               "staged_ad_receipt_sha256": baseline_receipt_pin}
    observed, latest = check_capture(capture, account, binding, groups, reviewed, activation_time, now, stage)
    require(observed.keys() == baseline.keys(), "Current ad roster has new or missing staged ad IDs")
    for ad, before in baseline.items():
        after = observed[ad]
        require(all(after[key] == before[key] for key in ("campaign_id", "ad_group_id")),
                "A staged ad changed its parent campaign or group")
        require(all(after[key] == before[key] for key in ("final_urls", "final_mobile_urls")),
                "Staged desktop or mobile final URL evidence changed")
        if stage == "rollback" or ad not in reviewed:
            require(after["explicit_status"] == before["explicit_status"], "A staged ad status was not preserved")

    return {"status": "MATCHED_OFFPLAN_AD_STAGE_TRANSITION", "stage": stage, "ad_stage_transition_verified": True,
            "configured_ad_destinations_verified": True, "actual_serving_verified": False, **receipt_pins,
            "account_id": account, "reference_sha256": staged["reference_sha256"], "activation_sha256": activation_pin,
            "staged_ad_capture_sha256": baseline_pin, "staged_ad_receipt_sha256": baseline_receipt_pin,
            "not_before_utc": not_before, "latest_ad_readback_utc": latest.strftime(CAPTURE_TIME_FORMAT),
            "selected_groups": len(groups), "ad_rows_compared": len(observed), "reviewed_ads_matched": len(reviewed),
            "reviewed_ads_enabled": len(reviewed) if stage == "serving" else 0, **HELD_GATES}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("capture_sha256")
    parser.add_argument("--stage", choices=STAGES, default="staged")
    for name in ("review", "scope", "staged"):
        parser.add_argument(f"--{name}", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    parser.add_argument("--not-before", required=True, metavar="YYYY-MM-DD HH:MM:SS UTC")
    transition_names = ("activation", "staged_ad_capture", "staged_ad_receipt")
    for name in transition_names:
        flag = name.replace("_", "-")
        parser.add_argument(f"--{flag}", type=Path)
        parser.add_argument(f"--{flag}-sha256")
    args = parser.parse_args()
    held_gates = dict(HELD_GATES, configured_ad_destinations_verified=False)
    if args.stage != "staged":
        held_gates.update(ad_stage_transition_verified=False, actual_serving_verified=False)
    try:
        transition = {}
        for name in transition_names:
            path, pin = getattr(args, name), getattr(args, f"{name}_sha256")
            require((path is None) == (pin is None), f"--{name.replace('_', '-')} requires both a file and SHA-256 pin")
            if path is not None:
                transition[name] = pinned_capture(path, pin)
                transition[f"{name}_sha256"] = pin
        result = verify(
            pinned_capture(args.capture, args.capture_sha256),
            pinned_capture(args.review, args.review_sha256),
            pinned_capture(args.scope, args.scope_sha256),
            pinned_capture(args.staged, args.staged_sha256),
            args.not_before, capture_sha256=args.capture_sha256, review_sha256=args.review_sha256,
            scope_sha256=args.scope_sha256, staged_sha256=args.staged_sha256, stage=args.stage, **transition,
        )
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, RecursionError):
        result = {"status": "HOLD", **held_gates, "reason": "Unreadable or malformed private readback input"}
    except ValueError as error:
        result = {"status": "HOLD", **held_gates, "reason": str(error)}
    print(json.dumps(result))
    return 1 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
