"""Validate offline captures of complete Google Ads REST v26 Search results."""

import re


SEARCH_URL = re.compile(r"https://googleads\.googleapis\.com/v26/customers/[0-9]+/googleAds:search")
SELECT_FIELDS = re.compile(r"\s*SELECT\s+(.+?)\s+FROM\s+", re.IGNORECASE | re.DOTALL)
RESPONSE_FIELDS = {
    "fieldMask", "metricAttributes", "nextPageToken", "queryResourceConsumption",
    "results", "summaryRow", "totalResultsCount",
}


def search_request(owner, resource, fields, condition, attributed=()):
    select = ", ".join([*(f"{resource}.{field}" for field in fields), *attributed])
    query = f"SELECT {select} FROM {resource} WHERE {condition}"
    return {"method": "POST", "url": f"https://googleads.googleapis.com/v26/customers/{owner}/googleAds:search",
            "body": {"query": query, "searchSettings": {"returnTotalResultsCount": True}}}


def _request_body(request):
    if (not isinstance(request, dict) or request.keys() != {"method", "url", "body"}
            or request["method"] != "POST" or not isinstance(request["url"], str)
            or not SEARCH_URL.fullmatch(request["url"])):
        raise ValueError("Expected a Google Ads REST v26 Search request")
    body = request["body"]
    if (not isinstance(body, dict) or body.keys() != {"query", "searchSettings"}
            or not isinstance(body["query"], str) or not body["query"].strip()):
        raise ValueError("Expected an exact initial Search request body")
    settings = body["searchSettings"]
    if (not isinstance(settings, dict) or settings.keys() != {"returnTotalResultsCount"}
            or settings["returnTotalResultsCount"] is not True):
        raise ValueError("Search request must explicitly ask for the total result count")
    return body


def _mask_matches(mask, query):
    if not isinstance(mask, str) or not mask.strip():
        return False
    select = SELECT_FIELDS.match(query)
    if select is None:
        return False
    fields = [field.strip().lower() for field in select[1].split(",")]
    paths = [re.sub(r"([A-Z])", r"_\1", path.strip()).lower() for path in mask.split(",")]
    # ProtoJSON field masks can omit an underscore before a digit.
    digit_separator = re.compile(r"_(?=[0-9])")
    fields = [digit_separator.sub("", field) for field in fields]
    paths = [digit_separator.sub("", path) for path in paths]
    return len(fields) == len(set(fields)) and sorted(fields) == sorted(paths)


def _result_count(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        value = int(value)
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("Search totalResultsCount must be a nonnegative int64")
    return value


def complete_rows(pages, request, *, require_field_mask=False) -> list:
    """Return rows in capture order after verifying the exact request and every page."""
    body = _request_body(request)
    if not isinstance(pages, list) or not pages:
        raise ValueError("Expected at least one captured Search page")

    rows = []
    total = None
    next_token = ""
    seen_tokens = set()
    for number, page in enumerate(pages, 1):
        if not isinstance(page, dict) or page.keys() != {"request", "http_status", "response"}:
            raise ValueError(f"Search page {number} has an invalid capture envelope")
        if type(page["http_status"]) is not int or page["http_status"] != 200:
            raise ValueError(f"Search page {number} must have HTTP status 200")
        if number > 1 and not next_token:
            raise ValueError(f"Unexpected Search page {number} after the terminal page")
        expected = request
        if next_token:
            expected = {**request, "body": {**body, "pageToken": next_token}}
        captured = page["request"]
        if (captured != expected
                or captured["body"]["searchSettings"]["returnTotalResultsCount"] is not True):
            raise ValueError(f"Search page {number} request differs from the expected request or page token")

        response = page["response"]
        if not isinstance(response, dict) or response.keys() - RESPONSE_FIELDS:
            raise ValueError(f"Search page {number} has an invalid REST response object")
        next_token = response.get("nextPageToken", "")
        if not isinstance(next_token, str) or (next_token and not next_token.strip()):
            raise ValueError(f"Search page {number} has an invalid next page token")
        if next_token:
            if next_token in seen_tokens:
                raise ValueError(f"Search page {number} repeats a pagination token")
            seen_tokens.add(next_token)

        results = response.get("results", [])
        if not isinstance(results, list) or any(not isinstance(row, dict) for row in results):
            raise ValueError(f"Search page {number} results must be an array of objects")
        has_mask = "fieldMask" in response
        if require_field_mask and not has_mask:
            raise ValueError(f"Search page {number} is missing the requested field mask")
        if has_mask and not _mask_matches(response["fieldMask"], body["query"]):
            raise ValueError(f"Search page {number} field mask differs from the requested fields")

        single_empty_page = len(pages) == 1 and not results and not next_token
        if "totalResultsCount" in response:
            page_total = _result_count(response["totalResultsCount"])
        elif single_empty_page and has_mask:
            # ProtoJSON may omit both the zero count and the empty repeated results.
            page_total = 0
        else:
            raise ValueError(f"Search page {number} is missing totalResultsCount")
        if "results" not in response and not (single_empty_page and page_total == 0):
            raise ValueError(f"Search page {number} is missing its results array")
        if total is not None and total != page_total:
            raise ValueError(f"Search page {number} reports a different totalResultsCount")
        total = page_total
        rows.extend(results)

    if next_token:
        raise ValueError("Search pagination is incomplete because a next page is missing")
    if len(rows) != total:
        raise ValueError("Search row count does not match totalResultsCount")
    return rows
