"""Verify synthetic original paused keyword and RSA Apply capture chains."""

from copy import deepcopy
from unittest import TestCase

import build_paused_keyword_validation as keyword_validation
import build_paused_rsa_validation as rsa_validation
import check_paused_child_apply as replay
from check_paused_group_type_readback import artifact
import test_check_paused_keyword_inventory as keyword_fixtures
import test_check_paused_rsa_inventory as rsa_fixtures


KINDS = ("keyword", "rsa")
VALIDATED_AT = "2026-11-30 07:05:20 UTC"
APPROVED_AT = "2026-11-30 07:05:30 UTC"
APPLIED_AT = "2026-11-30 07:07:00 UTC"
AFTER_START = "2026-11-30 07:08:00 UTC"


def pin(document):
    return artifact(document)["sha256"]


def chain(kind):
    if kind == "keyword":
        fixture = keyword_fixtures.PausedKeywordInventoryTests()
        validation_builder = keyword_validation
        pins_argument = "child_pins"
        entity = "adGroupCriterion"
    else:
        fixture = rsa_fixtures.PausedRsaInventoryTest()
        validation_builder = rsa_validation
        pins_argument = "capture_pins"
        entity = "adGroupAd"
    fixture.setUp()
    scope, review, children = fixture.scope, fixture.review, fixture.children
    baseline = {"scope_sha256": pin(scope), "review_sha256": pin(review), "not_before": keyword_fixtures.WINDOW_START,
                "before": fixture.before, "before_sha256": pin(fixture.before), "now": keyword_fixtures.NOW}
    child_pins = {market: pin(capture) for market, capture in children.items()}
    validated_request = validation_builder.build(scope, review, children, **baseline,
                                                 **{pins_argument: child_pins})["request"]
    account = scope["account_id"]
    validation = {
        "schema": validation_builder.SCHEMA, "source": validation_builder.SOURCE, "account_id": account,
        "changes_made": False, "started_at_utc": "2026-11-30 07:05:10 UTC", "completed_at_utc": VALIDATED_AT,
        "request": validated_request, "http_status": 200, "response": {},
    }
    request = deepcopy(validated_request)
    request["body"]["validateOnly"] = False
    validation_pin = pin(validation)
    approval = {
        "schema": f"bsre.offplan.paused-{kind}-apply-approval.v1",
        "source": f"EXPLICIT_OWNER_PAUSED_{kind.upper()}_APPLY_APPROVAL",
        "account_id": account, "scope_sha256": baseline["scope_sha256"], "review_sha256": baseline["review_sha256"],
        "before_sha256": baseline["before_sha256"], "validation_sha256": validation_pin,
        "apply_request_sha256": pin(request), "decision_evidence_sha256": "f" * 64,
        "approved_at_utc": APPROVED_AT, "valid_until_utc": "2026-11-30 07:07:30 UTC",
    }
    rows = fixture.after["pages"][0]["response"]["results"]
    apply = {
        "schema": f"bsre.offplan.paused-{kind}-apply-capture.v1",
        "source": f"AUTHENTICATED_GOOGLE_ADS_PAUSED_{kind.upper()}_APPLY",
        "account_id": account, "approval_sha256": pin(approval), "validation_sha256": validation_pin,
        "started_at_utc": "2026-11-30 07:06:00 UTC", "completed_at_utc": APPLIED_AT,
        "request": request, "http_status": 200,
        "response": {"results": [{"resourceName": row[entity]["resourceName"]} for row in reversed(rows)]},
    }
    return {**baseline, "scope": scope, "review": review, "children": children, "child_pins": child_pins,
            "validation": validation, "validation_sha256": validation_pin, "approval": approval,
            "approval_sha256": pin(approval), "apply": apply, "apply_sha256": pin(apply),
            "after": fixture.after, "after_sha256": pin(fixture.after), "after_not_before": AFTER_START}


def repin(evidence, field):
    if field == "approval":
        evidence["approval_sha256"] = pin(evidence["approval"])
        evidence["apply"]["approval_sha256"] = evidence["approval_sha256"]
        field = "apply"
    evidence[f"{field}_sha256"] = pin(evidence[field])


