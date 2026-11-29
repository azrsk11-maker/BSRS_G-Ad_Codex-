"""Reconcile the eight off-plan drafts against pinned pre- and post-staging inventories."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from check_ads_settings_readback import pinned_capture, require
import check_native_draft_readback as preflight
from check_uae_activation_scope import timestamp


UNVERIFIED = {
    "title_and_body_verified": False,
    "cms_ownership_verified": False,
    "planning_slot_assignment_verified": False,
    "hosted_rewrites_verified": False,
    "draft_creation_authorized": False,
    "publication_authorized": False,
}


def review(before, before_sha256, after, after_sha256, *, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    readiness = preflight.review(before, before_sha256, now=now)
    require(readiness["status"] == "NATIVE_INVENTORY_RECONCILED",
            "Before inventory holds an off-plan route or alias option")
    after_pages = preflight.verify_inventory(after, now)
    preflight.verify_protected(after_pages, after["options"])
    require(timestamp(after["captured_at_utc"]) > timestamp(before["captured_at_utc"]),
            "After capture must be strictly later than before capture")
    require(before["options"] == after["options"], "Native option readback changed")

    before_pages = {page["id"]: page for page in before["pages"]}
    require(all(after_pages.get(page_id) == page for page_id, page in before_pages.items()),
            "A preexisting native page is missing or its captured fields changed")
    expected_slugs = set(preflight.NEW_SLUGS)
    new_pages = [after_pages[page_id] for page_id in after_pages.keys() - before_pages.keys()]
    by_slug = {page["post_name"]: page for page in new_pages}
    require(len(new_pages) == len(expected_slugs) and by_slug.keys() == expected_slugs,
            "Expected exactly the eight planned new native slugs")
    require(all(page["post_parent"] == 0 and page["page_uri"] == slug
                and page["post_status"] == "draft" and page["page_template"] == ""
                and not page["password_protected"] and page["public_permalink"] is None
                and not page["prior_slugs"] and not page["bsre_service_meta"] and not page["bsre_parent_meta"]
                for slug, page in by_slug.items()),
            "New pages must be exact root drafts with default template and no public permalink or route metadata")

    return {
        "status": "NATIVE_DRAFT_BATCH_RECONCILED",
        "scope": "NATIVE_PAGE_INVENTORY_ONLY",
        "site_origin": preflight.SITE,
        "before_capture_sha256": before_sha256.lower(),
        "after_capture_sha256": after_sha256.lower(),
        "before_captured_at_utc": before["captured_at_utc"],
        "after_captured_at_utc": after["captured_at_utc"],
        "preexisting_native_pages_preserved": len(before_pages),
        "drafts": [{"path": f"/{slug}/", "cms_page_id": by_slug[slug]["id"]}
                   for slug in preflight.NEW_SLUGS],
        **UNVERIFIED,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("before_sha256")
    parser.add_argument("after", type=Path)
    parser.add_argument("after_sha256")
    args = parser.parse_args()
    try:
        before = pinned_capture(args.before, args.before_sha256)
        after = pinned_capture(args.after, args.after_sha256)
        result = review(before, args.before_sha256, after, args.after_sha256)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        result = {"status": "HOLD", "reason": str(error) if type(error) is ValueError
                  else "Native inventory evidence is unavailable", **UNVERIFIED}
    print(json.dumps(result))
    return 3 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
