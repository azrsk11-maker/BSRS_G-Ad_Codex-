"""Exercise the reviewed keyword transitions with synthetic Ads evidence."""

from copy import deepcopy
from unittest import TestCase

from release_review_keyword_state import (
    ADS_KEYWORD_STATE_INVALID, ADS_KEYWORD_STATE_WINDOW_INVALID, ENABLEMENT_SCHEMA, SNAPSHOT_SCHEMA,
    SNAPSHOT_SOURCE, observation_time, verify_keyword_state,
)


ACCOUNT = "000-000-0000"
SCOPE_PIN = "a" * 64
REVIEW_PIN = "b" * 64
BASELINE_TIME = "2026-12-03T06:00:30.757Z"
SERVING_TIME = "2026-12-03T06:10:45.123Z"
ROLLBACK_TIME = "2026-12-03T06:15:00Z"
SELECTED = {"10": "100"}


def snapshot(observed=BASELINE_TIME):
    by_group = {
        "10": {
            "101": {"text": "approved off-plan query", "match_type": "EXACT", "status": "Paused"},
            "102": {"text": "held query", "match_type": "PHRASE", "status": "Paused"},
            "103": {"text": "removed query", "match_type": "BROAD", "status": "Removed"},
        },
        "11": {"104": {"text": "sibling query", "match_type": "BROAD", "status": "Enabled"}},
        "12": {},
    }
    return {"schema": SNAPSHOT_SCHEMA, "source": SNAPSHOT_SOURCE, "account_id": ACCOUNT, "scope_sha256": SCOPE_PIN,
            "captured_at_utc": observed, "groups": {
                group: {"campaign_id": "100", "statuses": ["Enabled", "Paused", "Removed"],
                        "other_filters": [], "total": len(rows), "rows": rows}
                for group, rows in by_group.items()
            }}


def evidence():
    baseline = snapshot()
    enablement = {"schema": ENABLEMENT_SCHEMA, "account_id": ACCOUNT, "scope_sha256": SCOPE_PIN,
                  "keyword_review_sha256": REVIEW_PIN,
                  "groups": {"10": {"campaign_id": "100", "enabled_criterion_ids": ["101"]}}}
    review = {"schema": "bsre.offplan.positive-keyword-review.v2", "account_id": ACCOUNT, "scope_sha256": SCOPE_PIN,
              "groups": {"10": {"campaign_id": "100", "locale": "en-AE", "criteria": {
                  key: deepcopy(row) for key, row in baseline["groups"]["10"]["rows"].items() if row["status"] == "Paused"
              }}}}
    children = {"AE": {"account_id": ACCOUNT, "view": {"campaign_id": "100"}, "view_total": 3,
                       "ad_groups": [{"campaign_id": "100", "ad_group_id": group} for group in ("10", "11", "12")]}}
    return baseline, enablement, review, children


