"""Synthetic discovery evidence tests with no network access."""

import unittest

from check_hosted_native_routes import SITE
from release_review_common import FORWARD_SHA256, PHONE_RELEASE, RECOVERY_SHA256, R7_RELEASE
from release_review_discovery import (
    DISCOVERY_DOCUMENT, DISCOVERY_PROVENANCE, DISCOVERY_SCHEMA, DISCOVERY_SURFACES,
    REQUIRED_ACTIVE_SURFACES, verify_discovery_evidence,
)
from test_release_review_hosted import EARLIEST, IN, NOW, UAE, fixture, hosted


def active_surface():
    return {"status": "ACTIVE", "paid_url_matches": 0, "ordinary_control_seen": True, "capture_sha256": "e" * 64}


def discovery_document(pins, ads, hosted, *, observed_at_utc="2026-11-29T19:46:00Z", release=R7_RELEASE):
    return {
        "schema": DISCOVERY_SCHEMA,
        "provenance": DISCOVERY_PROVENANCE,
        "observed_at_utc": observed_at_utc,
        "source_evidence_sha256": "c" * 64,
        "site_origin": SITE,
        "scope_sha256": ads["scope_sha256"],
        "hosted_route_receipt_sha256": pins["hosted_route_receipt"],
        "forward_archive_sha256": release.forward_sha256,
        "routes": {
            path: {
                "page_id": page_id,
                "direct": {"http_status": 200, "final_url": SITE + path, "canonical": SITE + path,
                           "explicit_noindex": True, "response_sha256": "d" * 64},
                "surfaces": {
                    name: (active_surface() if name in REQUIRED_ACTIVE_SURFACES else
                           {"status": "NOT_PRESENT", "capture_sha256": "f" * 64})
                    for name in sorted(DISCOVERY_SURFACES)
                },
            }
            for path, page_id in hosted["public_routes"].items()
        },
    }


class DiscoveryEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.documents, self.pins, self.ads = fixture(UAE, IN)
        self.hosted = hosted(self.documents, self.pins, self.ads)
        self.data = discovery_document(self.pins, self.ads, self.hosted)
        self.documents[DISCOVERY_DOCUMENT] = self.data
        self.pins[DISCOVERY_DOCUMENT] = "9" * 64

    def verify(self, *, not_before=EARLIEST, now=NOW):
        return verify_discovery_evidence(self.documents, self.pins, self.ads, self.hosted,
                                         not_before=not_before, now=now)

    def check_invalid_value(self, row, field, value, expected):
        with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, expected):
            previous = row[field]
            try:
                row[field] = value
                self.verify()
            finally:
                row[field] = previous

    def test_all_published_routes_match_active_and_inventoried_surfaces(self):
        self.data["routes"][IN]["surfaces"]["rest_search"] = active_surface()
        self.assertEqual(self.verify(), {
            "status": "HOSTED_DISCOVERY_MATCHED", "observed_at_utc": self.data["observed_at_utc"],
            "routes_checked": 2, "active_surface_checks": 9, "not_present_surface_checks": 7,
        })

    def test_phone_discovery_matches_only_its_exact_release_pair(self):
        documents, pins, ads = fixture(UAE, IN, release=PHONE_RELEASE)
        public = hosted(documents, pins, ads, release=PHONE_RELEASE)
        data = discovery_document(pins, ads, public, release=PHONE_RELEASE)
        pins[DISCOVERY_DOCUMENT] = "9" * 64
        documents[DISCOVERY_DOCUMENT] = data

        def verify():
            return verify_discovery_evidence(documents, pins, ads, public, not_before=EARLIEST, now=NOW,
                                             release=PHONE_RELEASE)

        self.assertEqual(verify(), {
            "status": "HOSTED_DISCOVERY_MATCHED", "observed_at_utc": data["observed_at_utc"],
            "routes_checked": 2, "active_surface_checks": 8, "not_present_surface_checks": 8,
        })
        for row, key, stale in (
            (data, "forward_archive_sha256", FORWARD_SHA256),
            (public, "forward_archive_sha256", FORWARD_SHA256),
            (public, "recovery_archive_sha256", RECOVERY_SHA256),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Discovery does not match"):
                old = row[key]
                try:
                    row[key] = stale
                    verify()
                finally:
                    row[key] = old

    def test_requires_pinned_observation_and_exact_reviewed_identities(self):
        for field, value in (("schema", "wrong"), ("site_origin", "https://elsewhere.example"),
                             ("scope_sha256", "1" * 64), ("hosted_route_receipt_sha256", "2" * 64),
                             ("forward_archive_sha256", RECOVERY_SHA256)):
            self.check_invalid_value(self.data, field, value, "Discovery does not match")
        self.check_invalid_value(self.ads, "scope_sha256", "b" * 64, "Discovery does not match")
        self.check_invalid_value(self.hosted, "forward_archive_sha256", RECOVERY_SHA256, "Discovery does not match")
        self.check_invalid_value(self.hosted, "status", "HOLD", "Matched hosted evidence")
        self.check_invalid_value(self.data, "provenance", "SYNTHETIC", "Expected authenticated")
        self.check_invalid_value(self.data, "source_evidence_sha256", "invalid", "Expected authenticated")
        for field in ("ads_scope", "hosted_route_receipt"):
            self.check_invalid_value(self.pins, field, "unexpected", "Discovery does not match")
        del self.pins[DISCOVERY_DOCUMENT]
        with self.assertRaisesRegex(ValueError, "Pinned hosted_discovery evidence"):
            self.verify()

    def test_observation_is_within_the_window_and_follows_route_readback(self):
        for value in (self.hosted["route_observed_at_utc"], "2026-11-29T20:00:00Z"):
            self.data["observed_at_utc"] = value
            self.assertEqual(self.verify()["observed_at_utc"], value)
        for value in ("2026-11-29T19:42:59Z", "2026-11-29T20:00:01Z"):
            self.check_invalid_value(self.data, "observed_at_utc", value, "outside the current review window")
        self.data["observed_at_utc"] = "2026-11-29T19:45:59Z"
        with self.assertRaisesRegex(ValueError, "outside the current review window"):
            self.verify(not_before="2026-11-29T19:46:00Z")

    def test_only_exact_published_native_routes_and_ids_are_allowed(self):
        routes = self.data["routes"]
        for changed in ({UAE: routes[UAE]}, {**routes, "/held-route/": routes[IN]}):
            self.check_invalid_value(self.data, "routes", changed, "Unexpected published discovery routes")
        for page_id in (26750, float(routes[UAE]["page_id"]), True):
            self.check_invalid_value(routes[UAE], "page_id", page_id, "exact published native page ID")

    def test_direct_route_preserves_anon_access_canonical_and_noindex(self):
        direct = self.data["routes"][UAE]["direct"]
        for field, value in (("http_status", 404), ("http_status", 200.0), ("final_url", SITE + IN),
                             ("canonical", SITE + "/"), ("explicit_noindex", 1), ("response_sha256", "invalid")):
            self.check_invalid_value(direct, field, value, "Direct access must")

    def test_known_surfaces_must_be_active_and_have_positive_controls(self):
        surfaces = self.data["routes"][UAE]["surfaces"]
        for name in sorted(REQUIRED_ACTIVE_SURFACES):
            self.check_invalid_value(surfaces, name, {"status": "NOT_PRESENT", "capture_sha256": "1" * 64},
                                     f"Unexpected active discovery {name}")
        for field, value in (("paid_url_matches", 1), ("paid_url_matches", False), ("paid_url_matches", 0.0),
                             ("ordinary_control_seen", False), ("ordinary_control_seen", 1),
                             ("status", "UNKNOWN"), ("capture_sha256", "invalid")):
            self.check_invalid_value(surfaces["site_search"], field, value, "Active discovery site_search must")

    def test_inventory_for_nonexistent_surface_must_be_pinned_and_exact(self):
        route = self.data["routes"][IN]
        surface = route["surfaces"]
        self.check_invalid_value(surface["html_sitemap"], "capture_sha256", "invalid", "Expected pinned inventory")
        self.check_invalid_value(surface, "html_sitemap", {**surface["html_sitemap"], "paid_url_matches": 0},
                                 "Unexpected discovery html_sitemap inventory")
        changed = dict(surface)
        del changed["related_content"]
        self.check_invalid_value(route, "surfaces", changed, "Unexpected discovery surfaces")


if __name__ == "__main__":
    unittest.main()
