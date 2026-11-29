"""Review the exact off-plan draft routes against a pinned WordPress page inventory."""

from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from check_ads_settings_readback import pinned_capture, require
from check_uae_activation_scope import timestamp


SCHEMA = "bsre.offplan.native-draft-readback.v1"
SITE = "https://blackswanrealestate.ae"
DUBAI = timezone(timedelta(hours=4))
INDIA_SLUG = "off-plan-dubai-en-in"
COUNTRY_SLUGS = (
    "off-plan-dubai-en-de", "off-plan-dubai-de-de", "off-plan-dubai-en-fr",
    "off-plan-dubai-fr-fr", "off-plan-dubai-en-tw", "off-plan-dubai-zh-hant-tw",
)
REGIONAL_SLUGS = ("off-plan-dubai-ar-ae", "off-plan-dubai-hi-in")
NEW_SLUGS = COUNTRY_SLUGS + REGIONAL_SLUGS
VIEW = {"source": "AUTHENTICATED_WORDPRESS_NATIVE_PAGES", "post_type": "page",
        "post_status": "ALL_INCLUDING_TRASH_AUTO_DRAFT_AND_CUSTOM", "filters": [], "complete": True}
PAGE_FIELDS = {"id", "post_name", "post_parent", "post_status", "page_uri", "page_template",
               "password_protected", "public_permalink", "bsre_service_meta", "bsre_parent_meta", "prior_slugs"}
OPTIONS = {"bsre_parent_draft", "bsre_draft_pages_offplan_id",
           "bsre_offplan_country_page_ids_v1", "bsre_offplan_regional_intake_page_ids_v1"}


def exact_fields(value, expected, message):
    require(isinstance(value, dict) and value.keys() == expected, message)


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def claims_route(page, uri, parent):
    slug = uri.rsplit("/", 1)[-1]
    return (page["page_uri"].casefold() == uri or page["public_permalink"] == f"{SITE}/{uri}/"
            or (page["post_parent"] == parent
                and (page["post_name"].casefold() == slug or any(previous.casefold() == slug for previous in page["prior_slugs"]))))


def verify_inventory(capture, now):
    exact_fields(capture, {"schema", "site_origin", "captured_at_utc", "view", "options", "pages"},
                 "Expected normalized native WordPress readback")
    require(capture["schema"] == SCHEMA and capture["site_origin"] == SITE, "Schema or site differs")
    try:
        observed = timestamp(capture["captured_at_utc"])
    except (TypeError, ValueError):
        raise ValueError("Expected an exact native capture UTC timestamp") from None
    require(observed <= now and observed.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(),
            "Native inventory must be observed on the current Dubai date")
    view, pages = capture["view"], capture["pages"]
    exact_fields(view, VIEW.keys() | {"row_count"}, "Expected a complete all-status native page view")
    require(all(view[key] == value for key, value in VIEW.items()) and view["complete"] is True
            and isinstance(pages, list) and type(view["row_count"]) is int and view["row_count"] == len(pages),
            "Native page view is filtered, incomplete or has an inconsistent row count")
    by_id = {}
    for page in pages:
        exact_fields(page, PAGE_FIELDS, "Unexpected native page fields")
        page_id = page["id"]
        require(type(page_id) is int and page_id > 0 and page_id not in by_id,
                "Invalid or duplicate native page ID")
        require(type(page["post_parent"]) is int and page["post_parent"] >= 0
                and all(isinstance(page[key], str) for key in ("post_name", "post_status", "page_uri", "page_template"))
                and bool(page["post_status"]) and type(page["password_protected"]) is bool
                and (page["public_permalink"] is None or isinstance(page["public_permalink"], str))
                and all(strings(page[key]) for key in ("bsre_service_meta", "bsre_parent_meta", "prior_slugs")),
                "Invalid native page record")
        by_id[page_id] = page
    return by_id


