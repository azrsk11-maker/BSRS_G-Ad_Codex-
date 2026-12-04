"""Capture only the anonymous public HTML for the reviewed off-plan privacy routes."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from assemble_wordpress_review_kit import NOTICE_DRAFT_PINS
from capture_hosted_native_routes import NoRedirect, read
from check_ads_settings_readback import require
from check_current_offplan_release import MAX_DOCUMENT_BYTES, read_pinned
from check_hosted_native_routes import LOCALES, SITE, UAE, VIEW, digest
from localized_privacy_evidence import APPROVED_FIELDS, LOCALIZED_PRIVACY_ROUTES
from release_review_common import WITHDRAWAL_RELEASES
from release_review_hosted import (
    APPROVED_PRIVACY_DISCLOSURES, CANONICAL_PRIVACY_URL, PROTECTED_PAGE_IDS, ROUTE_PRIVACY_FIELDS,
    WITHDRAWAL_PRIVACY_APPROVAL, _check_existing_route_receipt,
)


SCHEMA = "bsre.offplan.anonymous-privacy-readback.v1"
PROVENANCE = "ANONYMOUS_DIRECT_PUBLIC_HTML_GET"


def privacy_release(approval):
    require(isinstance(approval, dict), "Expected the independently pinned privacy review")
    archive = approval.get("forward_archive_sha256")
    match = next((release for release in WITHDRAWAL_RELEASES
                  if release.forward_sha256 == archive), None)
    require(match is not None, "Expected the privacy approval's exact reviewed forward archive digest")
    return match


def reviewed_routes(approval, receipt, latest):
    release = privacy_release(approval)
    require(isinstance(approval, dict)
            and approval.keys() == {"schema", "site_origin", "scope_sha256", "forward_archive_sha256", "routes"}
            and approval["schema"] == WITHDRAWAL_PRIVACY_APPROVAL and approval["site_origin"] == SITE
            and digest(approval["scope_sha256"]) and approval["forward_archive_sha256"] == release.forward_sha256,
            "Expected the independently pinned privacy review for the exact forward archive")
    routes = approval["routes"]
    require(isinstance(routes, dict) and UAE in routes and routes.keys() <= LOCALES.keys(),
            "Privacy review must cover the canonical form and only owned routes")
    public, _, _ = _check_existing_route_receipt(
        receipt, routes, datetime.min.replace(tzinfo=timezone.utc), latest, release,
    )
    notice_ids = set(public.values()) | PROTECTED_PAGE_IDS | {26761}
    notice_urls = {}
    for path, row in routes.items():
        localized = LOCALIZED_PRIVACY_ROUTES.get(path)
        expected_fields = APPROVED_FIELDS if localized else ROUTE_PRIVACY_FIELDS
        require(isinstance(row, dict) and row.keys() == expected_fields
                and type(row["page_id"]) is int and row["page_id"] == public[path] and row["locale"] == LOCALES[path],
                "Privacy review must match the exact hosted form page and language")
        if localized:
            notice_url = f"{SITE}/{localized.slug}/"
            notice_id = row["notice_page_id"]
            require(type(notice_id) is int and notice_id > 0 and notice_id not in notice_ids
                    and row["notice_variant"] == localized.variant
                    and row["notice_block_sha256"] == NOTICE_DRAFT_PINS[localized.locale],
                    "Expected the exact localized privacy review and a distinct native notice page")
            notice_ids.add(notice_id)
        else:
            notice_url = CANONICAL_PRIVACY_URL
            require(row["fragment_locale"] == "en" and digest(row["fragment_sha256"])
                    and type(row["preference_validity_days"]) is int and row["preference_validity_days"] == 180
                    and all(row[field] is True for field in APPROVED_PRIVACY_DISCLOSURES),
                    "Expected the reviewed canonical English privacy notice")
        require(row["privacy_url"] == notice_url, "Privacy review names an unexpected notice URL")
        notice_urls[path] = notice_url
    return notice_urls


def collect(approval, approval_pin, receipt, receipt_pin, opener):
    require(digest(approval_pin) and digest(receipt_pin), "Both independent input digests are required")
    started = datetime.now(timezone.utc)
    reviewed = reviewed_routes(approval, receipt, started)
    remaining_bytes = MAX_DOCUMENT_BYTES

    def capture(url):
        nonlocal remaining_bytes
        status, content_type, body = read(opener, url)
        require(status == 200 and content_type == "text/html" and 0 < len(body) <= remaining_bytes,
                "Expected direct HTTP 200 HTML within the public privacy capture bound")
        remaining_bytes -= len(body)
        return {"final_url": url, "http_status": status, "redirect_count": 0, "body_html": body.decode("utf-8")}

    forms = {path: capture(SITE + path) for path in sorted(reviewed)}
    notices = {url: capture(url) for url in sorted(set(reviewed.values()))}
    finished = datetime.now(timezone.utc)
    require(started <= finished, "Public observation timestamps are out of sequence")
    return {
        "schema": SCHEMA, "provenance": PROVENANCE, "site_origin": SITE, "view": dict(VIEW),
        "scope_sha256": approval["scope_sha256"], "forward_archive_sha256": approval["forward_archive_sha256"],
        "approved_privacy_sha256": approval_pin, "hosted_route_receipt_sha256": receipt_pin,
        "started_at_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "observed_at_utc": finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "form_responses": forms, "notice_responses": notices,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("approved_privacy", type=Path)
    parser.add_argument("approved_privacy_sha256")
    parser.add_argument("hosted_route_receipt", type=Path)
    parser.add_argument("hosted_route_receipt_sha256")
    parser.add_argument("out", type=Path, help="New private JSON packet path")
    args = parser.parse_args()
    try:
        require(not args.out.exists(), "Output already exists")
        approval = read_pinned(args.approved_privacy, args.approved_privacy_sha256)
        receipt = read_pinned(args.hosted_route_receipt, args.hosted_route_receipt_sha256)
        observation = collect(approval, args.approved_privacy_sha256, receipt, args.hosted_route_receipt_sha256,
                              build_opener(ProxyHandler({}), NoRedirect()))
        body = (json.dumps(observation, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        require(len(body) <= MAX_DOCUMENT_BYTES, "Public privacy packet exceeds the document bound")
        with args.out.open("xb") as output:
            output.write(body)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print(json.dumps({"status": "HOLD", "reason": "Pinned public privacy observations could not be collected"}))
        return 3
    print(json.dumps({"status": "ANONYMOUS_PRIVACY_CAPTURED", "form_count": len(observation["form_responses"]),
                      "notice_count": len(observation["notice_responses"]), "sha256": sha256(body).hexdigest()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
