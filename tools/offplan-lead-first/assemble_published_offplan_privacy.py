"""Reconcile separately pinned native and anonymous privacy readbacks."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from capture_published_offplan_privacy import PROVENANCE, SCHEMA, reviewed_routes
from check_ads_settings_readback import require
from check_current_offplan_release import MAX_DOCUMENT_BYTES, read_pinned
from check_hosted_native_routes import SITE, VIEW, digest
from localized_privacy_evidence import LOCALIZED_PRIVACY_ROUTES
from release_review_common import WITHDRAWAL_REVIEW_RELEASE
from release_review_hosted import WITHDRAWAL_PRIVACY_SCHEMA, _native_readback_time, _published_privacy, _utc


NATIVE_SCHEMA = "bsre.offplan.native-localized-privacy-capture.v1"
NATIVE_FIELDS = {"schema", "site_origin", "scope_sha256", "forward_archive_sha256", "approved_privacy_sha256",
                 "captured_at_utc", "native_notice_readbacks"}
PUBLIC_FIELDS = {"schema", "provenance", "site_origin", "scope_sha256", "forward_archive_sha256", "approved_privacy_sha256",
                 "hosted_route_receipt_sha256", "started_at_utc", "observed_at_utc", "view", "form_responses", "notice_responses"}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def assemble(approval, hosted, public, native, pins, *, now):
    release = WITHDRAWAL_REVIEW_RELEASE
    routes = reviewed_routes(approval, hosted, now)
    localized = {url for path, url in routes.items() if path in LOCALIZED_PRIVACY_ROUTES}
    expected = {"approved_privacy", "hosted_route_receipt", "anonymous_capture"}
    if localized:
        expected.add("native_capture")
    require(isinstance(pins, dict) and pins.keys() == expected and all(digest(pin) for pin in pins.values())
            and len(set(pins.values())) == len(pins) and (native is not None) == bool(localized),
            "Separate native evidence is required exactly when a localized notice is in scope")
    bindings = {"site_origin": SITE, "scope_sha256": approval["scope_sha256"],
                "forward_archive_sha256": release.forward_sha256, "approved_privacy_sha256": pins["approved_privacy"]}
    require(isinstance(public, dict) and public.keys() == PUBLIC_FIELDS and public["schema"] == SCHEMA
            and public["provenance"] == PROVENANCE and public["hosted_route_receipt_sha256"] == pins["hosted_route_receipt"]
            and all(public[key] == value for key, value in bindings.items())
            and public["view"] == VIEW, "Anonymous privacy capture differs from the exact hosted review")
    hosted_at = _native_readback_time(hosted["web_capture_utc"])
    started, observed = _utc(public["started_at_utc"]), _utc(public["observed_at_utc"])
    require(hosted_at <= started <= observed <= now, "Capture must follow the hosted route readback")

    native_notices = {}
    if localized:
        require(isinstance(native, dict) and native.keys() == NATIVE_FIELDS and native["schema"] == NATIVE_SCHEMA
                and all(native[key] == value for key, value in bindings.items())
                and hosted_at <= _utc(native["captured_at_utc"]) <= started,
                "Localized WordPress capture must match the review and precede the public observation")
        native_notices = native["native_notice_readbacks"]

    result = {
        **bindings, "schema": WITHDRAWAL_PRIVACY_SCHEMA,
        "provenance": "AUTHENTICATED_WORDPRESS_AND_PUBLIC_DISCLOSURE_READBACK",
        "observed_at_utc": public["observed_at_utc"], "source_evidence_sha256": sha256(encoded(pins)).hexdigest(),
        "hosted_route_receipt_sha256": pins["hosted_route_receipt"], "view": public["view"],
        "form_responses": public["form_responses"], "notice_responses": public["notice_responses"],
        "native_notice_readbacks": native_notices,
    }
    _published_privacy({"approved_privacy": approval, "published_privacy": result},
                       pins | {"published_privacy": sha256(encoded(result)).hexdigest()},
                       hosted["public_routes"], approval["scope_sha256"], hosted_at, now, release)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("approved_privacy", "hosted_route_receipt", "anonymous_capture"):
        parser.add_argument(name, type=Path)
        parser.add_argument(f"{name}_sha256")
    parser.add_argument("out", type=Path)
    parser.add_argument("--native", nargs=2, metavar=("PATH", "SHA256"))
    args = parser.parse_args()
    try:
        inputs = {key: (getattr(args, key), getattr(args, f"{key}_sha256"))
                  for key in ("approved_privacy", "hosted_route_receipt", "anonymous_capture")}
        if args.native:
            inputs["native_capture"] = (Path(args.native[0]), args.native[1])
        documents = {key: read_pinned(path, pin) for key, (path, pin) in inputs.items()}
        pins = {key: pin for key, (_, pin) in inputs.items()}
        result = assemble(documents["approved_privacy"], documents["hosted_route_receipt"],
                          documents["anonymous_capture"], documents.get("native_capture"), pins,
                          now=datetime.now(timezone.utc))
        body = encoded(result)
        require(len(body) <= MAX_DOCUMENT_BYTES, "Joined privacy packet exceeds the evidence bound")
        with args.out.open("xb") as output:
            output.write(body)
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        print(json.dumps({"status": "HOLD", "reason": "Pinned privacy readbacks did not match the reviewed notice and form"}))
        return 3
    print(json.dumps({"status": "PUBLISHED_PRIVACY_EVIDENCE_MATCHED_FOR_REVIEW", "sha256": sha256(body).hexdigest(),
                      "publication_authorized": False, "ads_activation_authorized": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