class KeywordStateTests(TestCase):
    def setUp(self):
        self.baseline, self.enablement, self.review, self.children = evidence()
        self.serving = snapshot(SERVING_TIME)
        self.serving["groups"]["10"]["rows"]["101"]["status"] = "Enabled"

    def verify(self, stage, current=None, *, start=None, end="2026-12-03 06:20:00 UTC"):
        if start is None:
            start = "2026-12-03 06:00:00 UTC" if stage == "staged" else "2026-12-03 06:10:00 UTC"
        return verify_keyword_state(stage, self.baseline, current, self.enablement, self.review, account_id=ACCOUNT,
                                    scope_sha256=SCOPE_PIN, review_sha256=REVIEW_PIN, children=self.children,
                                    selected=SELECTED, not_before=observation_time(start), now=observation_time(end))

    def test_exact_states_across_all_stages_preserve_observed_sibling_and_removed_rows(self):
        self.assertEqual(self.verify("staged"), observation_time(BASELINE_TIME))
        self.assertEqual(self.verify("serving", self.serving), observation_time(SERVING_TIME))
        self.assertEqual(self.verify("rollback", snapshot(ROLLBACK_TIME)), observation_time(ROLLBACK_TIME))
        self.assertEqual(self.baseline, snapshot())

    def test_serving_rejects_a_held_enablement_or_a_missing_approved_enablement(self):
        for criterion, state in (("101", "Paused"), ("102", "Enabled")):
            with self.subTest(criterion=criterion):
                capture = deepcopy(self.serving)
                capture["groups"]["10"]["rows"][criterion]["status"] = state
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                    self.verify("serving", capture)

    def test_serving_rejects_changed_sibling_content_removed_ids_or_incomplete_views(self):
        sibling_status = deepcopy(self.serving)
        sibling_status["groups"]["11"]["rows"]["104"]["status"] = "Paused"
        sibling_match = deepcopy(self.serving)
        sibling_match["groups"]["11"]["rows"]["104"]["match_type"] = "PHRASE"
        removed_id = deepcopy(self.serving)
        removed_id["groups"]["10"]["rows"].pop("103")
        removed_id["groups"]["10"]["total"] -= 1
        empty_view = deepcopy(self.serving)
        empty_view["groups"].pop("12")
        for capture in (sibling_status, sibling_match, removed_id, empty_view):
            with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                self.verify("serving", capture)

    def test_rollback_matches_original_observed_states(self):
        for group, criterion, status in (("10", "101", "Enabled"), ("10", "102", "Enabled"), ("11", "104", "Paused")):
            with self.subTest(group=group, criterion=criterion):
                capture = snapshot(ROLLBACK_TIME)
                capture["groups"][group]["rows"][criterion]["status"] = status
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                    self.verify("rollback", capture)

    def test_staged_decisions_are_nonempty_unique_exactly_bound_and_not_removed(self):
        for ids in ([], ["101", "101"], ["103"], ["104"], ["0"], [101]):
            with self.subTest(ids=ids):
                self.enablement["groups"]["10"]["enabled_criterion_ids"] = ids
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                    self.verify("staged")
        self.enablement["groups"]["10"]["enabled_criterion_ids"] = ["101"]
        self.enablement["keyword_review_sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("staged")

    def test_staged_roster_must_match_review_and_selected_baseline_must_be_paused(self):
        self.review["schema"] = "unknown"
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("staged")
        _, _, self.review, _ = evidence()
        self.review["groups"]["10"]["criteria"]["102"]["text"] = "another query"
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("staged")
        _, self.enablement, self.review, _ = evidence()
        self.baseline["groups"]["10"]["rows"]["101"]["status"] = "Enabled"
        self.review["groups"]["10"]["criteria"]["101"]["status"] = "Enabled"
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("staged")

    def test_snapshot_requires_exact_provider_scope_filters_and_integer_count(self):
        for field, value in (("campaign_id", "200"), ("other_filters", ["Enabled"]), ("total", True),
                             ("statuses", ["Enabled", "Paused"])):
            with self.subTest(field=field):
                capture = deepcopy(self.serving)
                capture["groups"]["11"][field] = value
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                    self.verify("serving", capture)

    def test_staged_child_roster_requires_complete_unique_campaign_group_pairs(self):
        for field, value in (("ad_group_id", "10"), ("campaign_id", "200")):
            with self.subTest(field=field):
                _, _, _, self.children = evidence()
                self.children["AE"]["ad_groups"][1][field] = value
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
                    self.verify("staged")
        _, _, _, self.children = evidence()
        self.children["AE"]["ad_groups"].pop()
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("staged")

    def test_window_preserves_milliseconds_and_rejects_stale_or_future_evidence(self):
        for stage, current, start, end in (
            ("staged", None, "2026-12-03T06:00:30.758Z", "2026-12-03 06:20:00 UTC"),
            ("serving", self.serving, BASELINE_TIME, "2026-12-03 06:20:00 UTC"),
            ("serving", self.serving, "2026-12-03T06:10:45.124Z", "2026-12-03 06:20:00 UTC"),
            ("serving", self.serving, "2026-12-03 06:10:00 UTC", "2026-12-03T06:10:45.122Z"),
            ("rollback", snapshot(ROLLBACK_TIME), "2026-12-03 06:16:00 UTC", "2026-12-03 06:20:00 UTC"),
        ):
            with self.subTest(stage=stage, start=start, end=end):
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_WINDOW_INVALID):
                    self.verify(stage, current, start=start, end=end)

    def test_missing_transition_snapshot_or_invalid_timestamp_holds(self):
        with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_INVALID):
            self.verify("serving")
        for value in (None, "2026-12-03 06:00:30", "2026-12-03T06:00:30+01:00", "2026-12-03T06:00:30.7572Z"):
            with self.subTest(value=value):
                self.baseline["captured_at_utc"] = value
                with self.assertRaisesRegex(ValueError, ADS_KEYWORD_STATE_WINDOW_INVALID):
                    self.verify("staged")
