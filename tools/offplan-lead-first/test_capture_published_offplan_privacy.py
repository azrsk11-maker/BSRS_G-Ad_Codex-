"""Synthetic checks for the anonymous privacy readback producer."""

from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from email.message import Message
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.request import ProxyHandler

import capture_published_offplan_privacy as capture
from check_hosted_native_routes import OTHER_GATES
from release_review_common import JOINED_RETRY_RELEASE, WITHDRAWAL_REVIEW_RELEASE
from release_review_common import PHONE_RELEASE


EN_DE = "/off-plan-dubai-en-de/"
DE = "/off-plan-dubai-de-de/"
FR = "/off-plan-dubai-fr-fr/"
TW = "/off-plan-dubai-zh-hant-tw/"
HTML = '<html><script src="https://example.invalid/vendor.js"></script><p>Privatsphäre</p></html>'.encode()


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 30, 4, 45, tzinfo=timezone.utc)


class Response(BytesIO):
    def __init__(self, url, body, *, status=200, content_type="text/html"):
        super().__init__(body)
        self.url = url
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def geturl(self):
        return self.url

    def getcode(self):
        return self.status


class Opener:
    def __init__(self, body=HTML, **response_fields):
        self.body = body
        self.fields = response_fields
        self.urls = []

    def open(self, request, timeout):
        assert request.get_method() == "GET" and timeout == 12
        assert request.get_header("Authorization") is None and request.get_header("Cookie") is None
        assert request.get_header("Accept-encoding") == "identity"
        path = request.full_url
        self.urls.append(path)
        fields = self.fields.copy()
        return Response(fields.pop("url", path), self.body, **fields)


def documents(release=WITHDRAWAL_REVIEW_RELEASE):
    public = {capture.UAE: 26751, EN_DE: 32000, DE: 32001, FR: 32002, TW: 32003}
    receipt = {
        "status": "HOSTED_ROUTE_IDENTITY_RECONCILED", "scope": "HOSTED_ROUTE_IDENTITY_ONLY",
        "forward_archive_sha256": release.forward_sha256, "version": release.forward_version,
        "native_capture_utc": "2026-11-30 04:40:00 UTC", "web_capture_utc": "2026-11-30 04:41:00 UTC",
        "public_routes": public, "held_routes": sorted(capture.LOCALES.keys() - public.keys()),
        "phone_pattern_verified": True, **OTHER_GATES,
    }
    common_notice = {
        "privacy_url": capture.CANONICAL_PRIVACY_URL, "fragment_locale": "en", "fragment_sha256": "b" * 64,
        "preference_validity_days": 180, **dict.fromkeys(capture.APPROVED_PRIVACY_DISCLOSURES, True),
    }
    routes = {
        path: {"page_id": public[path], "locale": capture.LOCALES[path], **common_notice}
        for path in (capture.UAE, EN_DE)
    }
    for notice_id, path in enumerate((DE, FR, TW), 32010):
        language = capture.LOCALIZED_PRIVACY_ROUTES[path]
        routes[path] = {
            "page_id": public[path], "locale": language.locale, "privacy_url": f"{capture.SITE}/{language.slug}/",
            "notice_page_id": notice_id, "notice_block_sha256": capture.NOTICE_DRAFT_PINS[language.locale],
            "notice_variant": language.variant,
        }
    approval = {
        "schema": capture.WITHDRAWAL_PRIVACY_APPROVAL, "site_origin": capture.SITE, "scope_sha256": "c" * 64,
        "forward_archive_sha256": release.forward_sha256, "routes": routes,
    }
    return approval, receipt


def store(path, document):
    raw = json.dumps(document).encode("utf-8")
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


