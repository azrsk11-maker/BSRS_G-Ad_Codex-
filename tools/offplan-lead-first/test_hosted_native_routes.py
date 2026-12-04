from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

import check_hosted_native_routes as check
import check_native_draft_batch as batch
from normalize_hosted_offplan_markup import inspect_markup
from test_native_draft_batch import COUNTRY_PATHS, COUNTRY_SCOPE, SCOPE_PIN, capture
from test_native_draft_readback import NOW, page
from test_normalize_hosted_offplan_markup import NATIVE_FORM, PHONE_INPUT, PHONE_PATTERN


DE = "/off-plan-dubai-en-de/"
AR = "/off-plan-dubai-ar-ae/"
HI = "/off-plan-dubai-hi-in/"
VERSION = "0.2.26"
ARCHIVE = "a" * 64
ASSET_HASHES = {"lead.js": "b" * 64, "assets.css": "c" * 64}
ASSET_URLS = {check.SITE + check.ASSETS + path + "?ver=" + VERSION: value
              for path, value in ASSET_HASHES.items()}
JOINED_ASSET_HASHES = ASSET_HASHES | {"wordpress.js": "e" * 64, "de-DE/lead.js": "f" * 64}


def joined_asset_urls(path, *, german_recovery=True):
    base = check.SITE + check.ASSETS
    version = check.JOINED_RETRY_RELEASE.forward_version
    scripts = ["wordpress.js", "lead.js"]
    if check.LOCALES[path] == "de-DE":
        scripts[1] = "de-DE/lead.js"
    urls = {f"{base}assets.css?ver={version}": JOINED_ASSET_HASHES["assets.css"]}
    for script in scripts:
        suffix = "-recovery-1" if script == "de-DE/lead.js" and german_recovery else ""
        urls[f"{base}{script}?ver={version}-admission-1{suffix}"] = JOINED_ASSET_HASHES[script]
    return urls


def observation(path, selected):
    base = "/wp-json/bsre/v1"
    if path not in (check.UAE, check.INDIA):
        base += "/offplan-country/" + path.strip("/")
    url = check.SITE + path
    return {"http_status": 200 if selected else 404, "final_url": url, "redirect_count": 0,
            "body_sha256": "d" * 64, "canonical_urls": [url] if selected else [],
            "language": check.LOCALES[path] if selected else "en",
            "form_count": int(selected), "enabled_form_count": int(selected),
            "context_path": base + "/context" if selected else None,
            "lead_path": base + "/lead" if selected else None,
            "asset_urls": sorted(ASSET_URLS) if selected else [],
            "asset_sha256_by_url": ASSET_URLS.copy() if selected else {}}


