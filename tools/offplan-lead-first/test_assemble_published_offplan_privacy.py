"""Exercise the joined evidence with exact draft blocks and synthetic observations."""

from hashlib import sha256
from unittest import TestCase

import assemble_published_offplan_privacy as join
from release_review_common import JOINED_RETRY_RELEASE, WITHDRAWAL_REVIEW_RELEASE
from test_release_review_hosted import NOW, UAE, fixture


DE = "/off-plan-dubai-de-de/"
FR = "/off-plan-dubai-fr-fr/"
TW = "/off-plan-dubai-zh-hant-tw/"


def evidence(*paths, release=WITHDRAWAL_REVIEW_RELEASE):
    documents, _, _ = fixture(*paths, release=release)
    approval = documents["approved_privacy"]
    hosted = documents["hosted_route_receipt"]
    published = documents["published_privacy"]
    pins = {"approved_privacy": sha256(join.encoded(approval)).hexdigest(),
            "hosted_route_receipt": sha256(join.encoded(hosted)).hexdigest()}
    bindings = {key: approval[key] for key in ("site_origin", "scope_sha256", "forward_archive_sha256")}
    bindings["approved_privacy_sha256"] = pins["approved_privacy"]
    public = {
        **bindings, "schema": join.SCHEMA, "provenance": join.PROVENANCE,
        "hosted_route_receipt_sha256": pins["hosted_route_receipt"],
        "started_at_utc": "2026-11-29T19:43:02Z", "observed_at_utc": "2026-11-29T19:43:04Z",
        **{key: published[key] for key in ("view", "form_responses", "notice_responses")},
    }
    pins["anonymous_capture"] = sha256(join.encoded(public)).hexdigest()
    notices = published["native_notice_readbacks"]
    native = None
    if notices:
        native = {**bindings, "schema": join.NATIVE_SCHEMA, "captured_at_utc": "2026-11-29T19:43:01Z",
                  "native_notice_readbacks": notices}
        pins["native_capture"] = sha256(join.encoded(native)).hexdigest()
    return approval, hosted, public, native, pins


class AssembledPublishedPrivacyTests(TestCase):
    def test_joined_privacy_binds_the_exact_forward_digest(self):
        approval, hosted, public, native, pins = evidence(UAE, DE, release=JOINED_RETRY_RELEASE)
        result = join.assemble(approval, hosted, public, native, pins, now=NOW)
        self.assertEqual(result["forward_archive_sha256"], JOINED_RETRY_RELEASE.forward_sha256)
        native["forward_archive_sha256"] = WITHDRAWAL_REVIEW_RELEASE.forward_sha256
        with self.assertRaises(ValueError):
            join.assemble(approval, hosted, public, native, pins, now=NOW)

    def test_mixed_scope_reconciles_native_and_public_notice_payloads(self):
        approval, hosted, public, native, pins = evidence(UAE, DE, FR, TW)
        joined = join.assemble(approval, hosted, public, native, pins, now=NOW)
        self.assertEqual(joined["schema"], join.WITHDRAWAL_PRIVACY_SCHEMA)
        self.assertEqual(joined["native_notice_readbacks"], native["native_notice_readbacks"])
        self.assertEqual(joined["source_evidence_sha256"], sha256(join.encoded(pins)).hexdigest())
        self.assertEqual(joined["observed_at_utc"], public["observed_at_utc"])

    def test_english_scope_matches_without_a_localized_editor_capture(self):
        joined = join.assemble(*evidence(UAE), now=NOW)
        self.assertEqual(joined["native_notice_readbacks"], {})

    def test_localized_scope_cannot_use_only_anonymous_html(self):
        approval, hosted, public, _, pins = evidence(DE)
        del pins["native_capture"]
        with self.assertRaisesRegex(ValueError, "Separate native evidence"):
            join.assemble(approval, hosted, public, None, pins, now=NOW)

    def test_crossed_scope_or_late_native_readback_holds(self):
        for field, wrong in (("scope_sha256", "0" * 64), ("captured_at_utc", "2026-11-29T19:43:03Z")):
            with self.subTest(field=field):
                approval, hosted, public, native, pins = evidence(DE)
                native[field] = wrong
                with self.assertRaisesRegex(ValueError, "must match the review and precede"):
                    join.assemble(approval, hosted, public, native, pins, now=NOW)

    def test_body_drift_holds_after_otherwise_valid_join(self):
        approval, hosted, public, native, pins = evidence(FR)
        url = approval["routes"][FR]["privacy_url"]
        public["notice_responses"][url]["body_html"] = '<html lang="fr-FR"><body></body></html>'
        with self.assertRaises(ValueError):
            join.assemble(approval, hosted, public, native, pins, now=NOW)