def verify_protected(pages, options, *, india_published=False):
    exact_fields(options, OPTIONS, "Incomplete off-plan runtime option readback")
    require(all(type(options[key]) is int and options[key] == expected for key, expected in
                (("bsre_parent_draft", 26750), ("bsre_draft_pages_offplan_id", 26751))),
            "Canonical hub or off-plan registration differs")
    require(all(isinstance(options[key], dict) for key in
                ("bsre_offplan_country_page_ids_v1", "bsre_offplan_regional_intake_page_ids_v1")),
            "Expected both runtime alias maps")
    hub, canonical, india = (pages.get(key, {}) for key in (26750, 26751, 26865))
    require(hub.get("post_parent") == 0 and hub.get("post_name") == hub.get("page_uri") == "enquire"
            and hub.get("post_status") in ("draft", "publish") and hub.get("password_protected") is False
            and hub.get("bsre_parent_meta") == ["1"], "Protected native enquiry hub differs")
    require(canonical.get("post_parent") == 26750 and canonical.get("post_name") == "off-plan"
            and canonical.get("page_uri") == "enquire/off-plan" and canonical.get("post_status") == "publish"
            and canonical.get("public_permalink") == SITE + "/enquire/off-plan/"
            and canonical.get("password_protected") is False and canonical.get("bsre_service_meta") == ["off-plan"],
            "Protected published canonical page differs")
    require(india.get("post_parent") == 0 and india.get("post_name") == india.get("page_uri") == INDIA_SLUG
            and india.get("post_status") == ("publish" if india_published else "draft")
            and india.get("page_template") == "" and india.get("password_protected") is False
            and (not india_published or india.get("public_permalink") == f"{SITE}/{INDIA_SLUG}/"),
            "Protected India published page differs" if india_published else "Protected India draft differs")
    require(not any((page["id"] != 26750 and claims_route(page, "enquire", 0))
                    or (page["id"] != 26751 and claims_route(page, "enquire/off-plan", 26750))
                    for page in pages.values()), "Another page claims the protected hub or canonical route")


def review(capture, capture_sha256, *, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    pages = verify_inventory(capture, now)
    options = capture["options"]
    verify_protected(pages, options)
    findings = []
    for slug in (*NEW_SLUGS, INDIA_SLUG):
        path = f"/{slug}/"
        protected_id = 26865 if slug == INDIA_SLUG else None
        occupants = sum(page["id"] != protected_id and claims_route(page, slug, 0) for page in pages.values())
        state = "HOLD_ROOT_OCCUPIED" if occupants else (
            "PRESERVE_INDIA_DRAFT" if protected_id else "NO_NATIVE_PAGE_OCCUPANCY_OBSERVED")
        findings.append({"path": path, "state": state, "additional_root_claims": occupants})
    alias_maps_empty = all(not options[key] for key in
                           ("bsre_offplan_country_page_ids_v1", "bsre_offplan_regional_intake_page_ids_v1"))
    clear = alias_maps_empty and not any(row["additional_root_claims"] for row in findings)
    return {
        "status": "NATIVE_INVENTORY_RECONCILED" if clear else "HOLD",
        "site_origin": SITE, "capture_sha256": capture_sha256.lower(), "captured_at_utc": capture["captured_at_utc"],
        "native_pages_reviewed": len(pages), "native_alias_maps_empty": alias_maps_empty,
        "protected_canonical_page_id": 26751, "protected_india_draft_id": 26865, "routes": findings,
        "planning_slot_assignment_verified": False, "draft_creation_authorized": False, "publication_authorized": False,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    try:
        result = review(pinned_capture(args.capture, args.sha256), args.sha256)
    except (OSError, KeyError, TypeError, ValueError) as error:
        result = {"status": "HOLD", "draft_creation_authorized": False, "publication_authorized": False,
                  "reason": str(error) if type(error) is ValueError else "Native inventory evidence is unavailable"}
    print(json.dumps(result))
    return 3 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
