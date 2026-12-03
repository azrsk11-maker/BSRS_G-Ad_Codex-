"""Project an owner-reviewed restricted journal into daily contact evidence."""

import re

from contact_outcomes import CONTACT_CHANNELS, MAX_EVENTS
from release_packet import instant
from staff_timing import evidence_instant


SCHEMA = "bsre-reviewed-staff-contacts-v1"
ROW_FIELDS = {
    "journal_id", "request_id", "request_body_sha256", "assignment_id", "assignment_version",
    "lead_id", "actor_staff_id", "recorded_at_utc", "entry_type", "occurred_at_utc",
    "contact_result", "contact_confirmed", "source_evidence_reference", "corrects_journal_id",
    "contact_channel",
}
DECISION_FIELDS = {"journal_id", "status", "review_evidence_ref"}
JOURNAL_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
SHA256 = re.compile(r"[0-9a-f]{64}")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,127}")
STAFF_REF = re.compile(r"[A-Za-z0-9:_-]{1,150}")
PROPOSAL_TYPES = ("CONTACT_ATTEMPT", "CONTACT_COMPLETED")
CORRECTION = "CORRECTION_PROPOSAL"
ATTEMPT_RESULTS = ("NO_ANSWER", "REACHED", "INVALID_CONTACT", "WRONG_PERSON", "CALLBACK_REQUESTED")
COMPLETION_RESULTS = ("REACHED", "CALLBACK_REQUESTED")


def require(condition):
    if not condition:
        raise ValueError("REVIEWED_STAFF_CONTACTS_INVALID")


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def index_journal(cases, rows, cutoff):
    indexed = {}
    requests = set()
    for row in rows:
        require(isinstance(row, dict) and row.keys() == ROW_FIELDS)
        journal_id = row["journal_id"]
        request_id = row["request_id"]
        require(matches(JOURNAL_UUID, journal_id) and journal_id not in indexed
                and matches(JOURNAL_UUID, request_id) and request_id not in requests
                and matches(SHA256, row["request_body_sha256"])
                and all(matches(STAFF_REF, row[key]) for key in ("assignment_id", "actor_staff_id", "lead_id"))
                and type(row["assignment_version"]) is int and row["assignment_version"] > 0
                and row["entry_type"] in (*PROPOSAL_TYPES, CORRECTION))
        require(row["lead_id"] in cases)
        accepted = evidence_instant(cases[row["lead_id"]]["accepted_at_utc"])
        occurred = evidence_instant(row["occurred_at_utc"])
        recorded = evidence_instant(row["recorded_at_utc"])
        require(accepted <= occurred <= recorded and (cutoff is None or recorded <= cutoff))
        indexed[journal_id] = (row, recorded)
        requests.add(request_id)
    return indexed


def index_decisions(journal, rows):
    decisions = {}
    for row in rows:
        require(isinstance(row, dict) and row.keys() == DECISION_FIELDS)
        journal_id = row["journal_id"]
        require(matches(JOURNAL_UUID, journal_id) and journal_id in journal and journal_id not in decisions
                and matches(REF, row["review_evidence_ref"]))
        status = row["status"]
        correction = journal[journal_id][0]["entry_type"] == CORRECTION
        require(status == "CORRECTION_RESOLVED" if correction else status in ("INCLUDE", "EXCLUDE"))
        decisions[journal_id] = status
    require(decisions.keys() == journal.keys())
    return decisions


def check_correction(row, recorded, journal):
    target_id = row["corrects_journal_id"]
    require(matches(JOURNAL_UUID, target_id) and target_id in journal
            and all(row[key] == "" for key in ("contact_channel", "contact_result", "contact_confirmed"))
            and matches(STAFF_REF, row["source_evidence_reference"]))
    target, target_recorded = journal[target_id]
    require(target["entry_type"] in PROPOSAL_TYPES and target_recorded <= recorded
            and all(row[key] == target[key] for key in ("lead_id", "assignment_id", "actor_staff_id")))


def contact_event(row):
    require(row["contact_channel"] in CONTACT_CHANNELS and matches(REF, row["source_evidence_reference"]))
    if row["entry_type"] == "CONTACT_ATTEMPT":
        require(row["contact_result"] in ATTEMPT_RESULTS and row["contact_confirmed"] == "")
        stage = "human_attempt"
    else:
        require(row["contact_result"] in COMPLETION_RESULTS and row["contact_confirmed"] is True)
        stage = "conversation_verified"
    return {
        "event_id": row["journal_id"], "case_key": row["lead_id"], "stage": stage,
        "channel": row["contact_channel"], "source_kind": "authorized_ledger",
        "source_evidence_ref": row["source_evidence_reference"],
        "occurred_at_utc": row["occurred_at_utc"], "recorded_at_utc": row["recorded_at_utc"],
    }


def project_staff_contacts(cases, source, *, as_of_utc=None):
    """Return contact events from the exact source whose owner review the caller verified."""
    require(isinstance(source, dict) and source.keys() == {"schema", "rows", "decisions"}
            and source["schema"] == SCHEMA)
    rows, decisions = source["rows"], source["decisions"]
    require(isinstance(rows, list) and isinstance(decisions, list)
            and len(rows) == len(decisions) and len(rows) <= MAX_EVENTS)
    cutoff = instant(as_of_utc) if as_of_utc is not None else None
    journal = index_journal(cases, rows, cutoff)
    disposition = index_decisions(journal, decisions)
    events = []
    for journal_id, (row, recorded) in journal.items():
        if row["entry_type"] == CORRECTION:
            check_correction(row, recorded, journal)
            continue
        require(row["corrects_journal_id"] == "")
        if disposition[journal_id] == "INCLUDE":
            events.append(contact_event(row))
    return events
