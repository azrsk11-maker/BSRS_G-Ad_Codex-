"""Compare the held off-plan schedule with the covered UAE marketing-call window."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from check_ads_settings_readback import HERE, pinned_capture, require
from check_staffed_schedules import SHIFT, ZONE, exact_week
from release_review_authority import FIRST_CONTACT_MINUTES


MARKETING_WINDOW = ("09:00", "18:00")
MARKETS = {"AE", "DE", "FR", "IN", "TW"}


def minutes(clock):
    hour, minute = map(int, clock.split(":"))
    return 60 * hour + minute


def clock(value):
    hour, minute = divmod(value, 60)
    return f"{hour:02d}:{minute:02d}"


def assess(plan, applied, preview):
    agreed = {row["country_code"]: row for row in plan["markets"]}
    pools = {row["country"]: row for row in applied["campaigns"]}
    proposed = {row["market"]: row for row in preview["proposed_campaigns"]}
    require(plan["account_id"] == applied["account_id"] == preview["account_id"]
            and len(plan["markets"]) == len(applied["campaigns"]) == 5
            and agreed.keys() == pools.keys() == MARKETS
            and len({row["id"] for row in pools.values()}) == 5, "Different or incomplete off-plan account scope")
    require(all(row["schedule_timezone"] == ZONE and row["schedule"] == "-".join(SHIFT) + " daily"
                for row in agreed.values()) and preview["time_zone"] == ZONE
            and exact_week(preview["weekly_intervals"]), "Different staffed week")
    require(preview["status"] == "LOCAL_PREVIEW_AWAITING_SCOPED_APPROVAL"
            and preview["provider_preview_run"] is False and preview["provider_changed"] is False
            and len(preview["proposed_campaigns"]) == len(proposed) == 4 and proposed.keys() == MARKETS - {"AE"}
            and preview["expected_interval_additions"] == 28
            and preview["preserve_uae_campaign_id"] == pools["AE"]["id"],
            "Different or applied campaign schedule preview")
    for market, row in proposed.items():
        require(row["campaign_id"] == pools[market]["id"]
                and row["campaign_name"] == pools[market]["name"] == agreed[market]["campaign_name"]
                and row["interval_count"] == 7 and row["existing_interval_count"] == 0,
                f"Different preview scope for {market}")
    budget = plan["aggregate_average_daily_budget_aed"]
    target = plan["daily_enquiry_target"]
    require(budget == preview["staged_aggregate_average_daily_budget_aed"]
            == sum(row["daily_average_budget_aed"] for row in agreed.values())
            == applied["aggregate_offplan_average_daily_budget_AED"] == 2500
            and type(target) is int and target == 345
            and all(row["status"] == "Paused" for row in pools.values()), "Different budget, target or saved status")

    office_start, office_end = map(minutes, SHIFT)
    overlap_start = max(office_start, minutes(MARKETING_WINDOW[0]))
    overlap_end = min(office_end, minutes(MARKETING_WINDOW[1]))
    full_sla_end = overlap_end - FIRST_CONTACT_MINUTES
    return {
        "status": "CONTACT_POLICY_REVIEW_REQUIRED",
        "review_only": True,
        "campaign_mutation_authorized": False,
        "approved_schedule_changed": False,
        "jurisdiction_and_callback_scope_confirmed": False,
        "account_id": plan["account_id"],
        "time_zone": ZONE,
        "planned_markets": sorted(MARKETS),
        "aggregate_average_daily_budget_aed": budget,
        "daily_enquiry_target": target,
        "first_contact_target_minutes": FIRST_CONTACT_MINUTES,
        "planned_staff_shift": list(SHIFT),
        "official_covered_marketing_window": list(MARKETING_WINDOW),
        "scenario_if_marketing_rules_apply": {
            "staffed_covered_contact_window": [clock(overlap_start), clock(overlap_end)],
            "full_first_contact_target_window": [clock(overlap_start), clock(full_sla_end)],
            "shorter_remaining_window": [clock(full_sla_end), clock(overlap_end)],
            "outside_covered_contact_window": [clock(overlap_end), clock(office_end)],
            "campaign_minutes_per_week_with_no_remaining_covered_call_window": (office_end - overlap_end) * 7 * len(agreed),
            "campaign_minutes_per_week_without_full_target_window": (office_end - full_sla_end) * 7 * len(agreed),
            "uniform_target_per_staff_hour": round(target * 60 / (office_end - office_start), 3),
            "uniform_target_per_covered_contact_hour": round(target * 60 / (overlap_end - overlap_start), 3),
        },
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    parser.add_argument("preview_sha256")
    args = parser.parse_args()
    plan_file = (HERE / "launch.json").read_bytes()
    applied_file = (HERE / "native-paused/APPLIED.json").read_bytes()
    try:
        preview = pinned_capture(args.preview, args.preview_sha256)
        result = assess(json.loads(plan_file), json.loads(applied_file), preview)
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    result["input_sha256"] = {"launch_plan": sha256(plan_file).hexdigest(),
                              "saved_campaigns": sha256(applied_file).hexdigest(),
                              "schedule_preview": args.preview_sha256.lower()}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
