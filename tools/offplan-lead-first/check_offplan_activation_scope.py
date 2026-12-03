"""Compare pinned Ads captures with a reviewed off-plan activation scope."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from check_ads_settings_readback import (CAPTURE_TIME_FORMAT, check_applied_pools, check_visible_search_settings,
                                         pinned_capture, read_plan, require, roster)
from check_uae_activation_scope import AD_GROUP_STATUSES, STAGE_STATES as UAE_STAGES, check_children, timestamp
from release_review_budget_search import check_budget_assignments, verify_budget_search
from release_review_keyword_state import observation_time, verify_keyword_state


SCOPE_SCHEMA = "bsre.offplan.activation-scope.v1"
CHILD_SCHEMA = "bsre.offplan.all-ad-group-readback.v1"
STAGES = {"staged": UAE_STAGES["staged"], "serving": UAE_STAGES["enabled"], "rollback": UAE_STAGES["rollback"]}
MATCHED = "MATCHED_OFFPLAN_ACTIVATION_SCOPE"
PROTECTED_CHILD_STATES = "protected_child_states_sha256"
STAGED_CHILD_CAPTURE = "staged_child_capture_sha256"
STAGED_CONTINUITY = ("account_id", "scope_sha256", "reference_sha256", "selected_markets",
                     PROTECTED_CHILD_STATES, STAGED_CHILD_CAPTURE)
ROLLBACK_BUDGET_INPUTS = (
    "staged_receipt", "staged_settings", "staged_budget_assignments", "staged_budget_search",
    "rollback_budget_assignments", "rollback_budget_search",
)
ROLLBACK_KEYWORD_INPUTS = (
    "staged_receipt", "staged_settings", "staged_children", "staged_keyword_state", "rollback_keyword_state",
    "keyword_enablement", "keyword_review", "keyword_authority",
)
KEYWORD_PROOF_MAX_BYTES = 2_000_000


def valid_group_id(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) is not None


def selected_groups(scope, account_id, pools, uae_group, resale_group):
    require(isinstance(scope, dict) and set(scope) == {"schema", "account_id", "markets"}
            and scope["schema"] == SCOPE_SCHEMA and scope["account_id"] == account_id,
            "Wrong activation scope schema or account")
    markets = scope["markets"]
    require(isinstance(markets, dict) and bool(markets) and markets.keys() <= pools.keys(),
            "Select a nonempty subset of the five applied markets")
    seen = {uae_group, resale_group}
    selected = {}
    for country, row in markets.items():
        require(isinstance(row, dict) and set(row) == {"campaign_id", "offplan_ad_group_ids"}
                and row["campaign_id"] == pools[country]["id"], f"{country} approved parent identity differs")
        ids = row["offplan_ad_group_ids"]
        require(isinstance(ids, list) and bool(ids) and all(valid_group_id(group) for group in ids)
                and len(ids) == len(set(ids)), f"{country} invalid or duplicate off-plan group IDs")
        selected[country] = set(ids)
        if country == "AE":
            require(ids == [uae_group], "UAE scope must name the retained off-plan group only")
        else:
            require(not seen.intersection(ids), f"{country} off-plan group ID belongs to another scope")
            seen.update(ids)
    return selected


def check_market_children(capture, account_id, parent_id, allowed, child_state):
    require(isinstance(capture, dict) and capture.get("schema") == CHILD_SCHEMA,
            "All-status market child readback required")
    require(capture["account_id"] == account_id and capture["campaign_or_ad_group_changes"] is False,
            "Wrong child readback account or write recorded")
    require(capture["view"] == {"campaign_id": parent_id, "ad_group_statuses": AD_GROUP_STATUSES, "other_filters": []},
            "Expected an all-status ad-group view scoped only to the exact market parent")
    rows = capture["ad_groups"]
    require(isinstance(rows, list), "Missing ad-group rows")
    by_id = {row["ad_group_id"]: row["explicit_status"] for row in rows}
    require(type(capture["view_total"]) is int and capture["view_total"] == len(rows) == len(by_id),
            "Incomplete or duplicate ad-group rows")
    require(all(row["campaign_id"] == parent_id and valid_group_id(row["ad_group_id"]) for row in rows)
            and all(status in AD_GROUP_STATUSES for status in by_id.values()), "Invalid ad-group identity or status")
    require(allowed <= by_id.keys() and all(by_id[group] == child_state for group in allowed),
            "An approved off-plan group is missing or differs from the selected stage")
    expected_enabled = allowed if child_state == "Enabled" else set()
    require({group for group, state in by_id.items() if state == "Enabled"} == expected_enabled,
            "Unexpected enabled group outside the reviewed off-plan scope")
    return by_id.keys()


def child_digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def check_prior(stage, prior, account, scope_sha256, reference_sha256, start, protected_child_states):
    if stage == "staged":
        require(prior is None, "A staged check starts a new verification sequence")
        return
    allowed = ("staged",) if stage == "serving" else ("staged", "serving")
    require(isinstance(prior, dict) and prior.get("status") == MATCHED and prior.get("scope_match") is True
            and prior.get("launch_authorized") is False and prior.get("stage") in allowed
            and prior.get("account_id") == account and isinstance(prior.get("earliest_readback_utc"), str),
            "A matched prior stage receipt with a complete readback window is required")
    require(prior.get("scope_sha256") == scope_sha256 and prior.get("reference_sha256") == reference_sha256,
            "Reviewed scope or frozen reference differs from the prior stage")
    require(timestamp(prior["earliest_readback_utc"]) <= timestamp(prior["latest_readback_utc"]) < start,
            "Current stage must follow the prior stage readbacks")
    captured = prior.get(STAGED_CHILD_CAPTURE)
    require(isinstance(captured, str) and re.fullmatch(r"[0-9a-f]{64}", captured) is not None,
            "Prior stage must bind the complete staged ad-group captures")
    require(prior.get(PROTECTED_CHILD_STATES) == protected_child_states,
            "Unreviewed ad-group identities or statuses differ from the staged roster")


def verify(stage, current, children, reference, scope, not_before, *, scope_sha256, reference_sha256,
           settings_capture_sha256=None, prior=None, now=None):
    parent_state, child_state = STAGES[stage]
    require(all(isinstance(pin, str) and re.fullmatch(r"[0-9a-fA-F]{64}", pin) for pin in (scope_sha256, reference_sha256)),
            "Valid reviewed scope and frozen reference pins are required")
    require(settings_capture_sha256 is None
            or isinstance(settings_capture_sha256, str) and re.fullmatch(r"[0-9a-fA-F]{64}", settings_capture_sha256),
            "Invalid current Settings capture pin")
    scope_sha256, reference_sha256 = scope_sha256.lower(), reference_sha256.lower()
    plan, applied = read_plan()
    account = plan["account_id"]
    markets = {market["country_code"]: market for market in plan["markets"]}
    uae = markets["AE"]
    uae_group, resale_group = uae["offplan_ad_group_id"], plan["resale_ad_group_keep_paused"]

    baseline = roster(reference, account)
    pools, configured_budget = check_applied_pools(baseline, plan, applied)
    require(all(baseline[row["id"]]["campaign_state"] == "Paused" for row in pools.values()),
            "All five applied parents must be paused in the frozen reference")
    selected = selected_groups(scope, account, pools, uae_group, resale_group)
    parents = {country: pools[country]["id"] for country in selected}
    enabled = set(parents.values()) if parent_state == "Enabled" else set()
    observed = roster(current, account, enabled_campaign_ids=enabled)
    check_applied_pools(observed, plan, applied)
    for country, parent in parents.items():
        check_visible_search_settings(observed[parent], markets[country])
    expected = {key: row["campaign_state"] for key, row in baseline.items()}
    expected.update(dict.fromkeys(enabled, "Enabled"))
    require({key: row["campaign_state"] for key, row in observed.items()} == expected,
            "Campaign identity or status differs from the frozen roster for this stage")

    require(isinstance(children, dict) and children.keys() == selected.keys() | {"AE"},
            "Complete child readbacks required for selected markets and the shared UAE parent")
    uae_child_state = child_state if "AE" in selected else "Paused"
    check_children(children["AE"], account, uae["campaign_id"], uae_group, resale_group, uae_child_state)
    seen = {uae_group, resale_group}
    for country, groups in selected.items():
        if country == "AE":
            continue
        observed_groups = check_market_children(children[country], account, parents[country], groups, child_state)
        require(not seen.intersection(observed_groups), "An ad-group identity appears under multiple parents")
        seen.update(observed_groups)

    protected_children = {
        country: {row["ad_group_id"]: row["explicit_status"] for row in capture["ad_groups"]
                  if row["ad_group_id"] not in selected.get(country, ())}
        for country, capture in children.items()
    }
    protected_child_states = child_digest(protected_children)

    start = timestamp(not_before)
    now = now if now is not None else datetime.now(timezone.utc)
    require(timestamp(reference["captured_at_utc"]) < start <= now,
            "Readback window must follow the frozen reference and begin by the verification time")
    observed_times = [timestamp(capture["captured_at_utc"]) for capture in (current, *children.values())]
    require(all(start <= observed_time <= now for observed_time in observed_times),
            "All current readbacks must be captured within the verification window")
    check_prior(stage, prior, account, scope_sha256, reference_sha256, start, protected_child_states)

    return {
        "status": MATCHED, "scope_match": True, "launch_authorized": False,
        "stage": stage, "account_id": account, "campaigns_compared": len(observed),
        "scope_sha256": scope_sha256, "reference_sha256": reference_sha256,
        PROTECTED_CHILD_STATES: protected_child_states,
        STAGED_CHILD_CAPTURE: child_digest(children) if stage == "staged" else prior[STAGED_CHILD_CAPTURE],
        "settings_capture_sha256": settings_capture_sha256.lower() if settings_capture_sha256 is not None else None,
        "earliest_readback_utc": min(observed_times).strftime(CAPTURE_TIME_FORMAT),
        "latest_readback_utc": max(observed_times).strftime(CAPTURE_TIME_FORMAT),
        "selected_markets": sorted(selected), "child_readback_markets": sorted(children),
        "configured_daily_budget_aed": configured_budget,
        "enabled_daily_budget_aed": sum(row["average_daily_budget_AED"] for row in pools.values() if row["id"] in enabled),
        "uae_resale_ad_group_state": "Paused", "actual_serving_verified": False,
        "staffed_weekly_schedule_verified": False,
    }


def verify_rollback_budgets(rollback, prior, current, reference, documents, pins, *, not_before, now):
    """Compare the original staged and rollback Search responses for the same five budgets."""
    staged = documents["staged_receipt"]
    require(staged.get("status") == MATCHED and staged.get("scope_match") is True
            and staged.get("stage") == "staged" and staged.get("launch_authorized") is False
            and all(staged[key] == rollback[key] for key in STAGED_CONTINUITY)
            and (prior["stage"] != "staged" or prior == staged)
            and staged.get("settings_capture_sha256") == pins["staged_settings"],
            "Rollback budget proof must bind the original staged activation and Settings captures")
    staged_settings = documents["staged_settings"]
    account = rollback["account_id"]
    staged_rows = roster(staged_settings, account)
    baseline_rows = roster(reference, account)
    require({key: row["campaign_state"] for key, row in staged_rows.items()}
            == {key: row["campaign_state"] for key, row in baseline_rows.items()},
            "Staged Settings campaign identities or statuses differ from the frozen roster")
    plan, applied = read_plan()
    pools, _ = check_applied_pools(staged_rows, plan, applied)

    staged_settings_at = timestamp(staged_settings["captured_at_utc"])
    staged_bound = timestamp(prior["earliest_readback_utc"] if prior["stage"] == "serving" else not_before)
    require(timestamp(reference["captured_at_utc"]) < timestamp(staged["earliest_readback_utc"])
            <= staged_settings_at <= timestamp(staged["latest_readback_utc"]) < staged_bound,
            "Original staged Settings are outside the staged readback window")
    staged_budgets = documents["staged_budget_assignments"]
    staged_budget_at = check_budget_assignments(staged_budgets, staged, account, pools,
                                               staged_settings_at, staged_bound)
    require(staged_budget_at < staged_bound, "Staged budget readback must precede the next stage")
    rollback_budgets = documents["rollback_budget_assignments"]
    check_budget_assignments(rollback_budgets, rollback, account, pools, timestamp(current["captured_at_utc"]), now)
    require(rollback_budgets["assignments"] == staged_budgets["assignments"],
            "Rollback budget resources or assignments differ from the staged budgets")
    verify_budget_search(documents["staged_budget_search"], pins["staged_budget_search"], staged_budgets)
    verify_budget_search(documents["rollback_budget_search"], pins["rollback_budget_search"], rollback_budgets)
    return {"status": "MATCHED_OFFPLAN_ROLLBACK_BUDGET_RESTORATION", "budgets_compared": len(pools),
            **{f"{name}_sha256": pins[name] for name in ROLLBACK_BUDGET_INPUTS}}


def verify_rollback_keywords(rollback, prior, reference, scope, documents, pins, *, not_before, now):
    """Replay the authorized staged keyword baseline before comparing rollback state."""
    staged, children = documents["staged_receipt"], documents["staged_children"]
    scope_pin, reference_pin = rollback["scope_sha256"], rollback["reference_sha256"]
    staged_latest = timestamp(staged["latest_readback_utc"])
    rebuilt = verify("staged", documents["staged_settings"], children, reference, scope,
                     staged["earliest_readback_utc"], scope_sha256=scope_pin, reference_sha256=reference_pin,
                     settings_capture_sha256=pins["staged_settings"], now=staged_latest)
    require(rebuilt == staged and all(staged[key] == rollback[key] for key in STAGED_CONTINUITY)
            and (prior["stage"] != "staged" or prior == staged),
            "Rollback keyword proof must replay the original staged activation and ad-group captures")

    from release_review_authority import AUTHORITY_SCHEMA, check_decisions

    authority = documents["keyword_authority"]
    ads_review = authority.get("ads_review")
    authority_pins = ("staged_receipt", "staged_keyword_state", "keyword_review", "keyword_enablement")
    require(authority.get("schema") == AUTHORITY_SCHEMA and isinstance(ads_review, dict)
            and all(authority.get(key) == rollback[key] for key in ("account_id", "scope_sha256", "selected_markets"))
            and all(ads_review.get(f"{name}_sha256") == pins[name] for name in authority_pins),
            "Rollback keyword proof differs from the reviewed authority scope or inputs")
    check_decisions(authority.get("owner"), authority.get("independent_review"))
    authority_at = observation_time(authority.get("observed_at_utc"))
    authority_expires = observation_time(authority.get("valid_until_utc"))
    follows_serving = prior["stage"] == "serving"
    preceding_stage = timestamp(prior["earliest_readback_utc"] if follows_serving else not_before)
    require(staged_latest <= authority_at < preceding_stage,
            "Staged keyword authority must follow staged Settings and groups and precede the next stage")
    require(authority_at < authority_expires, "Keyword launch authority expiry must follow its observation")
    if follows_serving:
        require(preceding_stage < authority_expires, "Original serving readback must begin before keyword launch authority expires")

    selected = {group: row["campaign_id"] for row in scope["markets"].values() for group in row["offplan_ad_group_ids"]}
    identity = {"account_id": rollback["account_id"], "scope_sha256": scope_pin, "children": children,
                "selected": selected, "review_sha256": pins["keyword_review"]}
    baseline, restored = documents["staged_keyword_state"], documents["rollback_keyword_state"]
    enablement, review = documents["keyword_enablement"], documents["keyword_review"]
    verify_keyword_state("staged", baseline, None, enablement, review, not_before=staged_latest, now=authority_at,
                         **identity)
    verify_keyword_state("rollback", baseline, restored, enablement, review,
                         not_before=timestamp(rollback["latest_readback_utc"]), now=now, **identity)
    return {"status": "MATCHED_OFFPLAN_ROLLBACK_KEYWORD_RESTORATION",
            "observed_at_utc": restored["captured_at_utc"], "groups_compared": len(restored["groups"]),
            **{f"{name}_sha256": pins[name] for name in ROLLBACK_KEYWORD_INPUTS}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("campaigns", type=Path)
    parser.add_argument("campaigns_sha256")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--reference-sha256", required=True)
    parser.add_argument("--scope", type=Path, required=True, help="Reviewed account and selected parent/group IDs")
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument("--prior", type=Path, help="Matched preceding stage receipt for serving or rollback")
    parser.add_argument("--prior-sha256")
    parser.add_argument("--children", nargs=3, action="append", required=True, metavar=("MARKET", "FILE", "SHA256"))
    parser.add_argument("--not-before", required=True, metavar="YYYY-MM-DD HH:MM:SS UTC")
    for name in dict.fromkeys((*ROLLBACK_KEYWORD_INPUTS, *ROLLBACK_BUDGET_INPUTS)):
        help_text = ("Required for rollback keyword restoration." if name in ROLLBACK_KEYWORD_INPUTS
                     else "Optional native budget proof. Supply all four budget inputs together.")
        parser.add_argument("--" + name.replace("_", "-"), nargs=2, metavar=("FILE", "SHA256"),
                            help=help_text)
    args = parser.parse_args()
    budget_files = {name: getattr(args, name) for name in ROLLBACK_BUDGET_INPUTS if getattr(args, name)}
    keyword_files = {name: getattr(args, name) for name in ROLLBACK_KEYWORD_INPUTS if getattr(args, name)}
    now = datetime.now(timezone.utc)
    try:
        require(args.stage == "rollback" or not (budget_files or keyword_files),
                "Restoration proof is only valid for rollback")
        require(bool(args.prior) == bool(args.prior_sha256), "Prior stage receipt and pin must be provided together")
        prior = pinned_capture(args.prior, args.prior_sha256) if args.prior else None
        markets = [market for market, _, _ in args.children]
        require(len(markets) == len(set(markets)), "Duplicate child market capture")
        current = pinned_capture(args.campaigns, args.campaigns_sha256)
        reference = pinned_capture(args.reference, args.reference_sha256)
        scope = pinned_capture(args.scope, args.scope_sha256)
        result = verify(args.stage, current,
                        {market: pinned_capture(Path(path), pin) for market, path, pin in args.children},
                        reference, scope,
                        args.not_before, scope_sha256=args.scope_sha256, reference_sha256=args.reference_sha256,
                        settings_capture_sha256=args.campaigns_sha256, prior=prior, now=now)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(json.dumps({"status": "HOLD", "scope_match": False, "launch_authorized": False, "reason": str(error)}))
        return 1
    exit_code = 0
    if args.stage == "rollback":
        try:
            require(keyword_files.keys() == set(ROLLBACK_KEYWORD_INPUTS), "All rollback keyword proof inputs are required")
            documents = {name: pinned_capture(Path(path), pin, max_bytes=KEYWORD_PROOF_MAX_BYTES)
                         for name, (path, pin) in keyword_files.items()}
            pins = {name: pin.lower() for name, (_, pin) in keyword_files.items()}
            result["keyword_restoration"] = verify_rollback_keywords(
                result, prior, reference, scope, documents, pins, not_before=args.not_before, now=now,
            )
            result["keyword_restoration"]["prior_sha256"] = args.prior_sha256.lower()
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as error:
            result["status"] = "HOLD"
            result["keyword_restoration"] = {"status": "HOLD", "reason": str(error)}
            exit_code = 1
        result["budget_restoration"] = {"status": "AWAITING_NATIVE_BUDGET_READBACK"}
        if budget_files.keys() - set(ROLLBACK_KEYWORD_INPUTS):
            try:
                require(budget_files.keys() == set(ROLLBACK_BUDGET_INPUTS), "All rollback budget proof inputs are required")
                documents = {name: pinned_capture(Path(path), pin) for name, (path, pin) in budget_files.items()}
                pins = {name: pin.lower() for name, (_, pin) in budget_files.items()}
                result["budget_restoration"] = verify_rollback_budgets(
                    result, prior, current, reference, documents, pins, not_before=args.not_before, now=now,
                )
            except (OSError, KeyError, TypeError, ValueError, AttributeError) as error:
                result["budget_restoration"] = {"status": "HOLD", "reason": str(error)}
                exit_code = 1
    print(json.dumps(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
