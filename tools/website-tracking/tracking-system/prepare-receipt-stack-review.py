"""Compose and verify the exact held receipt recovery overlays and their inverse."""

from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from runpy import run_path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "prepare-regional-receipt-review.py"))
absolute_path, digest, read_pinned, verify, verify_tree = (
    common[key] for key in ("absolute_path", "digest", "read_pinned", "verify", "verify_tree")
)
ARCHIVE_SHA = common["ARCHIVE_SHA"]
RECEIVER_SHA = "6669cb28e5267a49e061427b736cdbdbad87bee6cbb946e99483d9439f61fa38"
ROSTER_SHA = "38f45ecbae2a9b9099b525295de1cd985011c6d676e868c0b4819a1054b009ec"
LAYERS = (
    ("uae", "b492cbfa7c12209222901462cd31d819832229bb6e014e67ea9f8c9b969f52fb", None,
     "BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED"),
    ("regional", "359653f3edc70f29c9e6c933a24ac34b419ce7a702f82d8bedf65e9e89467994", "uae_review_manifest",
     "BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED"),
    ("paid", "492d8b6bc88daa42d0b47c88a824311fc3cedebf6cb96a4b154b1c7cb136b0f2", "regional_review_manifest",
     "BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED"),
    ("india", "7e2a0ca40ea544ce1b50e3274a7d5d1854ac933af918dcd4cf7be287005ac158", "paid_locale_review_manifest",
     "BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED"),
)
RECEIVER = "receiver/Code.gs"
LOOKUP_FLAG = "BSRE_RECEIPT_STATUS_ENABLED"


def valid_member(name):
    path = PurePosixPath(name)
    parts = path.parts
    if (path.as_posix() != name or "\\" in name or ":" in name or ".." in parts
            or len(parts) < 2):
        return False
    if parts[0] == "receiver":
        return name == RECEIVER
    if parts[0] == "wordpress-sidecar":
        return path.suffix == ".php"
    return parts[0] == "wordpress-plugin"


def read_layer(path, pin, predecessor, preceding_pin):
    manifest = json.loads(read_pinned(path / "MANIFEST.json", pin))
    expected_inputs = {"wordpress_archive": ARCHIVE_SHA}
    if predecessor is None:
        expected_inputs["receiver_version_2"] = RECEIVER_SHA
    else:
        expected_inputs[predecessor] = preceding_pin
    if (manifest["input_sha256"] != expected_inputs or manifest["installable"] is not False
            or manifest["deployment_authorized"] is not False):
        raise ValueError(f"Reviewed layer lineage differs at {path.name}")
    listed = manifest["files"]
    verify_tree(path, listed.keys() | {"MANIFEST.json"})
    return {name: read_pinned(path / name, sha) for name, sha in listed.items()}


def compose(base, layers):
    """Verify each immediate inverse and replay all of them to the exact base."""
    if any(not valid_member(member) for member in base):
        raise ValueError("Unsupported base member")
    current = base.copy()
    records = []
    inverses = []
    names = set()
    for layer, files in layers:
        if layer in names:
            raise ValueError(f"Duplicate layer {layer}")
        names.add(layer)
        branches = {"review": {}, "rollback": {}}
        for name, contents in files.items():
            direction, _, member = name.partition("/")
            if direction not in branches or not valid_member(member):
                raise ValueError(f"Unsupported layer member at {layer}: {name}")
            branches[direction][member] = contents
        forward, inverse = branches["review"], branches["rollback"]
        replaced = current.keys() & forward.keys()
        added = forward.keys() - current.keys()
        if not forward or inverse.keys() != replaced:
            raise ValueError(f"Missing, empty or extraneous inverse at {layer}")
        if any(current[member] != contents for member, contents in inverse.items()):
            raise ValueError(f"Inverse does not match the immediate preimage at {layer}")
        if any(current[member] == forward[member] for member in replaced):
            raise ValueError(f"Unchanged replacement at {layer}")
        current.update(forward)
        records.append({"layer": layer, "add": sorted(added), "replace": sorted(replaced)})
        inverses.append((added, inverse))
    restored = current.copy()
    for additions, inverse in reversed(inverses):
        for member in additions:
            del restored[member]
        restored.update(inverse)
    if restored != base:
        raise ValueError("Full inverse differs from the original stock and receiver")
    return current, records


