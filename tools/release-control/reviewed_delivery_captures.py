"""Project scoped Sheet and inbox receipt captures into daily delivery evidence."""

import re

from daily_delivery import DESTINATION_SOURCES, MAX_EVENTS, is_opaque_id
from staff_timing import evidence_instant


SCHEMA = "bsre-reviewed-delivery-captures-v1"
SHEET_FIELDS = {"capture_ref", "row_ref", "observed_at_utc", "values"}
INBOX_FIELDS = {
    "capture_ref", "message_ref", "observed_at_utc", "received_at_utc", "from_address", "to_address",
    "delivered_to", "labels", "authentication_results", "receipt_lines",
}
RECEIPT_PREFIXES = ("Lead ID: ", "Event ID: ", "Accepted UTC: ")
MARKETING = "marketing@blackswanrealestate.ae"
NO_REPLY = re.compile(r"no[-._]?reply@blackswanrealestate\.ae")
DKIM_IDENTITY = re.compile(r"(?<!\S)header\.i=([^\s]*)")
DMARC_DOMAIN = re.compile(r"(?<!\S)header\.from=([^\s]*)")


def require(condition):
    if not condition:
        raise ValueError("REVIEWED_DELIVERY_CAPTURE_INVALID")


def utc(value):
    try:
        return evidence_instant(value)
    except (ValueError, OverflowError):
        raise ValueError("REVIEWED_DELIVERY_CAPTURE_INVALID") from None


def check_receipt(cases, values):
    require(isinstance(values, list) and len(values) == 3)
    lead, event, timestamp = values
    require(is_opaque_id(lead) and lead in cases and is_opaque_id(event))
    case = cases[lead]
    require(case["accepted_event_key"] == event and utc(case["accepted_at_utc"]) == utc(timestamp))
    return lead, event


def authentication_clauses(value):
    """Discard comments and quoted annotations before matching result attributes."""
    require(isinstance(value, str) and len(value) <= 8192)
    visible = []
    depth = 0
    quoted = escaped = False
    for char in value:
        if escaped:
            escaped = False
        elif quoted:
            if char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif depth:
            if char == "\\":
                escaped = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
        elif char == "(":
            visible.append(" ")
            depth = 1
        elif char == '"':
            visible.append('""')
            quoted = True
        else:
            require(char != ")")
            visible.append(char)
    require(not (depth or quoted or escaped))
    issuer, *clauses = (clause.strip().lower() for clause in "".join(visible).split(";"))
    require(issuer == "mx.google.com")
    return clauses


def check_inbox(row):
    sender = row["from_address"]
    require(isinstance(sender, str) and NO_REPLY.fullmatch(sender.lower())
            and all(isinstance(row[key], str) and row[key].lower() == MARKETING
                    for key in ("to_address", "delivered_to")))
    labels = row["labels"]
    require(isinstance(labels, list) and all(isinstance(label, str) for label in labels)
            and "INBOX" in labels and "SPAM" not in labels and "TRASH" not in labels)
    clauses = authentication_clauses(row["authentication_results"])
    require(any(re.match(r"dkim=pass(?:\s|$)", clause)
                and DKIM_IDENTITY.findall(clause) == ["@blackswanrealestate.ae"] for clause in clauses)
            and any(re.match(r"dmarc=pass(?:\s|$)", clause)
                    and DMARC_DOMAIN.findall(clause) == ["blackswanrealestate.ae"] for clause in clauses))
    lines = row["receipt_lines"]
    require(isinstance(lines, list) and len(lines) == len(RECEIPT_PREFIXES)
            and all(isinstance(line, str) and line.startswith(prefix)
                    for line, prefix in zip(lines, RECEIPT_PREFIXES)))
    return [line[len(prefix):] for line, prefix in zip(lines, RECEIPT_PREFIXES)]


def event(row, values, target_ref, destination):
    lead, accepted_event = values
    require(is_opaque_id(row["capture_ref"]) and is_opaque_id(row[target_ref]))
    return {
        "event_id": row["capture_ref"], "case_key": lead, "accepted_event_key": accepted_event,
        "destination": destination, "target_record_ref": row[target_ref],
        "observed_at_utc": row["observed_at_utc"], "source_kind": DESTINATION_SOURCES[destination],
    }


def project_delivery_captures(cases, source):
    """Project only the minimized receipts in the caller's approved source."""
    require(isinstance(source, dict) and source.keys() == {"schema", "sheet_rows", "inbox_messages"}
            and source["schema"] == SCHEMA)
    sheets, inbox = source["sheet_rows"], source["inbox_messages"]
    require(isinstance(sheets, list) and isinstance(inbox, list) and len(sheets) + len(inbox) <= MAX_EVENTS)
    events = []
    for row in sheets:
        require(isinstance(row, dict) and row.keys() == SHEET_FIELDS)
        values = row["values"]
        bind = check_receipt(cases, values)
        require(utc(values[2]) <= utc(row["observed_at_utc"]))
        events.append(event(row, bind, "row_ref", "private_lead_sheet"))
    for row in inbox:
        require(isinstance(row, dict) and row.keys() == INBOX_FIELDS)
        values = check_inbox(row)
        bind = check_receipt(cases, values)
        require(utc(values[2]) <= utc(row["received_at_utc"]) <= utc(row["observed_at_utc"]))
        events.append(event(row, bind, "message_ref", "marketing_inbox"))
    return events
