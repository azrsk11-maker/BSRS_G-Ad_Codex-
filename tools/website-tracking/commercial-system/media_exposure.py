"""Offline G050 planning calculation for standard Search budget pools in AED."""

from argparse import ArgumentParser
from collections.abc import Iterable
from hashlib import sha256
import json
from pathlib import Path


ACCOUNT = "573-038-4686"
MARKETS = {"AE", "DE", "FR", "IN", "TW"}
PLAN = "tools/offplan-lead-first/launch.json"
RECEIPT = "tools/offplan-lead-first/native-paused/APPLIED.json"


def _fils(value: int, field: str, *, allow_zero: bool = False) -> int:
    if type(value) is not int or value < (0 if allow_zero else 1):
        raise ValueError(f"{field} must be an integer amount in fils")
    return value


def _comparison(exposure: int | None, ceiling: int | None) -> dict:
    if exposure is None or ceiling is None:
        return {"status": "UNKNOWN", "headroom_fils": None}
    return {
        "status": "WITHIN_CEILING" if exposure <= ceiling else "EXCEEDS_CEILING",
        "headroom_fils": ceiling - exposure,
    }


def standard_search_exposure(
    pools: Iterable[tuple[str, int]],
    expected_average_daily_fils: int,
    *,
    unchanged_full_month: bool,
    approved_monthly_media_fils: int | None = None,
    approved_monthly_cash_risk_fils: int | None = None,
    verified_monthly_cash_exposure_fils: int | None = None,
) -> dict:
    """Project media exposure from one budget per distinct standard Search pool.

    Inputs and media outputs exclude VAT. A separately verified cash exposure,
    including applicable taxes and charges, must refer to the same scope and
    month as its approved cash ceiling. The caller owns those evidence checks.
    """
    expected = _fils(expected_average_daily_fils, "expected_average_daily_fils")
    if type(unchanged_full_month) is not bool:
        raise ValueError("unchanged_full_month must be boolean")
    if approved_monthly_media_fils is not None:
        _fils(approved_monthly_media_fils, "approved_monthly_media_fils", allow_zero=True)
    if approved_monthly_cash_risk_fils is not None:
        _fils(approved_monthly_cash_risk_fils, "approved_monthly_cash_risk_fils", allow_zero=True)
    if verified_monthly_cash_exposure_fils is not None:
        _fils(verified_monthly_cash_exposure_fils, "verified_monthly_cash_exposure_fils", allow_zero=True)

    pool_amounts = {}
    for pool_id, amount in pools:
        if not isinstance(pool_id, str) or not pool_id or pool_id != pool_id.strip():
            raise ValueError("budget pool identifier must be a nonempty, unpadded string")
        if pool_id in pool_amounts:
            raise ValueError("duplicate budget pool")
        pool_amounts[pool_id] = _fils(amount, "pool average daily budget")
    if sum(pool_amounts.values()) != expected:
        raise ValueError("budget pools do not reconcile to the expected average daily budget")

    daily = None
    monthly = None
    if unchanged_full_month:
        daily = expected * 2
        # Round each pool upward to a whole fil for conservative planning.
        monthly = sum((amount * 304 + 9) // 10 for amount in pool_amounts.values())
    return {
        "currency": "AED",
        "media_excludes_vat": True,
        "budget_pool_count": len(pool_amounts),
        "budget_pool_average_daily_fils": dict(sorted(pool_amounts.items())),
        "aggregate_average_daily_fils": expected,
        "scenario_status": "MODELED_STANDARD_FULL_MONTH" if unchanged_full_month else "UNMODELED_BUDGET_HISTORY",
        "modeled_daily_media_fils": daily,
        "modeled_monthly_media_fils": monthly,
        "approved_monthly_media_fils": approved_monthly_media_fils,
        "monthly_media_comparison": _comparison(monthly, approved_monthly_media_fils),
        "verified_monthly_cash_exposure_fils": verified_monthly_cash_exposure_fils,
        "approved_monthly_cash_risk_fils": approved_monthly_cash_risk_fils,
        "monthly_cash_comparison": _comparison(verified_monthly_cash_exposure_fils, approved_monthly_cash_risk_fils),
        "release_authorized_by_calculation": False,
    }


def _distinct_keys(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate saved evidence key")
    return data


def _market_rows(rows, field):
    by_market = {row[field]: row for row in rows}
    if len(rows) != len(by_market) or by_market.keys() != MARKETS:
        raise ValueError("saved evidence must cover the five prepared markets exactly once")
    return by_market


def saved_offplan_exposure(source: Path, *, unchanged_full_month: bool, **finance_evidence) -> dict:
    """Compare the saved planning decision and applied readback before modeling exposure."""
    raw = {name: (source / name).read_bytes() for name in (PLAN, RECEIPT)}
    plan, receipt = (json.loads(raw[name], object_pairs_hook=_distinct_keys) for name in (PLAN, RECEIPT))
    if (plan["schema"] != "bsre-offplan-lead-first-v1"
            or receipt["schema"] != "bsre-live-paused-construction-readback-v1"
            or plan["account_id"] != ACCOUNT or receipt["account_id"] != ACCOUNT
            or plan["intent"] != "OFF_PLAN_BUYERS_ONLY" or plan["budget_excludes_vat"] is not True
            or receipt["activation_spend_committed"] is not False
            or type(receipt["ads_enabled"]) is not int or receipt["ads_enabled"] != 0):
        raise ValueError("expected the saved paused Real Estate off-plan evidence")
    planned = _market_rows(plan["markets"], "country_code")
    recorded = _market_rows(receipt["campaigns"], "country")
    if len({row["id"] for row in recorded.values()}) != len(MARKETS):
        raise ValueError("duplicate recorded campaign ID")
    pools = []
    for country, row in planned.items():
        saved = recorded[country]
        average = _fils(row["daily_average_budget_aed"], "planned daily average in whole AED")
        observed = _fils(saved["average_daily_budget_AED"], "saved daily average in whole AED")
        if (row["campaign_name"] != saved["name"] or average != observed or saved["status"] != "Paused"
                or row["networks"] != ["GOOGLE_SEARCH"]
                or (row["campaign_id"] is not None and row["campaign_id"] != saved["id"])):
            raise ValueError("saved campaign and budget differ from the planned Search scope")
        pools.append((country, average * 100))
    expected = _fils(plan["aggregate_average_daily_budget_aed"], "aggregate daily average in whole AED")
    observed = _fils(receipt["aggregate_offplan_average_daily_budget_AED"], "saved aggregate in whole AED")
    if expected != observed:
        raise ValueError("saved aggregate average differs from the plan")
    report = standard_search_exposure(pools, expected * 100,
                                     unchanged_full_month=unchanged_full_month, **finance_evidence)
    report.update(scope="SAVED_PREPARED_OFFPLAN_FIVE_POOLS", account_id=ACCOUNT,
                  saved_receipt_date=receipt["date"], live_budget_readback_verified=False,
                  source_evidence_sha256={name: sha256(data).hexdigest() for name, data in raw.items()})
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--unchanged-full-month", action="store_true",
                        help="Model a full calendar month with unchanged standard Search budgets.")
    parser.add_argument("--approved-monthly-media-fils", type=int)
    parser.add_argument("--approved-monthly-cash-risk-fils", type=int)
    parser.add_argument("--verified-monthly-cash-exposure-fils", type=int)
    args = parser.parse_args()
    try:
        report = saved_offplan_exposure(**vars(args))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Media exposure input held ({type(error).__name__}).\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