def build(stock_archive, layer_dirs):
    if len(layer_dirs) != len(LAYERS):
        raise ValueError("Exactly four reviewed layers are required")
    stock = read_pinned(absolute_path(stock_archive), ARCHIVE_SHA)
    with ZipFile(BytesIO(stock)) as archive:
        members = [item.filename for item in archive.infolist() if not item.is_dir()]
        prefix = "bsre-enquiries/"
        if len(members) != 62 or len(set(members)) != 62 or any(not name.startswith(prefix) for name in members):
            raise ValueError("Unexpected stock archive roster")
        base = {"wordpress-plugin/" + name.removeprefix(prefix): archive.read(name) for name in members}
    layers = []
    previous_pin = None
    for (name, pin, predecessor, _), directory in zip(LAYERS, layer_dirs, strict=True):
        layers.append((name, read_layer(absolute_path(directory), pin, predecessor, previous_pin)))
        previous_pin = pin
    original_receiver = layers[0][1]["rollback/" + RECEIVER]
    if digest(original_receiver) != RECEIVER_SHA:
        raise ValueError("Receiver rollback differs from saved Version 2")
    base[RECEIVER] = original_receiver
    combined, records = compose(base, layers)
    roster = {name: digest(contents) for name, contents in combined.items()}
    roster_sha = digest(json.dumps(roster, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    if roster_sha != ROSTER_SHA:
        raise ValueError("Combined review layout differs from the independent exact audit")
    added = sorted(combined.keys() - base.keys())
    replaced = sorted(name for name in base if base[name] != combined[name])
    files = {"review/" + name: combined[name] for name in added + replaced}
    files.update({"rollback/" + name: base[name] for name in replaced})
    flattened, _ = compose(base, [("combined", files)])
    if flattened != combined:
        raise ValueError("Flattened review differs from the layer-by-layer layout")
    receipt = {
        "schema": "bsre.offplan.receipt-recovery-stack-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "input_sha256": {
            "wordpress_archive": ARCHIVE_SHA,
            "receiver_version_2": RECEIVER_SHA,
            **{name + "_review_manifest": pin for name, pin, _, _ in LAYERS},
        },
        "combined_roster_sha256": roster_sha,
        "combined_roster": roster,
        "files": {name: digest(contents) for name, contents in files.items()},
        "layer_order": records,
        "review_flags": [flag for _, _, _, flag in LAYERS] + [LOOKUP_FLAG],
        "flag_dependency": {
            "BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED": "BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED",
            LOOKUP_FLAG: "Exact status-capable Marketing receiver review, authorization and hosted acceptance",
        },
        "rollback": {
            "disable_wordpress_lookup_first": LOOKUP_FLAG,
            "disable_mounts_in_reverse_order": [flag for _, _, _, flag in reversed(LAYERS)],
            "restore_wordpress_members": [name for name in replaced if name != RECEIVER],
            "remove_added_wordpress_members": added,
            "restore_receiver_from": "rollback/" + RECEIVER,
            "preserve_state": ["capture rows", "submission and email ledgers", "receiver configuration and secrets",
                               "logically expiring marker buckets"],
        },
    }
    files["MANIFEST.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wordpress_archive", type=Path)
    for name, _, _, _ in LAYERS:
        parser.add_argument(name + "_review", type=Path)
    parser.add_argument("output", type=absolute_path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        files = build(args.wordpress_archive, [getattr(args, name + "_review") for name, _, _, _ in LAYERS])
        if args.verify:
            verify(args.output, files)
        else:
            args.output.mkdir()
            for name, contents in files.items():
                path = args.output / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(contents)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
