"""Join and replay exact private first-30 WordPress paragraph proposals."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter


INDEX_SCHEMA = "bsre.private.first30-review-index.v1"
MANIFEST_SCHEMA = "bsre.private.first30.factual-review-proposals.v1"
HOLD = "PROPOSED_ONLY_AWAITING_DATED_FACTUAL_REVIEW"
MAX_ARTIFACT_BYTES = 4 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(path, digest):
    require(re.fullmatch("[a-f0-9]{64}", digest) is not None, "INVALID_DIGEST")
    with path.open("rb") as source:
        raw = source.read(MAX_ARTIFACT_BYTES + 1)
    require(len(raw) <= MAX_ARTIFACT_BYTES and sha256(raw).hexdigest() == digest,
            "ARTIFACT_DIGEST_OR_SIZE_MISMATCH")
    return raw


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def read_json(path, digest):
    return json.loads(pinned(path, digest), object_pairs_hook=unique_object)


def scoped_file(root, relative):
    path = Path(relative)
    require(not path.is_absolute() and not path.drive, "ABSOLUTE_REVIEW_PATH")
    resolved = (root / path).resolve()
    require(resolved.is_relative_to(root) and resolved.is_file(), "REVIEW_FILE_OUTSIDE_SCOPE_OR_MISSING")
    return resolved


def page_binding(page):
    return {
        "route": page["route"],
        "original_body_sha256": page["body_for_review"]["sha256"],
        "unchanged_original_metadata_sha256": page["metadata"]["sha256"],
    }


def require_binding(page, candidate):
    require(all(candidate[key] == value for key, value in page_binding(page).items()),
            "CANDIDATE_SELECTION_MISMATCH")


def index_proposal(root, selection_root, index, page, record, relative, manifest_path):
    require_binding(page, record)
    require(all(record.get(gate) is False for gate in (
        "factual_review_recorded", "insertion_approved", "publication_approved",
    )) and all(page.get(gate) is False for gate in (
        "publish_ready", "cms_import_or_publication_approved",
    )), "PROPOSAL_SCOPE_EXCEEDED")
    original = pinned(scoped_file(selection_root, page["body_for_review"]["path"]),
                      record["original_body_sha256"])
    pinned(scoped_file(selection_root, page["metadata"]["path"]),
           record["unchanged_original_metadata_sha256"])
    candidate_path = scoped_file(manifest_path.parent, record["candidate"])
    candidate = pinned(candidate_path, record["candidate_sha256"])
    old, new = (record[key].encode("utf-8") for key in ("original_paragraph", "proposed_paragraph"))
    require(old != new and all(part.startswith(b"<p") and part.endswith(b"</p>") for part in (old, new))
            and original.count(old) == 1 and candidate.count(new) == 1
            and original.replace(old, new, 1) == candidate, "EXPECTED_ONE_EXACT_PARAGRAPH_REPLACEMENT")
    index["subjects"][page["page_id"]] = {
        **page_binding(page), "candidate": candidate_path.relative_to(root).as_posix(),
        "candidate_sha256": record["candidate_sha256"], "review_manifest": relative,
    }


def join(root, selection_root, selection, base, manifests):
    """Accept paths relative to their named private roots and independent SHA-256 pins."""
    root, selection_root = Path(root).resolve(), Path(selection_root).resolve()
    selection_rel, selection_pin = selection
    selection_rows = read_json(scoped_file(selection_root, selection_rel), selection_pin)["pages"]
    pages = {row["page_id"]: row for row in selection_rows}
    require(len(pages) == len(selection_rows) == 30, "EXPECTED_30_UNIQUE_SELECTED_PAGES")
    base_rel, base_pin = base
    index = read_json(scoped_file(root, base_rel), base_pin)
    require(index["schema"] == INDEX_SCHEMA and index["scope"] == HOLD
            and index["selection_sha256"] == selection_pin and index["draft_writes_performed"] is False
            and index["publication_authorized"] is False, "PRIOR_INDEX_SCOPE_MISMATCH")
    for relative, pin in index["manifest_sha256"].items():
        pinned(scoped_file(root, relative), pin)
    for page_id, record in index["subjects"].items():
        require_binding(pages[page_id], record)
        require(record["review_manifest"] in index["manifest_sha256"], "RETAINED_MANIFEST_MISSING")
        pinned(scoped_file(root, record["candidate"]), record["candidate_sha256"])

    for relative, pin in manifests:
        path = scoped_file(root, relative)
        require(path.relative_to(root).as_posix() == relative
                and relative not in index["manifest_sha256"], "DUPLICATE_OR_NONCANONICAL_MANIFEST")
        manifest = read_json(path, pin)
        require(manifest["schema"] == MANIFEST_SCHEMA and manifest["selection_sha256"] == selection_pin
                and manifest["selected_drafts_changed"] is False and manifest["subjects"],
                "NEW_MANIFEST_SCOPE_MISMATCH")
        for page_id, record in manifest["subjects"].items():
            require(page_id not in index["subjects"], "DUPLICATE_REVIEW_SUBJECT")
            index_proposal(root, selection_root, index, pages[page_id], record, relative, path)
        index["manifest_sha256"][relative] = pin
    return index


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--review-root", type=Path, required=True)
    parser.add_argument("--selection-root", type=Path, required=True)
    parser.add_argument("--selection", nargs=2, required=True, metavar=("PATH", "SHA256"))
    parser.add_argument("--base", nargs=2, required=True, metavar=("PATH", "SHA256"))
    parser.add_argument("--manifest", nargs=2, action="append", required=True, metavar=("PATH", "SHA256"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    started = perf_counter()
    try:
        index = join(args.review_root, args.selection_root, args.selection, args.base, args.manifest)
        raw = (json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        digest = sha256(raw).hexdigest()
        if args.verify:
            pinned(args.output, digest)
        else:
            with args.output.open("xb") as stream:
                stream.write(raw)
    except (KeyError, ValueError, OSError, TypeError) as error:
        parser.exit(2, f"Review index held ({type(error).__name__}). Check the supplied artifact bindings.\n")
    print(json.dumps({"subjects": len(index["subjects"]), "manifests": len(index["manifest_sha256"]),
                      "sha256": digest, "elapsed_seconds": round(perf_counter() - started, 3)}))


if __name__ == "__main__":
    main()
