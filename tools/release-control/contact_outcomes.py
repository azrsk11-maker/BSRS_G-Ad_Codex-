"""Summarize separately reviewed private contact projections for operations reporting.

The caller establishes intake identity, source completeness, review and freshness.
Only callers building a private handover request pending case identities.
"""

from collections.abc import Mapping
import re

from release_packet import instant
from staff_timing import evidence_instant, staffed_millisecond_clock, summarize


CASE_FIELDS = {"case_key", "accepted_event_key", "accepted_at_utc", "is_test"}
EVENT_FIELDS = (
    "event_id", "case_key", "stage", "channel", "source_kind", "source_evidence_ref",
    "occurred_at_utc", "recorded_at_utc",
)
EVENT_FIELD_SET = set(EVENT_FIELDS)
CONTACT_CHANNELS = ("phone", "whatsapp", "email")
STAGE_EVIDENCE = {
    "human_attempt": (CONTACT_CHANNELS, ("authorized_ledger",)),
    "conversation_verified": (CONTACT_CHANNELS, ("authorized_ledger", "contact_provider")),
    "phone_click": (("phone",), ("browser_diagnostic",)),
    "whatsapp_click": (("whatsapp",), ("browser_diagnostic",)),
    "automated_ack": (("email", "whatsapp", "web"), ("system_ack",)),
}
DIAGNOSTIC_CLICKS = {"phone_click", "whatsapp_click"}
REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MAX_CASES = 10_000
MAX_EVENTS = 50_000


def _reference(value):
    return isinstance(value, str) and REFERENCE.fullmatch(value) is not None


def _utc(value, *, evidence=False):
    try:
        return (evidence_instant if evidence else instant)(value)
    except (ValueError, OverflowError):
        raise ValueError("CONTACT_UTC_SECONDS_REQUIRED") from None


def _reviewed_cases(cases, cutoff):
    if not isinstance(cases, Mapping) or len(cases) > MAX_CASES:
        raise ValueError("CONTACT_CASES_INVALID")
    reviewed = {}
    for key, row in cases.items():
        if (not _reference(key) or not isinstance(row, dict) or set(row) != CASE_FIELDS
                or row["case_key"] != key or not _reference(row["accepted_event_key"])
                or type(row["is_test"]) is not bool):
            raise ValueError("CONTACT_CASE_INVALID")
        accepted_at = row["accepted_at_utc"]
        accepted = _utc(accepted_at, evidence=True)
        if accepted > cutoff:
            raise ValueError("CONTACT_CASE_CLOCK_CONFLICT")
        reviewed[key] = (accepted_at, accepted, row["is_test"])
    return reviewed


def _measure_attempts(cases, attempts, as_of_utc):
    projected = [
        {"case_key": key, "accepted_at_utc": accepted_at,
         "first_attempt_at_utc": attempts[key][1] if key in attempts else None}
        for key, (accepted_at, _, is_test) in cases.items() if not is_test
    ]
    if not projected:
        return {
            "peak_first_contact_sample_count": 0,
            "peak_first_contact_max_seconds": None,
            "missing_first_attempt_count": 0,
            "late_first_attempt_count": 0,
            "within_target_for_supplied_sample": None,
        }
    try:
        return summarize({"as_of_utc": as_of_utc, "cases": projected})
    except (ValueError, OverflowError):
        raise ValueError("CONTACT_TIMING_INVALID") from None


def summarize_contact_events(cases, events, as_of_utc, *, occurred_in=None, pending_at=None):
    """Return staffed first-attempt timing and distinct verified contact cases.

    Cases are keyed by opaque case key. Events are a bounded list of dictionaries
    with the eight fields in EVENT_FIELDS, including opaque event and occurrence
    evidence IDs. Event and acceptance timestamps may include three UTC
    fractional digits. The reviewed cutoff stays in whole UTC seconds. Stage,
    channel and evidence source must match STAGE_EVIDENCE. Reviewed browser
    clicks may precede acceptance. The other events must follow acceptance,
    and all recording must occur between occurrence and the reviewed cutoff.
    When supplied, occurred_in additionally bounds occurrences to [start, end).
    Exact retries are folded. Changed events or reused occurrence evidence
    under another event ID raise ValueError using fixed, non-identifying codes.
    A verified conversation never supplies a missing first human attempt.
    The private pending list uses the supplied point before or at the evidence
    cutoff and counts only attempts strictly before that point.
    """
    cutoff = _utc(as_of_utc)
    reviewed = _reviewed_cases(cases, cutoff)
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        raise ValueError("CONTACT_EVENTS_INVALID")

    seen = {}
    evidence = set()
    attempts = {}
    contacts = {channel: set() for channel in CONTACT_CHANNELS}
    for row in events:
        if not isinstance(row, dict) or set(row) != EVENT_FIELD_SET:
            raise ValueError("CONTACT_EVENT_FIELDS_INVALID")
        event = tuple(row[field] for field in EVENT_FIELDS)
        event_id, key, stage, channel, source, evidence_ref, occurred_at, recorded_at = event
        if not all(_reference(value) for value in (event_id, key, stage, channel, source, evidence_ref)):
            raise ValueError("CONTACT_EVENT_FIELDS_INVALID")
        if key not in reviewed:
            raise ValueError("CONTACT_CASE_LINK_REQUIRED")
        if event_id in seen:
            if seen[event_id] != event:
                raise ValueError("CONTACT_EVENT_ID_CONFLICT")
            continue
        stage_evidence = STAGE_EVIDENCE.get(stage)
        if not stage_evidence or channel not in stage_evidence[0] or source not in stage_evidence[1]:
            raise ValueError("CONTACT_STAGE_EVIDENCE_INVALID")
        occurrence = (source, evidence_ref)
        if occurrence in evidence:
            raise ValueError("CONTACT_EVIDENCE_REFERENCE_REUSED")
        _, accepted, is_test = reviewed[key]
        occurred = _utc(occurred_at, evidence=True)
        recorded = _utc(recorded_at, evidence=True)
        if not occurred <= recorded <= cutoff or (stage not in DIAGNOSTIC_CLICKS and occurred < accepted):
            raise ValueError("CONTACT_EVENT_CLOCK_CONFLICT")
        if occurred_in is not None and not occurred_in[0] <= occurred < occurred_in[1]:
            raise ValueError("CONTACT_EVENT_OUTSIDE_WINDOW")
        seen[event_id] = event
        evidence.add(occurrence)
        if is_test:
            continue
        if stage == "human_attempt":
            if key not in attempts or occurred < attempts[key][0]:
                attempts[key] = (occurred, occurred_at)
        elif stage == "conversation_verified":
            contacts[channel].add(key)

    summary = {
        "eligible_case_count": sum(not is_test for _, _, is_test in reviewed.values()),
        "first_attempt_timing": _measure_attempts(reviewed, attempts, as_of_utc),
        "verified_contact_case_count": len(set().union(*contacts.values())),
        "verified_contact_cases_by_channel": {channel: len(keys) for channel, keys in contacts.items()},
    }
    if pending_at is not None:
        if pending_at > cutoff:
            raise ValueError("CONTACT_HANDOVER_AFTER_CUTOFF")
        clock = staffed_millisecond_clock(pending_at)
        summary["pending_for_handover"] = [
            (accepted, key, clock - staffed_millisecond_clock(accepted))
            for key, (_, accepted, is_test) in reviewed.items()
            if not is_test and accepted < pending_at
            and (key not in attempts or attempts[key][0] >= pending_at)
        ]
    return summary
