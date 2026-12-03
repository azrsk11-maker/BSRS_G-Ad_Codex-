"""Synthetic offline REST captures. No fixtures are sent to Google."""

from copy import deepcopy
import unittest

from ads_search_pages import complete_rows


REQUEST = {
    "method": "POST",
    "url": "https://googleads.googleapis.com/v26/customers/1234567890/googleAds:search",
    "body": {
        "query": (
            "SELECT campaign.id, campaign.geo_target_type_setting.positive_geo_target_type "
            "FROM campaign ORDER BY campaign.id"
        ),
        "searchSettings": {"returnTotalResultsCount": True},
    },
}
MASK = "campaign.id,campaign.geoTargetTypeSetting.positiveGeoTargetType"
GA4_REQUEST = {
    **REQUEST,
    "body": {
        **REQUEST["body"],
        "query": (
            "SELECT conversion_action.id, conversion_action.google_analytics_4_settings.property_id "
            "FROM conversion_action"
        ),
    },
}
FIRST_ROW = {"campaign": {"id": "101"}}
SECOND_ROW = {"campaign": {"id": "102"}}
TOKEN = "synthetic-page-token"


def page(response, *, token=None, request=REQUEST):
    request = deepcopy(request)
    if token is not None:
        request["body"]["pageToken"] = token
    return {"request": request, "http_status": 200, "response": response}


class AdsSearchPagesTest(unittest.TestCase):
    def setUp(self):
        self.first = page({
            "results": [FIRST_ROW], "totalResultsCount": "2", "fieldMask": MASK,
            "nextPageToken": TOKEN,
        })
        self.second = page({
            "results": [SECOND_ROW], "totalResultsCount": 2,
            "fieldMask": "campaign.geo_target_type_setting.positive_geo_target_type,campaign.id",
        }, token=TOKEN)

    def test_complete_chain_preserves_order_and_inputs(self):
        pages = [self.first, self.second]
        before = deepcopy(pages)
        self.assertEqual(complete_rows(pages, REQUEST), [FIRST_ROW, SECOND_ROW])
        self.assertEqual(pages, before)

    def test_empty_response_requires_a_zero_count_or_matching_mask(self):
        for response in (
            {"results": [], "totalResultsCount": "0"},
            {"totalResultsCount": 0},
            {"fieldMask": MASK, "results": [], "nextPageToken": ""},
            {"fieldMask": MASK},
        ):
            with self.subTest(response=response):
                self.assertEqual(complete_rows([page(response)], REQUEST), [])
        for response in ({}, {"results": []}):
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, "missing totalResultsCount"):
                complete_rows([page(response)], REQUEST)
        for mask in ("", "campaign.id", "campaign.id,campaign.name"):
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, "field mask"):
                complete_rows([page({"fieldMask": mask})], REQUEST)

    def test_mask_matches_ga4_digits_in_camel_and_underscore_forms(self):
        for mask in (
            "conversionAction.id,conversionAction.googleAnalytics4Settings.propertyId",
            "conversionAction.googleAnalytics_4Settings.propertyId,conversionAction.id",
            "conversion_action.id,conversion_action.google_analytics_4_settings.property_id",
        ):
            with self.subTest(mask=mask):
                capture = page({"fieldMask": mask}, request=GA4_REQUEST)
                self.assertEqual(complete_rows([capture], GA4_REQUEST, require_field_mask=True), [])

    def test_mask_rejects_collisions_after_digit_separator_normalization(self):
        colliding_request = deepcopy(GA4_REQUEST)
        colliding_request["body"]["query"] = (
            "SELECT conversion_action.google_analytics_4_settings.property_id, "
            "conversion_action.google_analytics4_settings.property_id FROM conversion_action"
        )
        mask = (
            "conversionAction.googleAnalytics4Settings.propertyId,"
            "conversionAction.googleAnalytics_4Settings.propertyId"
        )
        for request in (GA4_REQUEST, colliding_request):
            with self.subTest(request=request), self.assertRaisesRegex(ValueError, "field mask"):
                capture = page({"fieldMask": mask}, request=request)
                complete_rows([capture], request, require_field_mask=True)

    def test_missing_total_fails_on_populated_or_multiple_pages(self):
        with self.assertRaisesRegex(ValueError, "missing totalResultsCount"):
            complete_rows([page({"results": [FIRST_ROW], "fieldMask": MASK})], REQUEST)
        self.second["response"] = {"results": [], "fieldMask": MASK}
        with self.assertRaisesRegex(ValueError, "missing totalResultsCount"):
            complete_rows([self.first, self.second], REQUEST)

    def test_totals_must_match_each_other_and_the_final_row_count(self):
        self.second["response"]["totalResultsCount"] = 3
        with self.assertRaisesRegex(ValueError, "different totalResultsCount"):
            complete_rows([self.first, self.second], REQUEST)
        self.first["response"]["totalResultsCount"] = 3
        with self.assertRaisesRegex(ValueError, "row count"):
            complete_rows([self.first, self.second], REQUEST)

    def test_totals_must_be_nonnegative_int64(self):
        for count in (None, True, -1, 0.0, "", "0.0", " 0", "٠", 2**63, str(2**63)):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "nonnegative int64"):
                complete_rows([page({"results": [], "totalResultsCount": count})], REQUEST)

    def test_chain_rejects_missing_extra_reordered_and_looped_pages(self):
        for pages, message in (
            ([], "at least one"),
            ([self.first], "incomplete"),
            ([self.second, self.first], "expected request or page token"),
            ([self.first, self.second, page({"totalResultsCount": 2})], "after the terminal page"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                complete_rows(pages, REQUEST)
        self.second["response"]["nextPageToken"] = TOKEN
        with self.assertRaisesRegex(ValueError, "repeats") as error:
            complete_rows([self.first, self.second], REQUEST)
        self.assertNotIn(TOKEN, str(error.exception))

    def test_exact_request_capture_requires_same_method_url_query_settings_and_token(self):
        for change in (
            {"method": "GET"},
            {"url": REQUEST["url"].replace("1234567890", "1234567891")},
            {"body": {**REQUEST["body"], "query": REQUEST["body"]["query"] + " "}},
            {"body": {**REQUEST["body"], "searchSettings": {"returnTotalResultsCount": 1}}},
            {"body": {**REQUEST["body"], "pageToken": TOKEN + "-different"}},
        ):
            captured = deepcopy(self.second)
            captured["request"].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "expected request") as error:
                complete_rows([self.first, captured], REQUEST)
            self.assertNotIn(TOKEN, str(error.exception))

    def test_malformed_response_or_unsuccessful_http_is_rejected(self):
        for response in (
            [],
            {"error": {}, "fieldMask": MASK},
            {"nextPageToken": None, "totalResultsCount": 0},
            {"results": None, "totalResultsCount": 0},
            {"results": ["invalid row"], "totalResultsCount": 1},
            {"totalResultsCount": 1},
        ):
            with self.subTest(response=response), self.assertRaises(ValueError):
                complete_rows([page(response)], REQUEST)
        capture = page({"fieldMask": MASK})
        capture["http_status"] = 403
        with self.assertRaisesRegex(ValueError, "HTTP status 200"):
            complete_rows([capture], REQUEST)


if __name__ == "__main__":
    unittest.main()
