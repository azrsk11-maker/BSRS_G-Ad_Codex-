"""Synthetic native GitHub projections for the exact website review gate."""

from datetime import datetime, timedelta, timezone
import json
import unittest

from website_review_evidence import BASE_REF, BASE_SHA, HEAD_SHA, PACKAGE_LINE, PR_NUMBER, PR_URL, REPO, verify_website_review


AUTHOR_ID = 5239731001
REVIEWER_ID = 5239731002
IMPLEMENTER_ID = 5239731003
OTHER_ID = 5239731004
FIRST_REVIEW_ID = 8134992000
BASE_TIME = datetime(2026, 12, 3, 6, tzinfo=timezone.utc)


def user(identity, account_type="User"):
    return {"id": identity, "type": account_type}


def native_pr():
    return {"number": PR_NUMBER, "state": "open", "draft": False, "merged": False,
            "head": {"sha": HEAD_SHA, "repo": {"full_name": REPO}},
            "base": {"sha": BASE_SHA, "ref": BASE_REF, "repo": {"full_name": REPO}}, "user": user(AUTHOR_ID)}


def native_review(order=0, **changes):
    submitted = (BASE_TIME + timedelta(seconds=order)).isoformat().replace("+00:00", "Z")
    return {"id": FIRST_REVIEW_ID + order, "user": user(REVIEWER_ID), "state": "APPROVED", "commit_id": HEAD_SHA,
            "submitted_at": submitted, "pull_request_url": PR_URL,
            "body": "Reviewed the exact website cutover files.\n" + PACKAGE_LINE + "\nAcceptance verified."} | changes


def snapshot(*reviews):
    return {"pr_before": native_pr(), "review_pages": [{"page": 1, "per_page": 100, "reviews": list(reviews)}],
            "pr_after": native_pr()}


def nomination(identity=REVIEWER_ID, *, permission="write", reported_identity=None, account_type="User", actors=None):
    return {"reviewer_id": identity, "implementation_actor_ids": [IMPLEMENTER_ID] if actors is None else actors,
            "permission_readback": {"user": user(identity if reported_identity is None else reported_identity, account_type),
                                    "permission": permission}}


