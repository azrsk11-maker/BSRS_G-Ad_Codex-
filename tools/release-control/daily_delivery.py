"""Reconcile verified delivery projections against the accepted case ledger."""

from collections.abc import Mapping
import re

from release_packet import instant
from staff_timing import evidence_instant


DESTINATION_SOURCES = {
    "private_lead_sheet": "authenticated_sheet_row",
    "marketing_inbox": "authenticated_mailbox_message",
}
DELIVERY_FIELDS = (
    "event_id", "case_key", "accepted_event_key", "destination",
    "target_record_ref", "observed_at_utc", "source_kind",
)
DELIVERY_FIELD_SET = frozenset(DELIVERY_FIELDS)
OPAQUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,127}", re.ASCII)
MAX_CASES = 10_000
MAX_EVENTS = 40_000


def require(condition, code):
    if not condition:
        raise ValueError(code)


def is_opaque_id(value):
    return isinstance(value, str) and OPAQUE_ID.fullmatch(value) is not None


def delivery_time(value, *, evidence=False):
    try:
        return (evidence_instant if evidence else instant)(value)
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
        accepted_at = delivery_time(case.get("accepted_at_utc"), evidence=True)
        require(accepted_at <= cutoff, "DAILY_DELIVERY_CASE_AFTER_CUTOFF")
        accepted_keys.add(accepted_key)
        indexed[key] = (accepted_key, accepted_at, case["is_test"])
    return indexed


def summarize_delivery(cases, events, as_of_utc):
    """Return only non-TEST counts; source completeness and approval belong to the caller."""
    cutoff = delivery_time(as_of_utc)
    indexed_cases = accepted_cases(cases, cutoff)
    require(isinstance(events, list) and len(events) <= MAX_EVENTS,
            "DAILY_DELIVERY_EVENT_COUNT_INVALID")

    seen_events = {}
    target_owners = {}
    deliveries = {}
    for event in events:
        require(isinstance(event, dict) and event.keys() == DELIVERY_FIELD_SET,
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
        require(accepted_at <= delivery_time(event["observed_at_utc"], evidence=True) <= cutoff,
                "DAILY_DELIVERY_TIME_OUTSIDE_CASE")

        row = tuple(event[field] for field in DELIVERY_FIELDS)
        if event_id in seen_events:
            require(seen_events[event_id] == row, "DAILY_DELIVERY_EVENT_ID_CONFLICT")
            continue
        seen_events[event_id] = row
        target = (destination, target_ref)
        if target in target_owners:
            require(target_owners[target] == case_key, "DAILY_DELIVERY_TARGET_CASE_CONFLICT")
            continue
        target_owners[target] = case_key
        binding = (case_key, destination)
        deliveries[binding] = deliveries.get(binding, 0) + 1

    destinations = {
        name: {"missing_cases": 0, "single_match_cases": 0, "duplicate_cases": 0}
        for name in DESTINATION_SOURCES
    }
    genuine_cases = both_complete = 0
    for case_key, (_, _, is_test) in indexed_cases.items():
        if is_test:
            continue
        genuine_cases += 1
        single_matches = 0
        for destination, counts in destinations.items():
            count = deliveries.get((case_key, destination), 0)
            if count == 1:
                counts["single_match_cases"] += 1
                single_matches += 1
            elif count == 0:
                counts["missing_cases"] += 1
            else:
                counts["duplicate_cases"] += 1
        both_complete += single_matches == len(destinations)
    return {
        "accepted_cases": genuine_cases,
        "both_complete_cases": both_complete,
        "delivery_exception_cases": genuine_cases - both_complete,
        "destinations": destinations,
    }
