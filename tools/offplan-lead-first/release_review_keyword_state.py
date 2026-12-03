"""Verify the complete positive keyword state across the reviewed Ads transition."""

from datetime import datetime, timedelta
import re

from check_ads_settings_readback import CAPTURE_TIME_FORMAT, require
from check_uae_activation_scope import AD_GROUP_STATUSES, timestamp


ENABLEMENT_SCHEMA = "bsre.offplan.reviewed-keyword-enablement.v1"
SNAPSHOT_SCHEMA = "bsre.offplan.positive-keyword-state-readback.v1"
SNAPSHOT_SOURCE = "AUTHENTICATED_GOOGLE_ADS_POSITIVE_KEYWORD_STATE"
ADS_KEYWORD_STATE_INVALID = "ADS_KEYWORD_STATE_INVALID"
ADS_KEYWORD_STATE_WINDOW_INVALID = "ADS_KEYWORD_STATE_WINDOW_INVALID"
MATCH_TYPES = {"EXACT", "PHRASE", "BROAD"}
REVIEWED_MATCH_TYPES = ("EXACT", "PHRASE")
REVIEW_SCHEMAS = ("bsre.offplan.positive-keyword-review.v1", "bsre.offplan.positive-keyword-review.v2")
IDENTIFIER = re.compile(r"[1-9][0-9]{0,18}")
DIGEST = re.compile(r"[0-9a-f]{64}")


def exact_fields(value, expected):
    return isinstance(value, dict) and value.keys() == expected


