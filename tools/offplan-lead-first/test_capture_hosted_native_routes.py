from email.message import Message
from hashlib import sha256
from io import BytesIO
from unittest import TestCase
from urllib.error import HTTPError

import capture_hosted_native_routes as capture
from test_hosted_native_routes import ARCHIVE, ASSET_URLS, DE, VERSION, check, joined_asset_urls
from test_normalize_hosted_offplan_markup import PHONE_INPUT, PHONE_PATTERN


def html(path, assets, phone_input):
    fields = "".join(f'<script src="{url}"></script>' if "/lead.js" in url else
                     f'<link rel="stylesheet" href="{url}">' for url in assets)
    return (f'<html lang="{check.LOCALES[path]}"><link rel="canonical" href="{check.SITE + path}">'
            '<form data-bsre-form data-role="off_plan" data-landing-path="/enquire/off-plan/">'
            + phone_input + "</form>" + fields + "</html>").encode()


class Response(BytesIO):
    def __init__(self, url, body, mime):
        super().__init__(body)
        self.url = url
        self.headers = Message()
        self.headers["Content-Type"] = mime

    def geturl(self):
        return self.url

    def getcode(self):
        return 200


class Opener:
    def __init__(self, phone_input=""):
        self.urls = []
        self.first_party = sorted(ASSET_URLS)
        self.phone_input = phone_input

    def open(self, request, timeout):
        url = request.full_url
        assert request.get_method() == "GET"
        assert request.get_header("Cookie") is None and request.get_header("Authorization") is None
        self.urls.append(url)
        if url in self.first_party:
            return Response(url, b"first-party bytes", "application/octet-stream")
        path = url.removeprefix(check.SITE)
        if path in (check.UAE, DE):
            return Response(url, html(path, self.first_party, self.phone_input), "text/html; charset=utf-8")
        missing = Response(url, b"<html><title>Not found</title></html>", "text/html")
        raise HTTPError(url, 404, "Not found", missing.headers, missing)


class HostedCaptureTests(TestCase):
    def setUp(self):
        self.review = {"schema": check.REVIEW_SCHEMA, "site_origin": check.SITE, "forward_archive_sha256": ARCHIVE,
                       "public_routes": {path: sorted(ASSET_URLS) for path in (check.UAE, DE)}}

    def test_contains_only_known_gets_and_remembers_shared_asset_hashes(self):
        opener = Opener()
        result = capture.collect(self.review, opener)
        self.assertEqual(result["schema"], check.CAPTURE_SCHEMA)
        self.assertNotIn("phone_fields_by_form", result["routes"][DE])
        self.assertEqual(len(opener.urls), len(check.LOCALES) + len(ASSET_URLS))
        self.assertEqual(len(opener.urls), len(set(opener.urls)))
        self.assertEqual(result["view"], check.VIEW)
        pins = {url: sha256(b"first-party bytes").hexdigest() for url in ASSET_URLS}
        self.assertEqual(result["routes"][DE]["asset_sha256_by_url"], pins)
        self.assertEqual(result["routes"][DE]["enabled_form_count"], 1)
        self.assertEqual(result["routes"][check.INDIA]["http_status"], 404)

    def test_successor_observes_phone_from_response_on_every_route(self):
        expected = [[{"pattern": PHONE_PATTERN, "required": True, "usable": True}]]
        for release in (check.PHONE_RELEASE, check.WITHDRAWAL_REVIEW_RELEASE):
            with self.subTest(version=release.forward_version):
                opener = Opener(PHONE_INPUT)
                opener.first_party = [url.replace(VERSION, release.forward_version) for url in opener.first_party]
                review = self.review | {
                    "forward_archive_sha256": release.forward_sha256,
                    "public_routes": {path: opener.first_party for path in self.review["public_routes"]},
                }
                result = capture.collect(review, opener)
                self.assertEqual(result["schema"], check.PHONE_CAPTURE_SCHEMA)
                self.assertEqual(result["routes"][check.UAE]["phone_fields_by_form"], expected)
                self.assertEqual(result["routes"][DE]["phone_fields_by_form"], expected)
                self.assertEqual(result["routes"][check.INDIA]["phone_fields_by_form"], [])
                self.assertEqual(set(result["routes"][DE]["asset_sha256_by_url"]), set(opener.first_party))

    def test_withdrawal_crossed_identity_holds_before_any_requests(self):
        release = check.WITHDRAWAL_REVIEW_RELEASE
        for archive, version, message in (
            (release.forward_sha256, VERSION, "Phone forward version or archive differs"),
            (ARCHIVE, release.forward_version, "Phone forward version or archive differs"),
            (release.recovery_sha256, release.forward_version, "Withdrawal recovery"),
            (ARCHIVE, release.recovery_version, "Withdrawal recovery"),
        ):
            with self.subTest(archive=archive, version=version):
                opener = Opener(PHONE_INPUT)
                urls = [url.replace(VERSION, version) for url in opener.first_party]
                review = self.review | {
                    "forward_archive_sha256": archive,
                    "public_routes": {path: urls for path in self.review["public_routes"]},
                }
                with self.assertRaisesRegex(ValueError, message):
                    capture.collect(review, opener)
                self.assertFalse(opener.urls)

    def test_joined_capture_uses_exact_cache_keys_and_holds_inverse_before_requests(self):
        release = check.JOINED_RETRY_RELEASE
        opener = Opener(PHONE_INPUT)
        opener.first_party = sorted(joined_asset_urls(DE))
        review = self.review | {
            "forward_archive_sha256": release.forward_sha256,
            "public_routes": {path: opener.first_party for path in self.review["public_routes"]},
        }
        result = capture.collect(review, opener)
        self.assertEqual(result["schema"], check.PHONE_CAPTURE_SCHEMA)
        self.assertEqual(set(result["routes"][DE]["asset_sha256_by_url"]), set(opener.first_party))

        for archive, urls, message in (
            (release.recovery_sha256, opener.first_party, "Withdrawal recovery"),
            (ARCHIVE, opener.first_party, "Phone forward version or archive differs"),
            (release.forward_sha256, [url.replace("-admission-1", "") for url in opener.first_party],
             "First-party asset origin or cache key differs"),
        ):
            with self.subTest(archive=archive, urls=urls):
                candidate = review | {"forward_archive_sha256": archive, "public_routes": {check.UAE: urls}}
                unopened = Opener(PHONE_INPUT)
                with self.assertRaisesRegex(ValueError, message):
                    capture.collect(candidate, unopened)
                self.assertFalse(unopened.urls)

    def test_rejects_ambiguous_or_external_asset_review_before_requests(self):
        opener = Opener()
        self.review["public_routes"][DE] = [check.SITE + check.ASSETS + "../lead.js?ver=0.2.26"]
        with self.assertRaisesRegex(ValueError, "first-party allowlist"):
            capture.collect(self.review, opener)
        self.assertFalse(opener.urls)
