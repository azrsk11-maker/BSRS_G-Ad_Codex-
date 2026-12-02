"""Reconcile verified delivery projections against the accepted case ledger."""

from collections.abc import Mapping
import re

from release_packet import instant


DESTINATION_SOURCES = {
    "private_lead_sheet": "authenticated_sheet_row",
    "marketing_inbox": "authenticated_mailbox_message",
}
DELIVERY_FIELDS = (
    "event_id", "case_key", "accepted_event_key", "destination",
    "target_record_ref", "observed_at_utc", "source_kind",
)
DELIVERY_FIELD_SET = frozenset(DELIVERY_FIELDS)
TIMED_DELIVERY_FIELDS = (*DELIVERY_FIELDS, "delivered_at_utc")
TIMED_DELIVERY_FIELD_SET = frozenset(TIMED_DELIVERY_FIELDS)
OPAQUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,127}", re.ASCII)
MAX_CASES = 10_000
MAX_EVENTS = 40_000


def require(condition, code):
    if not condition:
        raise ValueError(code)


def is_opaque_id(value):
    return isinstance(value, str) and OPAQUE_ID.fullmatch(value) is not None


def delivery_time(value):
    try:
        return instant(value)
    except ValueError:
        raise ValueError("DAILY_DELIVERY_TIME_INVALID") from None


def accepted_cases(cases, cutoff):
    require(isinstance(cases, Mapping) and len(cases) <= MAX_CASES,
            "DAILY_DELIVERY_CASE_COUNT_INVALID")
    indexed = {}
    accepted_keys = set()
    for key, case in cases.items():
        require(isinstance(case, Mapping) and is_opaque_id(key) and case.get("case_key") == key
                and is_opaque_id(case.get("accepted_event_key")) and type(case.get("is_test")) is bool,
                "DAILY_DELIVERY_CASE_INVALID")
        accepted_key = case["accepted_event_key"]
        require(accepted_key not in accepted_keys, "DAILY_DELIVERY_ACCEPTED_ID_CONFLICT")
        accepted_at = delivery_time(case.get("accepted_at_utc"))
        require(accepted_at <= cutoff, "DAILY_DELIVERY_CASE_AFTER_CUTOFF")
        accepted_keys.add(accepted_key)
        indexed[key] = (accepted_key, accepted_at, case["is_test"])
    return indexed


