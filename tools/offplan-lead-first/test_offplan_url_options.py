"""Exercise static Search URL configuration with synthetic readbacks."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_offplan_url_options as check
import test_offplan_ad_destinations as ad_fixture
from test_offplan_activation_scope import pin, utc


class OffplanUrlOptionTest(TestCase):
    def setUp(self):
        fixture = ad_fixture.AdDestinationReadbackTest()
        fixture.setUp()
        self.scope, self.review, self.configured = fixture.scope, fixture.review, fixture.verify()
        self.start = utc("19:00:00")
        self.now = check.capture_time(utc("19:05:00"))
        self.capture = {
            "schema": check.SCHEMA, "source": check.SOURCE, "account_id": self.review["account_id"],
            "configured_sha256": pin(self.configured), "changes_made": False,
            "started_at_utc": utc("19:03:00"), "completed_at_utc": utc("19:04:00"),
            "customer": {"tracking_url_template": "", "final_url_suffix": "", "auto_tagging_enabled": True},
            "campaigns": {}, "groups": {}, "ads": {}, "positive_keyword_views": {},
        }
        for row in self.review["ads"]:
            campaign, group, ad = (row[field] for field in ("campaign_id", "ad_group_id", "ad_id"))
            self.capture["campaigns"][campaign] = {**deepcopy(check.OPTIONS), "ai_max_enabled": False}
            self.capture["groups"][group] = {**deepcopy(check.OPTIONS), "campaign_id": campaign,
                                               "type": "SEARCH_STANDARD"}
            self.capture["ads"][ad] = {**deepcopy(check.OPTIONS), "ad_group_id": group,
                                         "type": "RESPONSIVE_SEARCH_AD"}
            self.capture["positive_keyword_views"][group] = {
                "campaign_id": campaign, "ad_group_id": group, "criterion_type": "KEYWORD", "negative": False,
                "statuses": check.AD_STATUSES.copy(), "other_filters": [], "total": 2,
                "rows": {"123": {**deepcopy(check.OPTIONS | check.KEYWORD_URLS), "status": "Paused"},
                         "124": {**dict.fromkeys(check.OPTIONS | check.KEYWORD_URLS), "status": "Removed"}},
            }
        self.group = next(iter(self.capture["groups"]))

    def verify(self, capture=None, configured=None, **kwargs):
        capture = self.capture if capture is None else capture
        configured = self.configured if configured is None else configured
        return check.verify(capture, configured, self.review, self.scope, self.start, capture_sha256=pin(capture),
                            configured_sha256=pin(configured), review_sha256=pin(self.review),
                            scope_sha256=pin(self.scope), now=self.now, **kwargs)

    def keyword_review_inputs(self, *, locales=False):
        capture = deepcopy(self.capture)
        schema = check.LOCALE_KEYWORD_REVIEW_SCHEMA if locales else check.KEYWORD_REVIEW_SCHEMA
        keyword_review = {"schema": schema, "account_id": capture["account_id"],
                          "scope_sha256": pin(self.scope), "groups": {}}
        ad_locales = {row["ad_group_id"]: row["locale"] for row in self.review["ads"]}
        for group, view in capture["positive_keyword_views"].items():
            view["rows"]["123"].update(text="synthetic property search", match_type="EXACT")
            view["rows"]["124"].update(text="synthetic retired search", match_type="BROAD")
            keyword_review["groups"][group] = {
                "campaign_id": view["campaign_id"],
                "criteria": {"123": {"text": "synthetic property search", "match_type": "EXACT", "status": "Paused"}},
            }
            if locales:
                keyword_review["groups"][group]["locale"] = ad_locales[group]
        capture.update(schema=check.SCHEMA_V2, keyword_review_sha256=pin(keyword_review))
        return capture, keyword_review

    def test_locale_review_matches_exact_english_and_german_routes(self):
        capture, keywords = self.keyword_review_inputs(locales=True)
        result = self.verify(capture, keyword_review=keywords, keyword_review_sha256=pin(keywords))
        self.assertIs(result["reviewed_positive_keyword_locales_matched"], True)
        german = next(placement for placement in keywords["groups"].values() if placement["locale"] == "de-DE")
        german["locale"] = "en-DE"
        capture["keyword_review_sha256"] = pin(keywords)
        with self.assertRaisesRegex(ValueError, "keyword group locale"):
            self.verify(capture, keyword_review=keywords, keyword_review_sha256=pin(keywords))

    def test_locale_review_holds_a_group_with_mixed_ad_languages(self):
        english, german = self.review["ads"][1:]
        mixed = dict(english, ad_id="990000000099", ad_group_id=german["ad_group_id"])
        self.review["ads"].append(mixed)
        configured = dict(self.configured, review_sha256=pin(self.review),
                          reviewed_ads_matched=len(self.review["ads"]))
        self.capture["configured_sha256"] = pin(configured)
        self.capture["ads"][mixed["ad_id"]] = deepcopy(self.capture["ads"][german["ad_id"]])
        capture, legacy = self.keyword_review_inputs()
        result = self.verify(capture, configured, keyword_review=legacy, keyword_review_sha256=pin(legacy))
        self.assertNotIn("reviewed_positive_keyword_locales_matched", result)
        capture, keywords = self.keyword_review_inputs(locales=True)
        with self.assertRaisesRegex(ValueError, "keyword group locale"):
            self.verify(capture, configured, keyword_review=keywords, keyword_review_sha256=pin(keywords))

    def test_matches_blank_options_with_native_auto_tagging_recorded_separately(self):
        result = self.verify()
        self.assertEqual(result["status"], "MATCHED_OFFPLAN_STATIC_URL_OPTIONS")
        self.assertEqual(result["nonremoved_positive_keywords_compared"], 3)
        self.assertEqual(result["configured_sha256"], pin(self.configured))
        self.assertIs(result["account_auto_tagging_enabled"], True)
        self.assertNotIn("keyword_review_sha256", result)
        self.assertNotIn("reviewed_positive_keyword_roster_matched", result)
        for flag in ("inherited_sitelinks_verified", "actual_destination_delivery_verified",
                     "hosted_measurement_verified", "launch_authorized"):
            self.assertIs(result[flag], False)
        self.capture["customer"]["auto_tagging_enabled"] = False
        self.assertIs(self.verify()["account_auto_tagging_enabled"], False)

    def test_holds_overrides_at_each_hierarchy_level(self):
        for collection, field, value in (
            ("customer", "tracking_url_template", "https://tracker.invalid/?u={lpurl}"),
            ("campaigns", "final_url_suffix", "next=/enquire/resale/"),
            ("groups", "url_custom_parameters", [{"key": "redirect", "value": "example.invalid"}]),
            ("ads", "tracking_url_template", "{lpurl}"),
        ):
            with self.subTest(collection=collection, field=field):
                capture = deepcopy(self.capture)
                row = capture[collection] if collection == "customer" else next(iter(capture[collection].values()))
                row[field] = value
                with self.assertRaisesRegex(ValueError, field):
                    self.verify(capture)
        for field, value in (("final_urls", ["https://example.invalid/"]), ("final_mobile_urls", None),
                             ("final_url_suffix", "source=foo"), ("tracking_url_template", "{lpurl}")):
            with self.subTest(field=field):
                capture = deepcopy(self.capture)
                keyword = capture["positive_keyword_views"][self.group]["rows"]["123"]
                keyword.update(status="Enabled", **{field: value})
                with self.assertRaisesRegex(ValueError, f"Positive keyword.*{field}"):
                    self.verify(capture)

    def test_holds_missing_disabled_or_differently_typed_scope(self):
        for collection in ("campaigns", "groups", "ads", "positive_keyword_views"):
            with self.subTest(collection=collection):
                capture = deepcopy(self.capture)
                capture[collection].pop(next(iter(capture[collection])))
                with self.assertRaisesRegex(ValueError, "scope|complete positive keyword"):
                    self.verify(capture)
        for collection, field, value in (("campaigns", "ai_max_enabled", True),
                                          ("groups", "type", "SEARCH_DYNAMIC_ADS"), ("ads", "type", "TEXT_AD")):
            with self.subTest(collection=collection, value=value):
                capture = deepcopy(self.capture)
                next(iter(capture[collection].values()))[field] = value
                with self.assertRaisesRegex(ValueError, "type or AI Max setting differs"):
                    self.verify(capture)

    def test_holds_keyword_views_with_filters_count_drift_and_unknown_fields(self):
        for field, value in (("total", True), ("total", 3), ("negative", True), ("statuses", ["Paused"]),
                             ("other_filters", ["impressions > 0"])):
            with self.subTest(field=field, value=value):
                capture = deepcopy(self.capture)
                capture["positive_keyword_views"][self.group][field] = value
                with self.assertRaisesRegex(ValueError, "total|all-status"):
                    self.verify(capture)
        del self.capture["positive_keyword_views"][self.group]["rows"]["123"]["final_urls"]
        with self.assertRaisesRegex(ValueError, "Incomplete keyword URL fields"):
            self.verify()

    def test_holds_substituted_keyword_view_for_a_sibling_group(self):
        first, second = [ad["ad_group_id"] for ad in self.review["ads"] if ad["country"] == "DE"]
        views = self.capture["positive_keyword_views"]
        views[first] = deepcopy(views[second])
        with self.assertRaisesRegex(ValueError, "different group or campaign"):
            self.verify()

    def test_matches_v2_reviewed_criteria_with_retired_rows(self):
        capture, keyword_review = self.keyword_review_inputs()
        result = self.verify(capture, keyword_review=keyword_review, keyword_review_sha256=pin(keyword_review))
        self.assertEqual(result["status"], "MATCHED_OFFPLAN_STATIC_URL_OPTIONS")
        self.assertEqual(result["nonremoved_positive_keywords_compared"], 3)
        self.assertEqual(result["keyword_review_sha256"], pin(keyword_review))
        self.assertIs(result["reviewed_positive_keyword_roster_matched"], True)
        self.assertIs(result["launch_authorized"], False)

    def test_holds_v2_missing_substituted_or_changed_criteria(self):
        capture, keyword_review = self.keyword_review_inputs()
        kwargs = {"keyword_review": keyword_review, "keyword_review_sha256": pin(keyword_review)}
        for replacement in ({}, {"999": capture["positive_keyword_views"][self.group]["rows"]["123"]}):
            with self.subTest(criterion_ids=list(replacement)):
                changed = deepcopy(capture)
                changed["positive_keyword_views"][self.group].update(total=len(replacement), rows=replacement)
                with self.assertRaisesRegex(ValueError, "positive keyword IDs"):
                    self.verify(changed, **kwargs)
        for field, value in (("text", "Synthetic property search"), ("match_type", "PHRASE"),
                             ("status", "Enabled"), ("status", "Removed"),
                             ("final_mobile_urls", ["https://example.invalid/"])):
            with self.subTest(field=field, value=value):
                changed = deepcopy(capture)
                changed["positive_keyword_views"][self.group]["rows"]["123"][field] = value
                with self.assertRaisesRegex(ValueError, "positive keyword IDs|Positive keyword.*final_mobile_urls"):
                    self.verify(changed, **kwargs)

    def test_v2_requires_an_exact_nonempty_keyword_review_and_matching_pin(self):
        capture, keyword_review = self.keyword_review_inputs()
        with self.assertRaisesRegex(ValueError, "pinned positive keyword review"):
            self.verify(capture)
        with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
            self.verify(capture, keyword_review=keyword_review, keyword_review_sha256="a" * 64)
        with self.assertRaisesRegex(ValueError, "account or scope binding"):
            crossed_review = dict(keyword_review, scope_sha256="a" * 64)
            self.verify(dict(capture, keyword_review_sha256=pin(crossed_review)),
                        keyword_review=crossed_review, keyword_review_sha256=pin(crossed_review))
        for mutation, message in (("missing_group", "exactly the selected groups"),
                                  ("no_criteria", "nonempty reviewed positive keyword roster"),
                                  ("broad_match", "Exact or Phrase match")):
            with self.subTest(mutation=mutation):
                changed = deepcopy(keyword_review)
                placement = changed["groups"][self.group]
                if mutation == "missing_group":
                    del changed["groups"][self.group]
                elif mutation == "no_criteria":
                    placement["criteria"].clear()
                else:
                    placement["criteria"]["123"]["match_type"] = "BROAD"
                with self.assertRaisesRegex(ValueError, message):
                    self.verify(dict(capture, keyword_review_sha256=pin(changed)),
                                keyword_review=changed, keyword_review_sha256=pin(changed))

    def test_holds_different_receipt_and_out_of_window_or_non_readonly_capture(self):
        for key, value in (("review_sha256", "a" * 64), ("account_id", "999-999-9999"),
                           ("capture_sha256", "unknown"), ("staged_sha256", None)):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "exact reviewed scope"):
                    self.verify(configured=dict(self.configured, **{key: value}))
        for value in (None, utc("18:59:59"), utc("19:03:01")):
            configured = dict(self.configured, latest_ad_readback_utc=value)
            with self.subTest(ad_time=value):
                with self.assertRaisesRegex(ValueError, "timestamp in UTC|verification window"):
                    self.verify(dict(self.capture, configured_sha256=pin(configured)), configured)
        configured = dict(self.configured, not_before_utc=utc("18:00:00"))
        with self.assertRaisesRegex(ValueError, "different verification window"):
            self.verify(dict(self.capture, configured_sha256=pin(configured)), configured)
        for changes in ({"configured_sha256": "b" * 64}, {"changes_made": True},
                        {"completed_at_utc": utc("19:07:00")}, {"started_at_utc": utc("18:59:59")}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "binding differs|verification window"):
                    self.verify(dict(self.capture, **changes))

    def test_cli_pins_exact_file_bytes(self):
        with TemporaryDirectory() as root:
            args = ["check", "--not-before", self.start]
            for key in ("capture", "configured", "review", "scope"):
                document = getattr(self, key)
                path = Path(root) / f"{key}.json"
                path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
                digest = sha256(path.read_bytes()).hexdigest()
                if key == "capture":
                    args.extend((str(path), digest))
                else:
                    args.extend((f"--{key}", str(path), f"--{key}-sha256", digest))
            with patch("sys.argv", args), patch.object(check, "datetime") as clock, redirect_stdout(StringIO()) as output:
                clock.now.return_value = self.now
                self.assertEqual(check.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "MATCHED_OFFPLAN_STATIC_URL_OPTIONS")
            capture = Path(root) / "capture.json"
            capture.write_text(capture.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 1)
            self.assertEqual(json.loads(output.getvalue())["status"], "HOLD")

    def test_cli_requires_matching_bytes_for_keyword_review(self):
        capture, keyword_review = self.keyword_review_inputs()
        with TemporaryDirectory() as root:
            args = ["check", "--not-before", self.start]
            for key, document in (("capture", capture), ("configured", self.configured), ("review", self.review),
                                  ("scope", self.scope), ("keyword-review", keyword_review)):
                path = Path(root) / f"{key}.json"
                path.write_bytes(json.dumps(document, sort_keys=True).encode("utf-8"))
                if key == "capture":
                    args.extend((str(path), pin(document)))
                else:
                    args.extend((f"--{key}", str(path), f"--{key}-sha256", pin(document)))
            with patch("sys.argv", args), patch.object(check, "datetime") as clock, redirect_stdout(StringIO()) as output:
                clock.now.return_value = self.now
                self.assertEqual(check.main(), 0)
            self.assertIs(json.loads(output.getvalue())["reviewed_positive_keyword_roster_matched"], True)

            with patch("sys.argv", args[:-2]), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 1)
            self.assertEqual(json.loads(output.getvalue())["reason"], "Keyword review path and SHA-256 must be supplied together")

            review_file = Path(root) / "keyword-review.json"
            review_file.write_bytes(review_file.read_bytes() + b"\n")
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(check.main(), 1)
            self.assertEqual(json.loads(output.getvalue())["reason"], "Capture size or SHA-256 mismatch")