class HostedRouteTests(TestCase):
    def setUp(self):
        self.existing = [
            page(26750, "enquire", "publish", bsre_parent_meta=["1"]),
            page(26751, "off-plan", "publish", post_parent=26750, page_uri="enquire/off-plan",
                 public_permalink=check.SITE + check.UAE, bsre_service_meta=["off-plan"]),
            page(26865, check.INDIA.strip("/"), "draft"),
        ]
        self.drafts = [page(i, slug, "draft") for i, slug in enumerate(check.native.NEW_SLUGS, 32000)]
        self.staged = batch.review(capture("2026-11-28 20:03:00 UTC", self.existing), "1" * 64,
                                   capture("2026-11-28 20:05:00 UTC", self.existing + self.drafts), "2" * 64,
                                   now=NOW)
        self.selected = {check.UAE, check.INDIA, DE, AR}
        self.inventory = capture("2026-11-28 20:10:00 UTC", deepcopy(self.existing + self.drafts))
        for row in self.inventory["pages"]:
            path = f"/{row['post_name']}/"
            if path in self.selected - {check.UAE}:
                row.update(post_status="publish", public_permalink=check.SITE + path)
                for option, paths in check.OPTION_ROUTES.items():
                    if path in paths:
                        self.inventory["options"][option][path] = row["id"]
        self.capture = {"schema": check.CAPTURE_SCHEMA, "site_origin": check.SITE,
                        "captured_at_utc": "2026-11-28 20:11:00 UTC", "view": dict(check.VIEW),
                        "routes": {path: observation(path, path in self.selected) for path in check.LOCALES}}
        self.review = {"schema": check.REVIEW_SCHEMA, "site_origin": check.SITE, "forward_archive_sha256": ARCHIVE,
                       "public_routes": {path: sorted(ASSET_URLS) for path in self.selected}}

    def verify(self, **scope):
        return check.verify(self.inventory, self.staged, self.capture, self.review, VERSION, ASSET_HASHES,
                            ARCHIVE, now=NOW, **scope)

    def apply_country_scope(self):
        drafts = [row for row in self.drafts if f"/{row['post_name']}/" in COUNTRY_PATHS]
        scope = {"draft_scope": COUNTRY_SCOPE, "draft_scope_sha256": SCOPE_PIN}
        self.staged = batch.review(capture("2026-11-28 20:03:00 UTC", self.existing), "1" * 64,
                                   capture("2026-11-28 20:05:00 UTC", self.existing + drafts), "2" * 64,
                                   now=NOW, **scope)
        deferred = {AR.strip("/"), HI.strip("/")}
        self.inventory["pages"] = [row for row in self.inventory["pages"] if row["post_name"] not in deferred]
        self.inventory["view"]["row_count"] = len(self.inventory["pages"])
        self.inventory["options"]["bsre_offplan_regional_intake_page_ids_v1"].clear()
        for row in self.inventory["pages"]:
            path = f"/{row['post_name']}/"
            if path in COUNTRY_PATHS:
                row.update(post_status="publish", public_permalink=check.SITE + path)
                self.inventory["options"]["bsre_offplan_country_page_ids_v1"][path] = row["id"]
        self.selected = {check.UAE, check.INDIA, *COUNTRY_PATHS}
        self.review["public_routes"] = {path: sorted(ASSET_URLS) for path in self.selected}
        self.capture["routes"] = {path: observation(path, path in self.selected) for path in check.LOCALES}
        return scope

    def test_reconciles_only_exact_public_ids_and_leaves_other_gates_false(self):
        receipt = self.verify()
        self.assertEqual(receipt["status"], "HOSTED_ROUTE_IDENTITY_RECONCILED")
        self.assertEqual(receipt["public_routes"], {check.UAE: 26751, check.INDIA: 26865, DE: 32000, AR: 32006})
        self.assertEqual(set(receipt["held_routes"]), check.LOCALES.keys() - self.selected)
        for flag in check.OTHER_GATES:
            self.assertIs(receipt[flag], False)
        self.assertNotIn("phone_pattern_verified", receipt)

    def test_reconciles_six_staged_country_routes_with_both_other_aliases_held(self):
        scope = self.apply_country_scope()
        receipt = self.verify(**scope)
        self.assertEqual(receipt["public_routes"], {check.UAE: 26751, check.INDIA: 26865,
                                                    **dict(zip(COUNTRY_PATHS, range(32000, 32006)))})
        self.assertEqual(receipt["held_routes"], [AR, HI])
        for flag in check.OTHER_GATES:
            self.assertIs(receipt[flag], False)

    def test_scoped_hosted_readback_requires_the_same_review_and_receipt(self):
        historical = self.staged
        scope = self.apply_country_scope()
        scoped = self.staged
        with self.assertRaisesRegex(ValueError, "requires its pinned draft scope"):
            self.verify()
        with self.assertRaisesRegex(ValueError, "does not match the pinned draft scope"):
            self.verify(**(scope | {"draft_scope_sha256": "d" * 64}))
        with self.assertRaisesRegex(ValueError, "scope schema, site or hash"):
            self.verify(**(scope | {"draft_scope": COUNTRY_SCOPE | {"site_origin": "https://other.example"}}))
        for rows in (scoped["drafts"][:-1], scoped["drafts"][:-1] + historical["drafts"][-1:], historical["drafts"]):
            self.staged = scoped | {"drafts": rows}
            with self.assertRaisesRegex(ValueError, "paths or IDs differ"):
                self.verify(**scope)
        self.staged = scoped | {"site_origin": "https://other.example"}
        with self.assertRaisesRegex(ValueError, "pinned, earlier draft batch"):
            self.verify(**scope)
        self.staged = scoped | {"publication_authorized": True}
        with self.assertRaisesRegex(ValueError, "does not match the pinned draft scope"):
            self.verify(**scope)
        self.staged = historical
        with self.assertRaisesRegex(ValueError, "scoped draft batch receipt"):
            self.verify(**scope)
        self.staged = None
        with self.assertRaisesRegex(ValueError, "requires its earlier draft batch"):
            self.verify(**scope)

    def test_scope_does_not_admit_an_unstaged_public_route_or_draft(self):
        scope = self.apply_country_scope()
        self.review["public_routes"][AR] = sorted(ASSET_URLS)
        with self.assertRaisesRegex(ValueError, "lacks its staged native CMS ID"):
            self.verify(**scope)
        del self.review["public_routes"][AR]
        self.inventory["pages"].append(page(33001, AR.strip("/"), "draft"))
        self.inventory["view"]["row_count"] += 1
        with self.assertRaisesRegex(ValueError, "Native route occupancy differs"):
            self.verify(**scope)

    def apply_phone_release(self, release, phone_fields):
        self.review["forward_archive_sha256"] = release.forward_sha256
        self.capture["schema"] = check.PHONE_CAPTURE_SCHEMA
        assets = {url.replace(VERSION, release.forward_version): pin for url, pin in ASSET_URLS.items()}
        for path, row in self.capture["routes"].items():
            row["phone_fields_by_form"] = phone_fields if path in self.selected else []
            if path in self.selected:
                row["asset_urls"] = sorted(assets)
                row["asset_sha256_by_url"] = assets.copy()
                self.review["public_routes"][path] = sorted(assets)

    def test_successor_requires_corrected_required_phone_in_each_published_form(self):
        phone = check.PHONE_RELEASE
        def project(field):
            html = NATIVE_FORM.replace("</form>", field + "</form>")
            return inspect_markup(html.encode(), observe_phone_fields=True)["phone_fields_by_form"]

        expected_phone_fields = project(PHONE_INPUT)
        self.apply_phone_release(phone, expected_phone_fields)

        def verify():
            return check.verify(self.inventory, self.staged, self.capture, self.review, phone.forward_version,
                                ASSET_HASHES, phone.forward_sha256, now=NOW)

        receipt = verify()
        self.assertIs(receipt["phone_pattern_verified"], True)
        self.assertEqual(receipt["public_routes"].keys(), self.selected)
        for malformed in (
            PHONE_INPUT.replace(PHONE_PATTERN, "[+0-9() .-]{7,35}"),
            PHONE_INPUT * 2,
            "",
            PHONE_INPUT.replace(" required", ""),
            PHONE_INPUT.replace('type="tel"', 'type="text"'),
            PHONE_INPUT.replace(" required", " required disabled"),
        ):
            self.capture["routes"][DE]["phone_fields_by_form"] = project(malformed)
            with self.subTest(malformed=malformed), self.assertRaisesRegex(ValueError, "corrected pattern"):
                verify()
        self.capture["routes"][DE]["phone_fields_by_form"] = [[
            {"pattern": PHONE_PATTERN, "required": 1, "usable": True}]]
        with self.assertRaisesRegex(ValueError, "corrected pattern"):
            verify()
        self.capture["routes"][DE]["phone_fields_by_form"] = expected_phone_fields
        self.capture["schema"] = check.CAPTURE_SCHEMA
        with self.assertRaisesRegex(ValueError, "Anonymous direct GET"):
            verify()

    def test_withdrawal_forward_requires_exact_staging_archive_and_corrected_phone(self):
        release = check.WITHDRAWAL_REVIEW_RELEASE
        scope = self.apply_country_scope()
        self.apply_phone_release(release, [[{"pattern": PHONE_PATTERN, "required": True, "usable": True}]])

        def verify(version, archive):
            review = self.review | {"forward_archive_sha256": archive}
            return check.verify(self.inventory, self.staged, self.capture, review, version, ASSET_HASHES,
                                archive, now=NOW, **scope)

        result = verify(release.forward_version, release.forward_sha256)
        self.assertIs(result["phone_pattern_verified"], True)
        self.assertEqual(result["public_routes"], {check.UAE: 26751, check.INDIA: 26865,
                                                   **dict(zip(COUNTRY_PATHS, range(32000, 32006)))})
        for version, archive, message in (
            (release.forward_version, ARCHIVE, "Phone forward version or archive differs"),
            (release.forward_version, check.PHONE_RELEASE.forward_sha256, "Phone forward version or archive differs"),
            (check.PHONE_RELEASE.forward_version, release.forward_sha256, "Phone forward version or archive differs"),
            (release.recovery_version, ARCHIVE, "Withdrawal recovery"),
            (release.forward_version, release.recovery_sha256, "Withdrawal recovery"),
        ):
            with self.subTest(version=version, archive=archive), self.assertRaisesRegex(ValueError, message):
                verify(version, archive)

        row = self.capture["routes"][DE]
        stale = deepcopy(row)
        row["phone_fields_by_form"] = [[{"pattern": "[+0-9() .-]{7,35}", "required": True, "usable": True}]]
        with self.assertRaisesRegex(ValueError, "corrected pattern"):
            verify(release.forward_version, release.forward_sha256)
        stale["asset_sha256_by_url"][stale["asset_urls"][0]] = "0" * 64
        self.capture["routes"][DE] = stale
        with self.assertRaisesRegex(ValueError, "Served first-party asset bytes differ"):
            verify(release.forward_version, release.forward_sha256)

        self.staged = None
        with self.assertRaisesRegex(ValueError, "requires its earlier draft batch"):
            verify(release.forward_version, release.forward_sha256)

    def test_joined_forward_reconciles_exact_cache_keys_and_refuses_same_version_inverse(self):
        release = check.JOINED_RETRY_RELEASE
        scope = self.apply_country_scope()
        self.apply_phone_release(release, [[{"pattern": PHONE_PATTERN, "required": True, "usable": True}]])
        german = "/off-plan-dubai-de-de/"

        def set_assets(path, urls):
            self.review["public_routes"][path] = sorted(urls)
            self.capture["routes"][path].update(asset_urls=sorted(urls), asset_sha256_by_url=urls)

        def verify(archive=release.forward_sha256):
            review = self.review | {"forward_archive_sha256": archive}
            return check.verify(self.inventory, self.staged, self.capture, review, release.forward_version,
                                JOINED_ASSET_HASHES, archive, now=NOW, **scope)

        for path in self.selected:
            set_assets(path, joined_asset_urls(path))
        receipt = verify()
        self.assertEqual(receipt["public_routes"].keys(), self.selected)
        self.assertTrue(receipt["phone_pattern_verified"])
        self.assertEqual(release.forward_version, release.recovery_version)
        with self.assertRaisesRegex(ValueError, "Withdrawal recovery"):
            verify(release.recovery_sha256)
        with self.assertRaisesRegex(ValueError, "Phone forward version or archive differs"):
            verify(ARCHIVE)
        with self.assertRaisesRegex(ValueError, "First-party asset origin or cache key differs"):
            verify(check.WITHDRAWAL_REVIEW_RELEASE.forward_sha256)

        set_assets(german, joined_asset_urls(german, german_recovery=False))
        self.assertEqual(verify(), receipt)
        urls = joined_asset_urls(DE)
        for wrong_key in ("", "-admission-1-recovery-1"):
            wrong = {url.replace("-admission-1", wrong_key) if "/lead.js?" in url else url: pin
                     for url, pin in urls.items()}
            with self.subTest(cache_suffix=wrong_key):
                set_assets(DE, wrong)
                with self.assertRaisesRegex(ValueError, "First-party asset origin or cache key differs"):
                    verify()
        set_assets(DE, urls)
        url = next(iter(urls))
        self.capture["routes"][DE]["asset_sha256_by_url"][url] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Served first-party asset bytes differ"):
            verify()

    def test_uae_only_can_reconcile_before_any_alias_draft_creation(self):
        self.staged = None
        self.inventory = capture(self.inventory["captured_at_utc"], self.existing)
        self.review["public_routes"] = {check.UAE: sorted(ASSET_URLS)}
        self.capture["routes"] = {path: observation(path, path == check.UAE) for path in check.LOCALES}
        self.assertEqual(self.verify()["public_routes"], {check.UAE: 26751})

    def test_rejects_swapped_cms_id_and_wrong_alias_option(self):
        key = "bsre_offplan_country_page_ids_v1"
        self.inventory["options"][key][DE] = 32001
        with self.assertRaisesRegex(ValueError, "alias options"):
            self.verify()
        self.inventory["options"][key][DE] = 32000
        self.inventory["pages"][3]["id"], self.inventory["pages"][4]["id"] = 32001, 32000
        with self.assertRaisesRegex(ValueError, "occupancy"):
            self.verify()

    def test_rejects_retired_capture_and_incomplete_scope(self):
        self.capture["captured_at_utc"] = "2026-11-28 20:09:00 UTC"
        with self.assertRaisesRegex(ValueError, "follow the native inventory"):
            self.verify()
        self.capture["captured_at_utc"] = "2026-11-28 20:11:00 UTC"
        del self.capture["routes"][AR]
        with self.assertRaisesRegex(ValueError, "every known off-plan route"):
            self.verify()

    def test_rejects_generic_200_preview_redirect_fallback_and_wrong_binding(self):
        for field, value, error in (
            ("http_status", 404, "Published native form"),
            ("form_count", 2, "Published native form"),
            ("enabled_form_count", 0, "Published native form"),
            ("redirect_count", 1, "Exact direct response"),
            ("canonical_urls", [check.SITE + check.UAE], "Published native form"),
            ("language", "en", "Published native form"),
            ("lead_path", "/wp-json/bsre/v1/lead", "Published native form"),
        ):
            self.capture["routes"][DE] = observation(DE, True) | {field: value}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                self.verify()

    def test_rejects_unintended_held_public_page_and_live_form(self):
        held = "/off-plan-dubai-de-de/"
        row = self.capture["routes"][held]
        for changed in ({"http_status": 200}, {"form_count": 1, "enabled_form_count": 1},
                        {"context_path": "/wp-json/bsre/v1/context"}):
            self.capture["routes"][held] = row | changed
            with self.assertRaisesRegex(ValueError, "Held route exposes"):
                self.verify()

    def test_rejects_stale_served_bytes_even_with_expected_cache_key(self):
        row = self.capture["routes"][AR]
        row["asset_sha256_by_url"][row["asset_urls"][0]] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Served first-party asset bytes differ"):
            self.verify()

    def test_archive_member_hashes_and_wrong_archive_pin(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "plugin.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("bsre-enquiries/bsre-enquiries.php", f"<?php\n/*\n * Version: {VERSION}\n */")
                archive.writestr("bsre-enquiries/assets/lead.js", b"script bytes")
            version, members = check.load_release_assets(path, sha256(path.read_bytes()).hexdigest())
            self.assertEqual((version, members), (VERSION, {"lead.js": sha256(b"script bytes").hexdigest()}))
            with self.assertRaisesRegex(ValueError, "Forward archive hash differs"):
                check.load_release_assets(path, "f" * 64)
