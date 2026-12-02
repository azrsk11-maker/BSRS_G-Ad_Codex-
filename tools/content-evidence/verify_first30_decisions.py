"""Check returned private review decisions against the exact first-30 packet."""

from argparse import ArgumentParser
from collections import Counter
import csv
from datetime import date
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from join_first30_review import MAX_ARTIFACT_BYTES, pinned, require, unique_object


PACKET_SCHEMA = "bsre.first30.private-review-packet.v1"
FIELDS = (
    "page_id", "route", "exact_body_sha256", "factual_decision", "factual_reviewer", "fact_reviewed_at_dubai",
    "evidence_references_and_dates", "correction_or_hold_reason", "update_owner", "refresh_trigger",
    "private_insertion_decision", "insertion_decision_by", "insertion_decided_at_dubai",
)
FACT_DETAILS = ("factual_reviewer", "fact_reviewed_at_dubai", "evidence_references_and_dates",
                "update_owner", "refresh_trigger")
INSERTION_DETAILS = ("insertion_decision_by", "insertion_decided_at_dubai")
IDENTITY = re.compile(r"BSRE-PAGE-[A-Z]+-[0-9]{3}")
ROUTE = re.compile(r"/(?:[a-z0-9]+(?:-[a-z0-9]+)*/)+")


def read_member(archive, name):
    info = archive.getinfo(name)
    require(not info.is_dir() and info.file_size <= MAX_ARTIFACT_BYTES
            and not info.flag_bits & 1 and info.compress_type in (ZIP_STORED, ZIP_DEFLATED),
            "INVALID_PACKET_MEMBER")
    return archive.read(info)


def packet_variants(packet, packet_sha256):
    raw = pinned(packet, packet_sha256)
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and len(names) <= 40, "INVALID_PACKET_INVENTORY")
        inventory = json.loads(read_member(archive, "INVENTORY.json"), object_pairs_hook=unique_object)
        require(isinstance(inventory, dict) and inventory["schema"] == PACKET_SCHEMA
                and inventory["publication_authorized"] is False,
                "INVALID_PACKET_SCOPE")
        variants, held = inventory["variants"], inventory["holds"]
        require(isinstance(variants, dict) and isinstance(held, dict) and variants
                and len(variants) + len(held) == 30 and variants.keys().isdisjoint(held),
                "INVALID_PACKET_PAGE_SCOPE")
        members = inventory["members"]
        require(isinstance(members, dict) and set(names) == set(members) | {"INVENTORY.json"}
                and "INVENTORY.json" not in members,
                "INVALID_PACKET_MEMBERS")
        require(sum(archive.getinfo(name).file_size for name in names) <= 2 * MAX_ARTIFACT_BYTES,
                "PACKET_UNCOMPRESSED_SIZE_LIMIT")
        for page_id, binding in variants.items():
            path = f"drafts/{page_id}.contact-review.wordpress.html"
            require(isinstance(binding, dict) and IDENTITY.fullmatch(page_id)
                    and binding.keys() == {"path", "route", "sha256"}
                    and ROUTE.fullmatch(binding["route"]) and binding["path"] == path
                    and members[path] == binding["sha256"], "INVALID_PACKET_DRAFT_BINDING")
        require(len({binding["route"] for binding in variants.values()}) == len(variants),
                "DUPLICATE_PACKET_ROUTE")
        for name, expected in members.items():
            require(sha256(read_member(archive, name)).hexdigest() == expected, "PACKET_MEMBER_HASH_CHANGED")
    return variants


def dubai_date(value):
    day = date.fromisoformat(value)
    require(day.isoformat() == value, "INVALID_DUBAI_DATE")
    return day


def decision(row, outcome, fields, date_field, cutoff, *, requires_reason=False):
    value = row[outcome].strip().upper()
    if not value:
        return "PENDING"
    require(value in ("APPROVE", "CORRECT", "HOLD"), "INVALID_DECISION_VALUE")
    stamp = row[date_field].strip()
    require(not stamp or dubai_date(stamp) <= cutoff, "DECISION_AFTER_CUTOFF")
    if not all(row[field].strip() for field in fields):
        return "INCOMPLETE"
    if requires_reason and value in ("CORRECT", "HOLD") and not row["correction_or_hold_reason"].strip():
        return "INCOMPLETE"
    return value


def review_decisions(packet, packet_sha256, decisions, decisions_sha256, as_of_dubai_date):
    cutoff = dubai_date(as_of_dubai_date)
    variants = packet_variants(Path(packet), packet_sha256)
    raw = pinned(Path(decisions), decisions_sha256)
    reader = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(tuple(reader.fieldnames or ()) == FIELDS, "INVALID_DECISION_HEADER")
    states = dict.fromkeys(variants, ("PENDING", "PENDING"))
    seen = set()
    for row in reader:
        require(row.keys() == set(FIELDS) and all(value is not None for value in row.values()),
                "INVALID_DECISION_ROW")
        page_id = row["page_id"]
        require(page_id in variants and page_id not in seen, "UNKNOWN_OR_REPEATED_PAGE")
        target = variants[page_id]
        require(row["route"] == target["route"] and row["exact_body_sha256"] == target["sha256"],
                "DECISION_SCOPE_OR_DRAFT_CHANGED")
        seen.add(page_id)
        states[page_id] = (
            decision(row, "factual_decision", FACT_DETAILS, "fact_reviewed_at_dubai", cutoff, requires_reason=True),
            decision(row, "private_insertion_decision", INSERTION_DETAILS, "insertion_decided_at_dubai", cutoff),
        )
    counts = Counter(states.values())
    return {
        "schema": "bsre.first30.private-review-intake.v1",
        "review_packet_sha256": packet_sha256, "decision_sheet_sha256": decisions_sha256,
        "as_of_dubai_date": as_of_dubai_date,
        "expected_rows": len(variants), "provided_rows": len(seen),
        "rows_with_both_approve_entries": counts[("APPROVE", "APPROVE")],
        "page_states": {key: {"factual": values[0], "private_insertion": values[1]}
                        for key, values in states.items()},
        "reviewer_identity_verified": False, "cms_import_authorized": False,
        "publication_authorized": False, "ads_changes_authorized": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("packet_sha256")
    parser.add_argument("decisions", type=Path)
    parser.add_argument("decisions_sha256")
    parser.add_argument("--as-of-dubai-date", required=True)
    args = parser.parse_args()
    try:
        result = review_decisions(args.packet, args.packet_sha256, args.decisions, args.decisions_sha256,
                                  args.as_of_dubai_date)
    except (OSError, ValueError, KeyError, TypeError, csv.Error, BadZipFile):
        parser.exit(2, "Review intake held. Check the packet, decision bytes and recorded scope.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
