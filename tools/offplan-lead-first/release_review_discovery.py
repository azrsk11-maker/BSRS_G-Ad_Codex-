"""Reconcile pinned anonymous evidence for published off-plan discovery and direct access."""

from check_ads_settings_readback import require
from check_hosted_native_routes import SITE, digest
from release_review_common import R7_RELEASE
from release_review_hosted import _bounds, _document, _fields, _observation, _utc


DISCOVERY_DOCUMENT = "hosted_discovery"
DISCOVERY_SCHEMA = "bsre.offplan.hosted-discovery.v1"
DISCOVERY_PROVENANCE = "ANONYMOUS_HOSTED_DISCOVERY_READBACK"
DISCOVERY_FIELDS = {
    "schema", "site_origin", "scope_sha256", "hosted_route_receipt_sha256", "forward_archive_sha256", "routes",
}
REQUIRED_ACTIVE_SURFACES = {"navigation", "site_search", "xml_sitemap", "rss"}
DISCOVERY_SURFACES = REQUIRED_ACTIVE_SURFACES | {"html_sitemap", "public_directory", "related_content", "rest_search"}
DIRECT_FIELDS = {"http_status", "final_url", "canonical", "explicit_noindex", "response_sha256"}
ACTIVE_FIELDS = {"status", "paid_url_matches", "ordinary_control_seen", "capture_sha256"}
NOT_PRESENT_FIELDS = {"status", "capture_sha256"}


def _check_direct(direct, url):
    _fields(direct, DIRECT_FIELDS, "discovery direct response")
    require(type(direct["http_status"]) is int and direct["http_status"] == 200
            and direct["final_url"] == url and direct["canonical"] == url
            and direct["explicit_noindex"] is True and digest(direct["response_sha256"]),
            "Direct access must return the exact public canonical page with explicit noindex")


def _check_surface(row, name):
    if name not in REQUIRED_ACTIVE_SURFACES and isinstance(row, dict) and row.get("status") == "NOT_PRESENT":
        _fields(row, NOT_PRESENT_FIELDS, f"discovery {name} inventory")
        require(digest(row["capture_sha256"]), f"Expected pinned inventory evidence for discovery {name}")
        return False

    _fields(row, ACTIVE_FIELDS, f"active discovery {name}")
    require(row["status"] == "ACTIVE" and type(row["paid_url_matches"]) is int and row["paid_url_matches"] == 0
            and row["ordinary_control_seen"] is True and digest(row["capture_sha256"]),
            f"Active discovery {name} must exclude the paid URL and retain an ordinary control")
    return True


def verify_discovery_evidence(documents, pins, ads, hosted, *, not_before, now, release=R7_RELEASE):
    """Verify the discovery readback against the reviewed Ads scope and every published native route."""
    earliest, latest = _bounds(not_before, now)
    data = _document(documents, pins, DISCOVERY_DOCUMENT)
    require(isinstance(hosted, dict) and hosted.get("status") == "HOSTED_EVIDENCE_MATCHED"
            and isinstance(hosted.get("public_routes"), dict) and bool(hosted["public_routes"]),
            "Matched hosted evidence with published routes is required")
    earliest = max(earliest, _utc(hosted.get("route_observed_at_utc")))
    _observation(data, DISCOVERY_FIELDS, DISCOVERY_PROVENANCE, earliest, latest)
    require(data["schema"] == DISCOVERY_SCHEMA and data["site_origin"] == SITE
            and isinstance(ads, dict) and digest(pins.get("ads_scope"))
            and data["scope_sha256"] == ads.get("scope_sha256") == pins["ads_scope"]
            and digest(pins.get("hosted_route_receipt"))
            and data["hosted_route_receipt_sha256"] == pins["hosted_route_receipt"]
            and data["forward_archive_sha256"] == hosted.get("forward_archive_sha256") == release.forward_sha256
            and hosted.get("recovery_archive_sha256") == release.recovery_sha256,
            "Discovery does not match the reviewed site, Ads scope, hosted route receipt or release archives")

    public = hosted["public_routes"]
    routes = _fields(data["routes"], public.keys(), "published discovery routes")
    active_surfaces = 0
    for path, page_id in public.items():
        row = _fields(routes[path], {"page_id", "direct", "surfaces"}, "published discovery route")
        require(type(row["page_id"]) is int and type(page_id) is int and row["page_id"] == page_id > 0,
                "Discovery must use the exact published native page ID")
        _check_direct(row["direct"], SITE + path)
        surfaces = _fields(row["surfaces"], DISCOVERY_SURFACES, "discovery surfaces")
        active_surfaces += sum(_check_surface(surfaces[name], name) for name in sorted(DISCOVERY_SURFACES))

    return {
        "status": "HOSTED_DISCOVERY_MATCHED",
        "observed_at_utc": data["observed_at_utc"],
        "routes_checked": len(routes),
        "active_surface_checks": active_surfaces,
        "not_present_surface_checks": len(routes) * len(DISCOVERY_SURFACES) - active_surfaces,
    }