class PausedChildApplyTests(TestCase):
    def test_exact_keyword_and_rsa_chains_reconcile_without_granting_authority(self):
        for kind, rows, resource, count in (
            ("keyword", "keywords", "criterion_resource_name", 18),
            ("rsa", "ads", "ad_group_ad_resource_name", 2),
        ):
            with self.subTest(kind=kind):
                evidence = chain(kind)
                result = replay.verify(kind, **evidence)
                self.assertEqual(result["status"], "MATCHED_PAUSED_CHILD_APPLY_CAPTURE")
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["apply_completed_utc"], APPLIED_AT)
                for field in ("before_sha256", "validation_sha256", "approval_sha256", "apply_sha256", "after_sha256"):
                    self.assertEqual(result[field], evidence[field])
                expected = {row["resourceName"] for row in evidence["apply"]["response"]["results"]}
                self.assertEqual(len(result[rows]), count)
                self.assertEqual({row[resource] for row in result[rows]}, expected)
                self.assertIs(result["provider_apply_capture_matched"], True)
                for flag in ("provider_provenance_verified_here", "apply_authorized", "activation_authorized"):
                    self.assertIs(result[flag], False)
                self.assertEqual(result["provider_requests_executed"], 0)

    def test_missing_original_capture_or_pin_and_crossed_kind_hold(self):
        evidence = chain("keyword")
        for field in ("before", "before_sha256", "validation", "validation_sha256", "approval",
                      "approval_sha256", "apply", "apply_sha256", "after", "after_sha256", "after_not_before"):
            with self.subTest(missing=field), self.assertRaises(ValueError):
                replay.verify("keyword", **(evidence | {field: None}))
        with self.assertRaisesRegex(ValueError, "Expected keyword or RSA"):
            replay.verify("group", **evidence)
        rsa = chain("rsa")
        for field in ("apply", "approval", "validation"):
            crossed = evidence | {field: rsa[field], f"{field}_sha256": rsa[f"{field}_sha256"]}
            with self.subTest(crossed=field), self.assertRaises(ValueError):
                replay.verify("keyword", **crossed)

    def test_repinning_cannot_cross_account_scope_review_or_decision(self):
        for field, value in (
            ("account_id", "111-222-3333"), ("scope_sha256", "1" * 64), ("review_sha256", "2" * 64),
            ("before_sha256", "3" * 64), ("validation_sha256", "4" * 64),
            ("apply_request_sha256", "5" * 64), ("decision_evidence_sha256", "missing"),
            ("source", "SYNTHETIC_OWNER_DECISION"),
        ):
            evidence = chain("keyword")
            evidence["approval"][field] = value
            repin(evidence, "approval")
            with self.subTest(approval_field=field), self.assertRaises(ValueError):
                replay.verify("keyword", **evidence)

    def test_repinning_cannot_approve_a_different_or_untyped_mutation(self):
        for changes in ({"validateOnly": True}, {"validateOnly": 0}, {"partialFailure": True},
                        {"partialFailure": 0}, {"operations": []}):
            evidence = chain("rsa")
            request = evidence["apply"]["request"]
            request["body"].update(changes)
            evidence["approval"]["apply_request_sha256"] = pin(request)
            repin(evidence, "approval")
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "exact approved create-only"):
                replay.verify("rsa", **evidence)
        evidence = chain("keyword")
        request = evidence["apply"]["request"]
        request["body"]["operations"][0]["create"]["negative"] = 0
        evidence["approval"]["apply_request_sha256"] = pin(request)
        repin(evidence, "approval")
        with self.assertRaisesRegex(ValueError, "exact approved create-only"):
            replay.verify("keyword", **evidence)

    def test_rejects_failed_validation_and_out_of_order_or_expired_approval_and_apply(self):
        evidence = chain("rsa")
        evidence["validation"]["response"] = {"error": {"code": 403}}
        repin(evidence, "validation")
        evidence["approval"]["validation_sha256"] = evidence["apply"]["validation_sha256"] = evidence["validation_sha256"]
        repin(evidence, "approval")
        with self.assertRaisesRegex(ValueError, "must contain no mutation results or errors"):
            replay.verify("rsa", **evidence)
        for stage, field, time in (
            ("approval", "approved_at_utc", "2026-11-30 07:05:19 UTC"),
            ("apply", "started_at_utc", "2026-11-30 07:05:29 UTC"),
            ("apply", "completed_at_utc", "2026-11-30 07:05:59 UTC"),
            ("approval", "valid_until_utc", "2026-11-30 07:06:59 UTC"),
        ):
            evidence = chain("rsa")
            evidence[stage][field] = time
            repin(evidence, stage)
            with self.subTest(stage=stage, field=field), self.assertRaisesRegex(ValueError, "must follow validation"):
                replay.verify("rsa", **evidence)
        evidence = chain("rsa")
        with self.assertRaisesRegex(ValueError, "must follow validation"):
            replay.verify("rsa", **(evidence | {"after_not_before": "2026-11-30 07:06:59 UTC"}))

    def test_rejects_apply_response_errors_and_missing_duplicate_or_foreign_ids(self):
        for kind in KINDS:
            for changes in ({"http_status": 200.0}, {"http_status": 403},
                            {"response": {"partialFailureError": {"code": 3}}}, {"response": {"results": []}}):
                evidence = chain(kind)
                evidence["apply"].update(changes)
                repin(evidence, "apply")
                with self.subTest(kind=kind, changes=changes), self.assertRaises(ValueError):
                    replay.verify(kind, **evidence)
            for mutation in ("duplicate", "foreign account", "different parent", "different id"):
                evidence = chain(kind)
                results = evidence["apply"]["response"]["results"]
                resource = results[0]["resourceName"]
                prefix, _, child_id = resource.rpartition("~")
                if mutation == "duplicate":
                    changed = results[1]["resourceName"]
                elif mutation == "foreign account":
                    _, _, suffix = resource.split("/", 2)
                    changed = f"customers/1112223333/{suffix}"
                elif mutation == "different parent":
                    changed = f"{prefix.rsplit('/', 1)[0]}/990000004001~{child_id}"
                else:
                    changed = f"{prefix}~990000004002"
                results[0]["resourceName"] = changed
                repin(evidence, "apply")
                with self.subTest(kind=kind, mutation=mutation), self.assertRaisesRegex(ValueError, "resource IDs differ"):
                    replay.verify(kind, **evidence)

    def test_after_must_match_reviewed_child_semantics_even_when_saved_ids_match(self):
        for kind in KINDS:
            evidence = chain(kind)
            row = evidence["after"]["pages"][0]["response"]["results"][0]
            if kind == "keyword":
                row["adGroupCriterion"]["keyword"]["text"] = "synthetic unreviewed keyword"
            else:
                row["adGroupAd"]["ad"]["responsiveSearchAd"]["headlines"][0]["text"] = "Synthetic change"
            repin(evidence, "after")
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                replay.verify(kind, **evidence)