@patch.object(capture, "datetime", FixedClock)
class AnonymousPrivacyTests(TestCase):
    def setUp(self):
        self.approval, self.receipt = documents()

    def collect(self, opener):
        return capture.collect(self.approval, "a" * 64, self.receipt, "b" * 64, opener)

    def test_joined_capture_uses_matching_forward_digest_and_refuses_both_inverses(self):
        self.approval, self.receipt = documents(JOINED_RETRY_RELEASE)
        packet = self.collect(Opener())
        self.assertEqual(packet["forward_archive_sha256"], JOINED_RETRY_RELEASE.forward_sha256)
        for wrong in (JOINED_RETRY_RELEASE.recovery_sha256, WITHDRAWAL_REVIEW_RELEASE.forward_sha256):
            with self.subTest(wrong=wrong):
                opener = Opener()
                self.receipt["forward_archive_sha256"] = wrong
                with self.assertRaises(ValueError):
                    self.collect(opener)
                self.assertFalse(opener.urls)

    def test_only_approved_forms_and_unique_notice_urls_are_read(self):
        opener = Opener()
        packet = self.collect(opener)
        routes = self.approval["routes"]
        form_urls = {capture.SITE + path for path in routes}
        notice_urls = {row["privacy_url"] for row in routes.values()}
        self.assertEqual(set(opener.urls), form_urls | notice_urls)
        self.assertEqual(len(opener.urls), len(form_urls) + len(notice_urls))
        self.assertEqual(opener.urls.count(capture.CANONICAL_PRIVACY_URL), 1)
        self.assertEqual(packet["schema"], capture.SCHEMA)
        self.assertEqual(packet["provenance"], "ANONYMOUS_DIRECT_PUBLIC_HTML_GET")
        self.assertEqual(packet["started_at_utc"], "2026-11-30T04:45:00Z")
        self.assertEqual(packet["observed_at_utc"], packet["started_at_utc"])
        self.assertEqual(packet["view"], capture.VIEW)
        self.assertEqual(packet["scope_sha256"], self.approval["scope_sha256"])
        self.assertEqual(packet["forward_archive_sha256"], self.receipt["forward_archive_sha256"])
        self.assertEqual(packet["approved_privacy_sha256"], "a" * 64)
        self.assertEqual(packet["hosted_route_receipt_sha256"], "b" * 64)
        self.assertEqual(packet["form_responses"].keys(), routes.keys())
        self.assertEqual(packet["notice_responses"].keys(), notice_urls)
        for response in (*packet["form_responses"].values(), *packet["notice_responses"].values()):
            self.assertEqual(response.keys(), {"final_url", "http_status", "redirect_count", "body_html"})
            self.assertEqual((response["http_status"], response["redirect_count"]), (200, 0))
            self.assertEqual(response["body_html"].encode("utf-8"), HTML)
        self.assertNotIn("native_notice_readbacks", packet)
        self.assertNotIn("approval_verified", packet)

    def test_wrong_archive_page_language_or_notice_url_holds_before_any_get(self):
        for change in (
            lambda approval, receipt: approval.update(forward_archive_sha256=PHONE_RELEASE.forward_sha256),
            lambda approval, receipt: receipt.update(forward_archive_sha256=PHONE_RELEASE.forward_sha256),
            lambda approval, receipt: receipt.update(phone_pattern_verified=False),
            lambda approval, receipt: receipt.update(web_capture_utc="2026-11-30 04:46:00 UTC"),
            lambda approval, receipt: approval["routes"].pop(FR),
            lambda approval, receipt: approval["routes"][DE].update(page_id=32002),
            lambda approval, receipt: approval["routes"][DE].update(locale="en-DE"),
            lambda approval, receipt: approval["routes"][DE].update(notice_page_id=26761),
            lambda approval, receipt: approval["routes"][FR].update(notice_page_id=32010),
            lambda approval, receipt: approval["routes"][DE].update(privacy_url=capture.CANONICAL_PRIVACY_URL),
            lambda approval, receipt: approval["routes"][FR].update(privacy_url="https://example.invalid/notice/"),
            lambda approval, receipt: approval["routes"][TW].update(privacy_url=approval["routes"][FR]["privacy_url"]),
            lambda approval, receipt: approval["routes"][EN_DE].update(privacy_url=approval["routes"][DE]["privacy_url"]),
        ):
            with self.subTest(change=change):
                approval, receipt = deepcopy(self.approval), deepcopy(self.receipt)
                change(approval, receipt)
                opener = Opener()
                with self.assertRaises(ValueError):
                    capture.collect(approval, "a" * 64, receipt, "b" * 64, opener)
                self.assertFalse(opener.urls)

    def test_transport_and_byte_bounds_fail_closed(self):
        for opener in (Opener(status=404), Opener(status=302), Opener(url="https://example.invalid/"),
                       Opener(content_type="application/json"), Opener(body=b""), Opener(body=b"\xff")):
            with self.subTest(fields=opener.fields), self.assertRaises(ValueError):
                self.collect(opener)
        with patch("capture_hosted_native_routes.MAX_BYTES", len(HTML) - 1), self.assertRaisesRegex(ValueError, "size"):
            self.collect(Opener())
        with patch.object(capture, "MAX_DOCUMENT_BYTES", len(HTML) * 2 - 1), self.assertRaisesRegex(ValueError, "bound"):
            self.collect(Opener())

    def test_cli_checks_input_pins_and_only_prints_output_digest_and_counts(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            approval_path, receipt_path, out = (root / name for name in ("approval.json", "routes.json", "private.json"))
            approval_pin, receipt_pin = store(approval_path, self.approval), store(receipt_path, self.receipt)
            command = [str(capture.__file__), str(approval_path), approval_pin, str(receipt_path), receipt_pin, str(out)]
            opener = Opener()
            with patch.object(sys, "argv", command), patch.object(capture, "build_opener", return_value=opener) as build:
                with redirect_stdout(StringIO()) as stdout:
                    self.assertEqual(capture.main(), 0)
                result = json.loads(stdout.getvalue())
                self.assertEqual(result, {"status": "ANONYMOUS_PRIVACY_CAPTURED", "form_count": 5, "notice_count": 4,
                                          "sha256": sha256(out.read_bytes()).hexdigest()})
                proxy, redirect = build.call_args.args
                self.assertIsInstance(proxy, ProxyHandler)
                self.assertEqual(proxy.proxies, {})
                self.assertIsInstance(redirect, capture.NoRedirect)
                with redirect_stdout(StringIO()):
                    self.assertEqual(capture.main(), 3)
                self.assertEqual(build.call_count, 1)
            out.unlink()
            approval_path.write_bytes(approval_path.read_bytes() + b" ")
            with patch.object(sys, "argv", command), patch.object(capture, "build_opener") as build:
                with redirect_stdout(StringIO()) as stdout:
                    self.assertEqual(capture.main(), 3)
                self.assertEqual(json.loads(stdout.getvalue())["status"], "HOLD")
                build.assert_not_called()
            self.assertFalse(out.exists())
