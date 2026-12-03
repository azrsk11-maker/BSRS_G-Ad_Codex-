"""Derive a local review copy of the exact restricted staff portal candidate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile


SOURCE_ROOT = Path(__file__).resolve().parents[3]
ORIGINAL = {
    "Code.gs": "97e93b8dc9fbab0b07645496049f782ba32af3ba21780de5468a9c9b999cc417",
    "Index.html": "a54b79b5c933f2c3fd29dc64dba367c395e64dbfa93f84aebbdc3b2c45a10deb",
    "appsscript.json": "37b9db36054c8c35a00be10d068b8622f98e7f659525a999d05b675867257b8b",
    "journal.headers.tsv": "2e8543f4f0b9b24dec011941f7f164f55217970e15951ac89d69126203a4f09a",
    "assignments.headers.tsv": "4d4710dd60c5e7c5a7e02315bf73ca0f6faa2555a25923b61315f563f033999d",
}


def digest(raw):
    return sha256(raw).hexdigest()


def change(source, before, after):
    if source.count(before) != 1:
        raise ValueError("Expected exactly one reviewed edit location")
    return source.replace(before, after, 1)


def revised_server(source, *, recovery=False):
    newline = "\r\n" if "\r\n" in source else "\n"
    source = change(source, "'staff_notes','corrects_journal_id'];",
                    "'staff_notes','corrects_journal_id','contact_channel'];")
    source = change(
        source, "    keys_(body, ['assignment_id','assignment_version'].concat(JOURNAL_HEADERS_.slice(8)));",
        newline.join((
            "    var proposalFields = JOURNAL_HEADERS_.slice(8);",
            "    if (!body || !Object.prototype.hasOwnProperty.call(body, 'contact_channel')) proposalFields.pop();",
            "    keys_(body, ['assignment_id','assignment_version'].concat(proposalFields));",
        )),
    )
    source = change(source, "return body[k] === null ? '' : body[k];",
                    "return body[k] === null || typeof body[k] === 'undefined' ? '' : body[k];")
    source = change(
        source, "  if (b.entry_type === 'CONTACT_ATTEMPT' || b.entry_type === 'CONTACT_COMPLETED') {",
        newline.join((
            "  var contactEntry = b.entry_type === 'CONTACT_ATTEMPT' || b.entry_type === 'CONTACT_COMPLETED';",
            "  if (Object.prototype.hasOwnProperty.call(b, 'contact_channel')) {",
            "    if (contactEntry) {",
            "      require_(['phone','whatsapp','email'].indexOf(b.contact_channel) !== -1, 'CONTACT_CHANNEL_REQUIRED');",
            "      require_(typeof b.source_evidence_reference === 'string'",
            "               && /^[A-Za-z0-9][A-Za-z0-9:_-]{0,127}$/.test(b.source_evidence_reference), 'CONTACT_EVIDENCE_REQUIRED');",
            "    } else require_(b.contact_channel === null, 'UNEXPECTED_ENTRY_FIELD');",
            "  }",
            "  if (contactEntry) {",
        )),
    )
    if recovery:
        source = change(
            source, "      validateProposal_(body, assignment, rows, sheet);",
            "      require_(!Object.prototype.hasOwnProperty.call(body, 'contact_channel'),"
            " 'CONTACT_RECOVERY_REVIEW_REQUIRED');" + newline
            + "      validateProposal_(body, assignment, rows, sheet);",
        )
    return source


def revised_client(source):
    newline = "\r\n" if "\r\n" in source else "\n"
    source = change(
        source, '      <div id="contactSection">',
        '      <div id="contactSection">' + newline
        + '        <label for="contactChannel">Contact channel</label><select id="contactChannel">'
        + '<option value="">Select a channel</option><option value="phone">Phone</option>'
        + '<option value="whatsapp">WhatsApp</option><option value="email">Email</option></select>',
    )
    source = change(source, "$('contactResult').required=contact;",
                    "$('contactChannel').required=contact;$('contactResult').required=contact;")
    source = change(source, "$('evidence').required=!contact;",
                    "$('evidence').required=true;$('evidence').maxLength=contact?128:150;"
                    r"$('evidence').pattern=contact?'[A-Za-z0-9][A-Za-z0-9:_\\-]{0,127}':'[A-Za-z0-9:_\\-]{1,150}';")
    source = change(source, "Required for qualification, closure and correction.",
                    "Required for every entry.")
    return change(source, "corrects_journal_id:c?nullable('corrects'):null};",
                  "corrects_journal_id:c?nullable('corrects'):null,contact_channel:contact?nullable('contactChannel'):null};")


def build(source, *, recovery=False):
    contents = {}
    for name, expected in ORIGINAL.items():
        with (source / name).open("rb") as stream:
            raw = stream.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024 or digest(raw) != expected:
            raise ValueError("Original portal source identity does not match")
        contents[name] = raw
    contents["Code.gs"] = revised_server(contents["Code.gs"].decode("utf-8"), recovery=recovery).encode("utf-8")
    if not recovery:
        contents["Index.html"] = revised_client(contents["Index.html"].decode("utf-8")).encode("utf-8")
    header = contents["journal.headers.tsv"]
    columns = header.rstrip(b"\r\n")
    contents["journal.headers.tsv"] = columns + b"\tcontact_channel" + header[len(columns):]
    manifest = {
        "scope": "LOCAL_REVIEW_ONLY",
        "original_sha256": ORIGINAL,
        "candidate_sha256": {name: digest(raw) for name, raw in contents.items()},
    }
    if recovery:
        manifest["profile"] = "LEGACY_FORM_ON_EXPANDED_JOURNAL"
    contents["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return contents


def save_new(candidate, output):
    parent = output.parent.resolve()
    output = parent / output.name
    if output.is_relative_to(SOURCE_ROOT):
        raise ValueError("Candidate must stay outside the repository")
    with tempfile.TemporaryDirectory(prefix=".staff-portal-review-", dir=parent) as stage:
        staged = Path(stage)
        for name, raw in candidate.items():
            (staged / name).write_bytes(raw)
        output.mkdir()
        try:
            for name in candidate:
                (staged / name).rename(output / name)
        except OSError:
            for name in candidate:
                (output / name).unlink(missing_ok=True)
            output.rmdir()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--recovery", action="store_true", help="Restore the earlier form on the expanded journal")
    args = parser.parse_args()
    try:
        contents = build(args.source, recovery=args.recovery)
        save_new(contents, args.output)
    except (OSError, RuntimeError, ValueError):
        parser.exit(2, "STAFF_PORTAL_CANDIDATE_NOT_BUILT\n")
    print(digest(contents["manifest.json"]))


if __name__ == "__main__":
    main()