def valid_id(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def valid_pin(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def observation_time(value):
    require(isinstance(value, str), ADS_KEYWORD_STATE_WINDOW_INVALID)
    try:
        if value.endswith("Z"):
            observed = datetime.fromisoformat(value[:-1] + "+00:00")
            precision = "milliseconds" if len(value) == 24 else "seconds"
            normalized = observed.isoformat(timespec=precision).replace("+00:00", "Z")
        else:
            observed = timestamp(value)
            normalized = observed.strftime(CAPTURE_TIME_FORMAT)
    except ValueError:
        raise ValueError(ADS_KEYWORD_STATE_WINDOW_INVALID) from None
    require(normalized == value, ADS_KEYWORD_STATE_WINDOW_INVALID)
    return observed


def group_parents(children, account_id):
    """Project the complete, already checked staged ad-group captures to identity pairs."""
    require(isinstance(children, dict) and bool(children), ADS_KEYWORD_STATE_INVALID)
    parents = {}
    for capture in children.values():
        require(isinstance(capture, dict) and capture.get("account_id") == account_id
                and isinstance(capture.get("view"), dict) and isinstance(capture.get("ad_groups"), list),
                ADS_KEYWORD_STATE_INVALID)
        campaign = capture["view"].get("campaign_id")
        rows = capture["ad_groups"]
        require(valid_id(campaign) and type(capture.get("view_total")) is int and capture["view_total"] == len(rows),
                ADS_KEYWORD_STATE_INVALID)
        for row in rows:
            require(isinstance(row, dict) and row.get("campaign_id") == campaign
                    and valid_id(row.get("ad_group_id")) and row["ad_group_id"] not in parents,
                    ADS_KEYWORD_STATE_INVALID)
            parents[row["ad_group_id"]] = campaign
    return parents


def snapshot_rows(snapshot, account_id, scope_sha256, parents):
    require(exact_fields(snapshot, {"schema", "source", "account_id", "scope_sha256", "captured_at_utc", "groups"})
            and snapshot["schema"] == SNAPSHOT_SCHEMA and snapshot["source"] == SNAPSHOT_SOURCE
            and snapshot["account_id"] == account_id and snapshot["scope_sha256"] == scope_sha256,
            ADS_KEYWORD_STATE_INVALID)
    groups = snapshot["groups"]
    require(isinstance(groups, dict) and groups.keys() == parents.keys(), ADS_KEYWORD_STATE_INVALID)
    for group, view in groups.items():
        require(exact_fields(view, {"campaign_id", "statuses", "other_filters", "total", "rows"})
                and view["campaign_id"] == parents[group] and view["statuses"] == AD_GROUP_STATUSES
                and view["other_filters"] == [] and isinstance(view["rows"], dict)
                and type(view["total"]) is int and view["total"] == len(view["rows"]), ADS_KEYWORD_STATE_INVALID)
        for criterion_id, row in view["rows"].items():
            require(valid_id(criterion_id) and exact_fields(row, {"text", "match_type", "status"})
                    and isinstance(row["text"], str) and bool(row["text"].strip())
                    and isinstance(row["match_type"], str) and row["match_type"] in MATCH_TYPES
                    and row["status"] in AD_GROUP_STATUSES, ADS_KEYWORD_STATE_INVALID)
    return {group: view["rows"] for group, view in groups.items()}


def reviewed_enablement(enablement, keyword_review, baseline, selected, account_id, scope_sha256, review_sha256):
    require(exact_fields(enablement, {"schema", "account_id", "scope_sha256", "keyword_review_sha256", "groups"})
            and enablement["schema"] == ENABLEMENT_SCHEMA and enablement["account_id"] == account_id
            and enablement["scope_sha256"] == scope_sha256 and enablement["keyword_review_sha256"] == review_sha256,
            ADS_KEYWORD_STATE_INVALID)
    require(exact_fields(keyword_review, {"schema", "account_id", "scope_sha256", "groups"})
            and keyword_review["schema"] in REVIEW_SCHEMAS and keyword_review["account_id"] == account_id
            and keyword_review["scope_sha256"] == scope_sha256, ADS_KEYWORD_STATE_INVALID)
    enabled_groups, reviewed_groups = enablement["groups"], keyword_review["groups"]
    require(isinstance(enabled_groups, dict) and enabled_groups.keys() == selected.keys()
            and isinstance(reviewed_groups, dict) and reviewed_groups.keys() == selected.keys(),
            ADS_KEYWORD_STATE_INVALID)

    result = {}
    for group, campaign in selected.items():
        decision, reviewed = enabled_groups[group], reviewed_groups[group]
        require(exact_fields(decision, {"campaign_id", "enabled_criterion_ids"}) and decision["campaign_id"] == campaign
                and isinstance(reviewed, dict) and reviewed.get("campaign_id") == campaign,
                ADS_KEYWORD_STATE_INVALID)
        baseline_active = {key: value for key, value in baseline[group].items() if value["status"] != "Removed"}
        require(reviewed.get("criteria") == baseline_active
                and all(row["status"] == "Paused" and row["match_type"] in REVIEWED_MATCH_TYPES
                        for row in baseline_active.values()), ADS_KEYWORD_STATE_INVALID)
        ids = decision["enabled_criterion_ids"]
        require(isinstance(ids, list) and bool(ids) and all(valid_id(key) and key in baseline_active for key in ids)
                and len(set(ids)) == len(ids), ADS_KEYWORD_STATE_INVALID)
        result[group] = set(ids)
    return result


def verify_keyword_state(stage, baseline, current, enablement, keyword_review, *, account_id, scope_sha256,
                         review_sha256, children, selected, not_before, now):
    """Return the latest verified UTC observation for staged, serving or rollback evidence."""
    require(stage in ("staged", "serving", "rollback") and isinstance(account_id, str) and bool(account_id)
            and valid_pin(scope_sha256) and valid_pin(review_sha256), ADS_KEYWORD_STATE_INVALID)
    require(all(isinstance(bound, datetime) and bound.utcoffset() == timedelta(0) for bound in (not_before, now))
            and not_before <= now, ADS_KEYWORD_STATE_WINDOW_INVALID)
    parents = group_parents(children, account_id)
    require(isinstance(selected, dict) and bool(selected)
            and all(group in parents and parents[group] == campaign for group, campaign in selected.items()),
            ADS_KEYWORD_STATE_INVALID)
    baseline_rows = snapshot_rows(baseline, account_id, scope_sha256, parents)
    enable_by_group = reviewed_enablement(enablement, keyword_review, baseline_rows, selected, account_id, scope_sha256,
                                          review_sha256)
    baseline_at = observation_time(baseline["captured_at_utc"])
    if stage == "staged":
        require(current is None or current == baseline, ADS_KEYWORD_STATE_INVALID)
        require(not_before <= baseline_at <= now, ADS_KEYWORD_STATE_WINDOW_INVALID)
        return baseline_at

    current_rows = snapshot_rows(current, account_id, scope_sha256, parents)
    current_at = observation_time(current["captured_at_utc"])
    require(baseline_at < not_before <= current_at <= now, ADS_KEYWORD_STATE_WINDOW_INVALID)
    expected = baseline_rows.copy()
    if stage == "serving":
        for group, ids in enable_by_group.items():
            expected[group] = baseline_rows[group].copy()
            expected[group].update({key: dict(baseline_rows[group][key], status="Enabled") for key in ids})
    require(current_rows == expected, ADS_KEYWORD_STATE_INVALID)
    return current_at