def latency_summary(samples, matched):
    ordered = sorted(samples)
    length = len(ordered)
    return {
        "measured_cases": length,
        "matched_cases_without_time": matched - length,
        "p50_seconds": ordered[(length * 50 + 99) // 100 - 1] if ordered else None,
        "p95_seconds": ordered[(length * 95 + 99) // 100 - 1] if ordered else None,
        "max_seconds": ordered[-1] if ordered else None,
    }


def summarize_delivery(cases, events, as_of_utc, *, include_timing=False):
    """Return only non-TEST counts; source completeness and approval belong to the caller."""
    cutoff = delivery_time(as_of_utc)
    indexed_cases = accepted_cases(cases, cutoff)
    require(isinstance(events, list) and len(events) <= MAX_EVENTS,
            "DAILY_DELIVERY_EVENT_COUNT_INVALID")

    seen_events = {}
    target_owners = {}
    deliveries = {}
    for event in events:
        require(isinstance(event, dict) and (event.keys() == DELIVERY_FIELD_SET
                or (include_timing and event.keys() == TIMED_DELIVERY_FIELD_SET)),
                "DAILY_DELIVERY_EVENT_FIELDS_INVALID")
        event_id = event["event_id"]
        case_key = event["case_key"]
        accepted_key = event["accepted_event_key"]
        target_ref = event["target_record_ref"]
        require(all(is_opaque_id(value) for value in (event_id, case_key, accepted_key, target_ref)),
                "DAILY_DELIVERY_EVENT_ID_INVALID")
        destination = event["destination"]
        require(isinstance(destination, str) and destination in DESTINATION_SOURCES
                and event["source_kind"] == DESTINATION_SOURCES[destination],
                "DAILY_DELIVERY_SOURCE_INVALID")
        require(case_key in indexed_cases, "DAILY_DELIVERY_CASE_UNKNOWN")
        expected_key, accepted_at, _ = indexed_cases[case_key]
        require(accepted_key == expected_key, "DAILY_DELIVERY_ACCEPTED_ID_MISMATCH")
        observed = delivery_time(event["observed_at_utc"])
        require(accepted_at <= observed <= cutoff, "DAILY_DELIVERY_TIME_OUTSIDE_CASE")
        delivered = None
        fields = DELIVERY_FIELDS
        if "delivered_at_utc" in event:
            delivered = delivery_time(event["delivered_at_utc"])
            require(accepted_at <= delivered <= observed, "DAILY_DELIVERY_TIMESTAMP_OUTSIDE_OBSERVATION")
            fields = TIMED_DELIVERY_FIELDS

        row = tuple(event[field] for field in fields)
        if event_id in seen_events:
            require(seen_events[event_id] == row, "DAILY_DELIVERY_EVENT_ID_CONFLICT")
            continue
        seen_events[event_id] = row
        target = (destination, target_ref)
        require(target_owners.setdefault(target, case_key) == case_key, "DAILY_DELIVERY_TARGET_CASE_CONFLICT")
        records = deliveries.setdefault((case_key, destination), {})
        if target_ref in records:
            prior_observed, prior_delivered = records[target_ref]
            require(delivered is None or prior_delivered is None or delivered == prior_delivered,
                    "DAILY_DELIVERY_TARGET_TIMESTAMP_CONFLICT")
            observed = min(observed, prior_observed)
            delivered = delivered if delivered is not None else prior_delivered
            require(delivered is None or delivered <= observed, "DAILY_DELIVERY_TIMESTAMP_OUTSIDE_OBSERVATION")
        records[target_ref] = (observed, delivered)

    destinations = {
        name: {"missing_cases": 0, "single_match_cases": 0, "duplicate_cases": 0}
        for name in DESTINATION_SOURCES
    }
    delays = {name: [] for name in destinations}
    oldest_missing = dict.fromkeys(destinations)
    both_delays = []
    genuine_cases = both_complete = 0
    for case_key, (_, accepted_at, is_test) in indexed_cases.items():
        if is_test:
            continue
        genuine_cases += 1
        single_matches = 0
        case_delays = []
        for destination, counts in destinations.items():
            records = deliveries.get((case_key, destination), {})
            count = len(records)
            if count == 1:
                counts["single_match_cases"] += 1
                single_matches += 1
                _, delivered = next(iter(records.values()))
                if delivered is not None:
                    delay = int((delivered - accepted_at).total_seconds())
                    delays[destination].append(delay)
                    case_delays.append(delay)
            elif count == 0:
                counts["missing_cases"] += 1
                if include_timing:
                    age = int((cutoff - accepted_at).total_seconds())
                    prior = oldest_missing[destination]
                    oldest_missing[destination] = age if prior is None else max(prior, age)
            else:
                counts["duplicate_cases"] += 1
        both_complete += single_matches == len(destinations)
        if len(case_delays) == len(destinations):
            both_delays.append(max(case_delays))
    result = {
        "accepted_cases": genuine_cases,
        "both_complete_cases": both_complete,
        "delivery_exception_cases": genuine_cases - both_complete,
        "destinations": destinations,
    }
    if include_timing:
        result["delivery_timing"] = {
            "destinations": {
                name: {**latency_summary(delays[name], counts["single_match_cases"]),
                       "oldest_missing_record_age_seconds": oldest_missing[name]}
                for name, counts in destinations.items()
            },
            "both_destinations": latency_summary(both_delays, both_complete),
        }
    return result
