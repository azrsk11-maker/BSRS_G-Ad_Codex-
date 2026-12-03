"""Build a synthetic-only review fixture for Google Ads online conversions."""

from datetime import datetime
import re


ACCOUNT = "5730384686"
WEBSITE_ACTION = "7873290954"
REVIEW_ROUTES = frozenset({"/off-plan-dubai-de-de/", "/off-plan-dubai-en-de/", "/off-plan-dubai-en-fr/"})
FIELDS = frozenset({
    "route", "transaction_id", "gclid", "accepted_at_utc", "backend_ads_consent_at_acceptance",
    "backend_ads_consent_current", "personalization_allowed", "browser_conversion_status",
})
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
FIXTURE_TRANSACTION = re.compile(r"fixture-txn-[A-Za-z0-9_-]{1,64}")
FIXTURE_GCLID = re.compile(r"fixture-gclid-[A-Za-z0-9_-]{1,64}")


def build_validation_fixture(row):
    """Project one fictional eligible receipt into the documented validate-only body."""
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError("Expected only the synthetic fixture fields")
    if not isinstance(row["route"], str) or row["route"] not in REVIEW_ROUTES:
        raise ValueError("Route is outside this three-route design review")
    if (row["backend_ads_consent_at_acceptance"] is not True or row["backend_ads_consent_current"] is not True
            or row["personalization_allowed"] is not False):
        raise ValueError("A separate backend disclosure grant must persist and personalization must be denied")
    if row["browser_conversion_status"] != "ABSENT":
        raise ValueError("A known absence of a browser conversion is required")

    transaction_id, gclid, accepted_at = row["transaction_id"], row["gclid"], row["accepted_at_utc"]
    if not all(isinstance(value, str) and pattern.fullmatch(value) for value, pattern in (
        (transaction_id, FIXTURE_TRANSACTION), (gclid, FIXTURE_GCLID), (accepted_at, UTC),
    )):
        raise ValueError("Use marked fictional identifiers and an exact UTC timestamp")
    datetime.strptime(accepted_at, "%Y-%m-%dT%H:%M:%SZ")

    return {
        "destinations": [{
            "operatingAccount": {"accountType": "GOOGLE_ADS", "accountId": ACCOUNT},
            "loginAccount": {"accountType": "GOOGLE_ADS", "accountId": ACCOUNT},
            "productDestinationId": WEBSITE_ACTION,
        }],
        "events": [{
            "eventTimestamp": accepted_at,
            "transactionId": transaction_id,
            "eventSource": "WEB",
            "adIdentifiers": {"gclid": gclid},
            "consent": {"adUserData": "CONSENT_GRANTED", "adPersonalization": "CONSENT_DENIED"},
        }],
        "validateOnly": True,
    }