class WebsiteReviewEvidenceTests(unittest.TestCase):
    def assert_report(self, result, status):
        self.assertEqual(result["status"], status)
        self.assertIs(result["deployment_authorized"], False)
        self.assertIs(result["provider_provenance_verified"], False)
        self.assertTrue(isinstance(result["reason"], str) and result["reason"])
        public_report = json.dumps(result)
        for identity in (AUTHOR_ID, REVIEWER_ID, IMPLEMENTER_ID, OTHER_ID, FIRST_REVIEW_ID):
            self.assertNotIn(str(identity), public_report)

    def test_exact_original_head_named_human_and_effective_permissions_match(self):
        for role in ("write", "maintain", "admin"):
            with self.subTest(permission=role):
                result = verify_website_review(snapshot(native_review()), nomination(permission=role))
                self.assert_report(result, "MATCHED_EXACT_REVIEW")

    def test_native_pr_scope_must_remain_the_exact_website_head_and_base(self):
        for key, replacement in (
            ("head", {"sha": "1" * 40, "repo": {"full_name": REPO}}),
            ("base", {"sha": "2" * 40, "ref": BASE_REF, "repo": {"full_name": REPO}}),
            ("base", {"sha": BASE_SHA, "ref": "main", "repo": {"full_name": REPO}}),
            ("state", "closed"), ("draft", True), ("merged", True),
        ):
            with self.subTest(field=key, replacement=replacement):
                readback = snapshot(native_review())
                readback["pr_after"][key] = replacement
                self.assert_report(verify_website_review(readback, nomination()), "HOLD")
        moved_head = snapshot(native_review(commit_id="1" * 40))
        for capture in ("pr_before", "pr_after"):
            moved_head[capture]["head"]["sha"] = "1" * 40
        self.assert_report(verify_website_review(moved_head, nomination()), "HOLD")

    def test_a_genuine_empty_capture_or_missing_nomination_stays_held(self):
        cases = ((snapshot(), nomination()), (snapshot(native_review()), None), (snapshot(), None),
                 (snapshot(native_review(user=user(OTHER_ID))), nomination()))
        for readback, reviewer in cases:
            with self.subTest(review_count=len(readback["review_pages"][0]["reviews"]), nominated=reviewer is not None):
                self.assert_report(verify_website_review(readback, reviewer), "HOLD")

    def test_author_implementer_bot_and_inadequate_or_mismatched_permission_hold(self):
        cases = (
            (native_review(user=user(AUTHOR_ID)), nomination(AUTHOR_ID)),
            (native_review(), nomination(actors=[IMPLEMENTER_ID, REVIEWER_ID])),
            (native_review(user=user(REVIEWER_ID, "Bot")), nomination()),
            (native_review(), nomination(account_type="Bot")),
            (native_review(), nomination(reported_identity=OTHER_ID)),
            (native_review(), nomination(permission="read")),
            (native_review(), nomination(permission="triage")),
        )
        for review, reviewer in cases:
            with self.subTest(native_user=review["user"], permission=reviewer["permission_readback"]):
                self.assert_report(verify_website_review(snapshot(review), reviewer), "HOLD")

    def test_wrong_head_changes_requested_and_dismissal_hold_the_approval(self):
        cases = (
            (native_review(commit_id="3" * 40),),
            (native_review(), native_review(1, state="CHANGES_REQUESTED")),
            (native_review(), native_review(1, state="DISMISSED")),
            (native_review(state="DISMISSED"),),
            (native_review(), native_review(1, commit_id="3" * 40)),
        )
        for reviews in cases:
            with self.subTest(states=[review["state"] for review in reviews]):
                self.assert_report(verify_website_review(snapshot(*reviews), nomination()), "HOLD")

    def test_later_neutral_comments_do_not_overwrite_a_substantive_disposition(self):
        for last_state, expected in (("APPROVED", "MATCHED_EXACT_REVIEW"), ("CHANGES_REQUESTED", "HOLD")):
            with self.subTest(state=last_state):
                readback = snapshot(native_review(state=last_state), native_review(1, state="COMMENTED", body="Thanks."),
                                    native_review(2, state="PENDING", submitted_at=None))
                self.assert_report(verify_website_review(readback, nomination()), expected)
        readback = snapshot(native_review(state="CHANGES_REQUESTED"), native_review(1))
        self.assert_report(verify_website_review(readback, nomination()), "MATCHED_EXACT_REVIEW")

    def test_approval_must_bind_the_exact_private_review_kit_marker(self):
        for body in ("Looks good", PACKAGE_LINE + " extra", PACKAGE_LINE[:-1], "Quoted example: " + PACKAGE_LINE):
            with self.subTest(body=body):
                readback = snapshot(native_review(body=body), native_review(1, state="COMMENTED", body=PACKAGE_LINE))
                self.assert_report(verify_website_review(readback, nomination()), "HOLD")

    def test_missing_extra_duplicate_invalid_or_unordered_native_pages_fail_closed(self):
        first = {"page": 1, "per_page": 100, "reviews": [native_review()]}
        second = {"page": 2, "per_page": 100, "reviews": []}
        full = first | {"reviews": [native_review()] + [native_review(i, state="COMMENTED") for i in range(1, 100)]}
        cases = ([], [full], [first, second], [first | {"page": 2}], [first | {"per_page": 99}],
                 [first | {"reviews": [native_review(), native_review(1, id=FIRST_REVIEW_ID)]}],
                 [first | {"reviews": [native_review(1), native_review()]}],
                 [first | {"reviews": [native_review(pull_request_url=PR_URL + "0")]}])
        for pages in cases:
            with self.subTest(pages=len(pages)), self.assertRaises(ValueError):
                verify_website_review(snapshot() | {"review_pages": pages}, nomination())
        valid = snapshot() | {"review_pages": [full, second]}
        self.assert_report(verify_website_review(valid, nomination()), "MATCHED_EXACT_REVIEW")

    def test_native_ids_must_be_positive_integers_and_are_never_reported(self):
        for bad_id in (True, str(REVIEWER_ID), 0):
            with self.subTest(id_type=type(bad_id).__name__), self.assertRaises(ValueError):
                verify_website_review(snapshot(native_review(user=user(bad_id))), nomination())
        with self.assertRaises(ValueError):
            verify_website_review(snapshot(native_review()), nomination(str(REVIEWER_ID)))


if __name__ == "__main__":
    unittest.main()
