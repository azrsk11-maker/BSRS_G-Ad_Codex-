"""Use the approved three-column receiver extract and exact TEST decisions."""

from daily_delivery import MAX_CASES, is_opaque_id
from staff_timing import evidence_instant


SCHEMA = "bsre-reviewed-receiver-intake-v1"
HEADERS = ["lead_id", "event_id", "accepted_at_utc"]
DECISION_FIELDS = {"lead_id", "event_id", "status", "review_evidence_ref"}


def require(condition):
    if not condition:
        raise ValueError("REVIEWED_RECEIVER_INTAKE_INVALID")


def project_receiver_intake(source):
    """Return ordinary daily case rows after matching every reviewed receipt."""
    require(isinstance(source, dict) and source.keys() == {"schema", "values", "classifications"}
            and source["schema"] == SCHEMA)
    values, decisions = source["values"], source["classifications"]
    require(isinstance(values, list) and isinstance(decisions, list)
            and len(values) == len(decisions) + 1 and len(decisions) <= MAX_CASES
            and values[0] == HEADERS)

    receipts = {}
    events = set()
    for cells in values[1:]:
        require(isinstance(cells, list) and len(cells) == len(HEADERS))
        lead_id, event_id, accepted_at = cells
        require(is_opaque_id(lead_id) and is_opaque_id(event_id)
                and lead_id not in receipts and event_id not in events)
        try:
            evidence_instant(accepted_at)
        except (ValueError, OverflowError):
            raise ValueError("REVIEWED_RECEIVER_INTAKE_INVALID") from None
        receipts[lead_id] = (event_id, accepted_at)
        events.add(event_id)

    classification = {}
    for row in decisions:
        require(isinstance(row, dict) and row.keys() == DECISION_FIELDS)
        lead_id, event_id, status = row["lead_id"], row["event_id"], row["status"]
        require(is_opaque_id(lead_id) and lead_id in receipts and lead_id not in classification
                and event_id == receipts[lead_id][0] and status in ("GENUINE", "TEST")
                and is_opaque_id(row["review_evidence_ref"]))
        classification[lead_id] = status == "TEST"
    return [
        {"case_key": lead_id, "accepted_event_key": event_id, "accepted_at_utc": accepted_at,
         "is_test": classification[lead_id]}
        for lead_id, (event_id, accepted_at) in receipts.items()
    ]
