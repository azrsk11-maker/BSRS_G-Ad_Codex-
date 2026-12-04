"""Build the review-only shared receipt retry fix on a pinned off-plan archive."""

import argparse
from copy import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import stat
from zipfile import ZipFile


STOCK_SHA256 = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
RELOAD_SHA256 = "e2f514942a6f32d5d3bb9990f975aee003897cff5907886c5415c0031e0d4016"
PREFIX = "bsre-enquiries/"
PINS = {
    "bsre-enquiries.php": "0692722c8039f233284bea74c5ea76bf86c4ea2ea4eb1eb08bcc24f209f96b1f",
    "includes/consent.php": "dd882c372f76241d3d6dda7f9346e197f4f621e3421aff41c89881db426903af",
}
RELOAD_PINS = {
    "bsre-enquiries.php": "642bfec20f283595af8eb3d8f1d4454f6952625bbb5b8e463dd93229d27d282f",
    "includes/consent.php": "30cdb683b856236a0672e6820e6984edfd88024c02bc492ed27fb3a4482bae0b",
}


def digest(raw):
    return sha256(raw).hexdigest()


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("SHARED_RECEIPT_RETRY_ANCHOR_CHANGED")
    return source.replace(before, after, 1)


def shared_receive(source):
    return replace_once(
        source,
        b"    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null, $request->get_header('x-bsre-consent-decision'));\n"
        b"    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');\n"
        b"    return relay_accepted_enquiry($raw, $capture);\n",
        b"    $retry = consent_request_is_retry($request);\n"
        b"    $capture = consent_stage_submission($raw, $retry, null, $request->get_header('x-bsre-consent-decision'));\n"
        b"    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');\n"
        b"    return relay_accepted_enquiry($raw, $capture, $retry);\n",
    )


def reload_shared_receive(source):
    return replace_once(
        source,
        b"    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null,\n"
        b"        $request->get_header('x-bsre-consent-decision'), null, $admission);\n"
        b"    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');\n"
        b"    if (archive_admission_enabled() && !$capture['recorded']) return reply(503, 'ADMISSION_UNCONFIRMED', true);\n"
        b"    return relay_accepted_enquiry($raw, $capture, false, null, $admission);\n",
        b"    $retry = consent_request_is_retry($request);\n"
        b"    $capture = consent_stage_submission($raw, $retry, null,\n"
        b"        $request->get_header('x-bsre-consent-decision'), null, $admission);\n"
        b"    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');\n"
        b"    if (archive_admission_enabled() && !$capture['recorded']) return reply(503, 'ADMISSION_UNCONFIRMED', true);\n"
        b"    return relay_accepted_enquiry($raw, $capture, $retry, null, $admission);\n",
    )


def first_durable_link(source):
    return replace_once(
        source,
        b"        $row = $store->link($handle['row']['request_id'], $handle['row']['fingerprint'], $receipt['lead_id'], $receipt['event_id']);\n"
        b"        if ($intake_only) return consent_denied_snapshot();\n",
        b"        $row = $store->link($handle['row']['request_id'], $handle['row']['fingerprint'], $receipt['lead_id'], $receipt['event_id']);\n"
        b"        if ($intake_only || ($row['was_already_accepted'] ?? null) !== false) return consent_denied_snapshot();\n",
    )


def build(raw):
    archive_sha = digest(raw)
    if archive_sha == STOCK_SHA256:
        count, pins, edit_receive = 62, PINS, shared_receive
        schema = "bsre-private-shared-receipt-retry-review-v1"
    elif archive_sha == RELOAD_SHA256:
        count, pins, edit_receive = 66, RELOAD_PINS, reload_shared_receive
        schema = "bsre-private-reload-shared-receipt-retry-review-v1"
    else:
        raise ValueError("SHARED_RECEIPT_RETRY_ARCHIVE_CHANGED")
    forward = BytesIO()
    before, after = {}, {}
    editors = {"bsre-enquiries.php": edit_receive, "includes/consent.php": first_durable_link}
    with ZipFile(BytesIO(raw)) as original, ZipFile(forward, "w") as output:
        entries = original.infolist()
        if len(entries) != count or len({entry.filename for entry in entries}) != count:
            raise ValueError("SHARED_RECEIPT_RETRY_ROSTER_CHANGED")
        output.comment = original.comment
        for entry in entries:
            name = entry.filename
            if (not name.startswith(PREFIX) or "\\" in name or entry.is_dir()
                or ".." in PurePosixPath(name).parts or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("SHARED_RECEIPT_RETRY_MEMBER_UNSAFE")
            member = name.removeprefix(PREFIX)
            contents = original.read(entry)
            before[member] = digest(contents)
            if member in editors:
                if before[member] != pins[member]:
                    raise ValueError("SHARED_RECEIPT_RETRY_MEMBER_CHANGED")
                contents = editors[member](contents)
            after[member] = digest(contents)
            output.writestr(copy(entry), contents)

    changed = {name: {"before": before[name], "after": after[name]} for name in before if before[name] != after[name]}
    if changed.keys() != pins.keys():
        raise ValueError("SHARED_RECEIPT_RETRY_UNEXPECTED_CHANGE")
    forward_bytes = forward.getvalue()
    manifest = {
        "schema": schema,
        "deployment_authorized": False,
        "installable": False,
        "forward_sha256": digest(forward_bytes),
        "rollback_sha256": archive_sha,
        "forward_members": after,
        "changed_or_added": changed,
    }
    return {
        "forward.private.zip": forward_bytes,
        "rollback.private.zip": raw,
        "MANIFEST.json": (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    outputs = build(args.archive.read_bytes())
    if args.verify:
        if {path.name for path in args.output.iterdir()} != outputs.keys():
            raise ValueError("SHARED_RECEIPT_RETRY_OUTPUT_ROSTER_CHANGED")
        for name, raw in outputs.items():
            if (args.output / name).read_bytes() != raw:
                raise ValueError("SHARED_RECEIPT_RETRY_OUTPUT_CHANGED")
    else:
        args.output.mkdir()
        for name, raw in outputs.items():
            with (args.output / name).open("xb") as file:
                file.write(raw)
    print(json.dumps({name: digest(raw) for name, raw in outputs.items()}))


if __name__ == "__main__":
    main()
