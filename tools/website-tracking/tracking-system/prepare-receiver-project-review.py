"""Build and check held two-file Apps Script receiver source snapshots."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re
from runpy import run_path


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "prepare-regional-receipt-review.py"))
absolute_path, digest, read_pinned, verify, verify_tree = (
    common[key] for key in ("absolute_path", "digest", "read_pinned", "verify", "verify_tree")
)
V2_INVENTORY_SHA = "d89870c2d492c8757ce8ba988721deb7e7a314844b2c3592a107cd811d6eb28e"
RETAINED_INVENTORY_SHA = "ea091eb6b87f1a1271df0a3078ff9aeab9cd65feed3ec6dea61afc7694d3ed9b"
NARROW_REVIEW_SHA = "dfe3a71aa49954ac77dc7b64a7a3d5a8c12de036496c7685be77a93492587f12"
PROJECT_REVIEW_SHA = "332bc9a26b8a197592355eb0a8c6187287e39173bd1e35ca5a8bbf6083d9ab82"
V2_CODE_SHA = "58aeb44f30f350db61840363a2bb1df8cb1e1034be7d1d7cd205564a12a8f3e3"
V2_MANIFEST_SHA = "9e7f8f528ce875f4b937689e2cc299ab45b440684cad1512fd5a27384c4bb418"
RETAINED_CODE_SHA = "6669cb28e5267a49e061427b736cdbdbad87bee6cbb946e99483d9439f61fa38"
RETAINED_MANIFEST_SHA = "892471ceb03ef76fc3e546d7b44cf909045ba8f0ac589535465952dd5bd2b68f"
STATUS_CODE_SHA = "27a0aac2b0af3c65c52748b89f9573c85d6dd457736424cf1142733e83a91b50"
SELECTIVE_CODE_SHA = "6308d5a7c050de5c54695bfaaeeaff6a5e5f09e890ac60e7d037fadbf0ff5b02"
FILES = {("Code", "SERVER_JS"): "Code.gs", ("appsscript", "JSON"): "appsscript.json"}
VARIANTS = ("saved-version-2", "status-capable", "selective-read")
MAX_CONTENT_EXPORT_BYTES = 512_000


def build(immutable_readback, retained_readback, narrow_review):
    immutable, retained, narrow = map(absolute_path, (immutable_readback, retained_readback, narrow_review))
    inventory = json.loads(read_pinned(immutable / "deployed-version-2-source.json", V2_INVENTORY_SHA))
    saved_inventory = json.loads(read_pinned(retained / "version2-capture.json", RETAINED_INVENTORY_SHA))
    expected_names = set(FILES.values())
    if (inventory["version"] != 2 or inventory["provider_writes"] != 0 or set(inventory["inventory"]) != expected_names
            or saved_inventory["versionHeading"] != "Version 2" or set(saved_inventory["files"]) != expected_names):
        raise ValueError("Unexpected saved Version 2 project inventory")
    code = read_pinned(immutable / "deployed-version-2-Code.gs", V2_CODE_SHA)
    app_manifest = read_pinned(immutable / "deployed-version-2-appsscript.json", V2_MANIFEST_SHA)
    recorded = {row["name"]: (row["sha256"], row["bytes"]) for row in inventory["source_files"]}
    if recorded != {"Code.gs": (V2_CODE_SHA, len(code)), "appsscript.json": (V2_MANIFEST_SHA, len(app_manifest))}:
        raise ValueError("Version 2 source differs from its inventory")
    retained_code = read_pinned(retained / "Code-v2.gs", RETAINED_CODE_SHA)
    retained_manifest = read_pinned(retained / "appsscript-v2.json", RETAINED_MANIFEST_SHA)
    if (retained_code.replace(b"\r\n", b"\n") != code or retained_manifest.replace(b"\r\n", b"\n") != app_manifest
            or saved_inventory["sha256"] != RETAINED_CODE_SHA or saved_inventory["bytes"] != len(retained_code)):
        raise ValueError("Saved and immutable Version 2 source did not match after recorded newline conversion")

    receiver_review = json.loads(read_pinned(narrow / "MANIFEST.json", NARROW_REVIEW_SHA))
    review_code = {"review/receiver/Code.gs": SELECTIVE_CODE_SHA, "rollback/receiver/Code.gs": STATUS_CODE_SHA}
    if receiver_review["files"] != review_code or receiver_review["deployment_authorized"] is not False:
        raise ValueError("Unexpected held receiver review state")
    verify_tree(narrow, review_code.keys() | {"MANIFEST.json"})
    selective, status = (read_pinned(narrow / name, pin) for name, pin in review_code.items())
    sources = dict(zip(VARIANTS, (code, status, selective), strict=True))
    files = {path: content for variant, source in sources.items() for path, content in (
        (variant + "/Code.gs", source), (variant + "/appsscript.json", app_manifest)
    )}
    review = {
        "schema": "bsre.offplan.receiver-project-source-review.v1",
        "installable": False,
        "deployment_authorized": False,
        "input_sha256": {
            "immutable_v2_source_inventory": V2_INVENTORY_SHA,
            "retained_v2_source_inventory": RETAINED_INVENTORY_SHA,
            "narrow_receiver_review_manifest": NARROW_REVIEW_SHA,
        },
        "files": {name: digest(contents) for name, contents in files.items()},
        "variants": list(VARIANTS),
        "restore": {"immediate": "status-capable", "original": "saved-version-2"},
        "preserve": ["editable HEAD", "deployment settings", "triggers", "script properties", "receipts and outbox"],
    }
    files["MANIFEST.json"] = (json.dumps(review, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if digest(files["MANIFEST.json"]) != PROJECT_REVIEW_SHA:
        raise ValueError("Project snapshots differ from the reviewed bundle")
    return files


def check_content(content, expected_files, project_sha):
    """Compare the returned source. A file match does not verify an active deployment."""
    if (not isinstance(content, dict) or not isinstance(project_sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", project_sha)):
        raise ValueError("Expected project content and a pinned project identity digest")
    identity = content.get("scriptId")
    if not isinstance(identity, str) or not identity or digest(identity.encode("utf-8")) != project_sha:
        raise ValueError("Project identity differs from the supplied pin")
    files = content.get("files")
    if not isinstance(files, list) or len(files) != len(FILES):
        raise ValueError("Project content must have the exact two-file roster")
    if set(expected_files) != set(FILES.values()):
        raise ValueError("Invalid comparison roster")
    observed = {}
    for item in files:
        if (not isinstance(item, dict) or not isinstance(item.get("name"), str)
                or not isinstance(item.get("type"), str)):
            raise ValueError("Invalid project file identity")
        name = FILES.get((item["name"], item["type"]))
        if not name or name in observed or not isinstance(item.get("source"), str):
            raise ValueError("Unexpected file, type, duplicate or missing source")
        raw = item["source"].encode("utf-8")
        expected = expected_files[name]
        if raw == expected:
            observed[name] = "EXACT_BYTES"
        elif name == "Code.gs" and raw == expected.replace(b"\r\n", b"\n"):
            observed[name] = "REVIEWED_LF_BYTES"
        else:
            raise ValueError(f"Source differs for {name}")
    return {"matched": True, "match": observed}


def check_export(bundle, variant, export, project_sha):
    bundle = absolute_path(bundle)
    manifest = json.loads(read_pinned(bundle / "MANIFEST.json", PROJECT_REVIEW_SHA))
    names = {phase + "/" + name for phase in VARIANTS for name in FILES.values()}
    if (manifest.get("schema") != "bsre.offplan.receiver-project-source-review.v1"
            or manifest.get("deployment_authorized") is not False or set(manifest["files"]) != names):
        raise ValueError("Unexpected review bundle roster")
    verify_tree(bundle, names | {"MANIFEST.json"})
    files = {name: read_pinned(bundle / name, manifest["files"][name]) for name in names}
    with export.open("rb") as stream:
        contents = stream.read(MAX_CONTENT_EXPORT_BYTES + 1)
    if len(contents) > MAX_CONTENT_EXPORT_BYTES:
        raise ValueError("Project export exceeds comparison limit")
    expected = {name: files[variant + "/" + name] for name in FILES.values()}
    result = check_content(json.loads(contents), expected, project_sha)
    return {**result, "variant": variant, "deployment_verified": False, "deployment_authorized": False}


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    assemble = commands.add_parser("build")
    assemble.add_argument("immutable_readback", type=Path)
    assemble.add_argument("retained_readback", type=Path)
    assemble.add_argument("narrow_review", type=Path)
    assemble.add_argument("output", type=absolute_path)
    assemble.add_argument("--verify", action="store_true")
    compare = commands.add_parser("check-content")
    compare.add_argument("bundle", type=Path)
    compare.add_argument("variant", choices=VARIANTS)
    compare.add_argument("export", type=Path)
    compare.add_argument("project_id_sha256")
    args = parser.parse_args()
    try:
        if args.command == "check-content":
            result = check_export(args.bundle, args.variant, args.export, args.project_id_sha256)
        else:
            files = build(args.immutable_readback, args.retained_readback, args.narrow_review)
            if args.verify:
                verify(args.output, files)
            else:
                args.output.mkdir()
                for name, raw in files.items():
                    target = args.output / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as stream:
                        stream.write(raw)
            result = {"review_files": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
