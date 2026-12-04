"""Match the reviewed transport projection to the original private browser capture."""

from check_ads_settings_readback import require
from check_hosted_native_routes import LOCALES, SITE, UAE, digest
from release_review_common import STRICT_RELEASES, WITHDRAWAL_REVIEW_RELEASE


def grant_documents(path):
    suffix = "uae" if path == UAE else LOCALES[path].lower().replace("-", "_")
    name = f"{suffix}_granted_ads_har"
    return name, f"{name}_review"


GRANT_HAR_DOCUMENTS = frozenset(grant_documents(path)[0] for path in LOCALES)
GRANT_DOCUMENTS = frozenset(name for path in LOCALES for name in grant_documents(path))


def verify_original_grant(documents, pins, path, projection, *, earliest, release, regional_documents=None):
    # The standalone inspector also uses the release packet's persisted JSON reader.
    from inspect_granted_ads_har import PHONE_PROFILE, REGIONAL_SCHEMA, SCHEMA, WITHDRAWAL_PROFILE, inspect, instant

    capture_name, review_name = grant_documents(path)
    capture, review = documents[capture_name], documents[review_name]
    capture_pin, review_pin = pins[capture_name], pins[review_name]
    require(digest(capture_pin) and digest(review_pin) and projection["source_evidence_sha256"] == capture_pin
            and isinstance(capture, dict) and isinstance(review, dict) and review.get("scope") == "business"
            and review.get("landing_url") == SITE + path,
            "Expected original pinned business HAR and descriptor for the reviewed route")
    require(earliest <= instant(review["grant_observed_at_utc"]),
            "The advertising grant must follow the reviewed disclosure and provider configuration")

    provider = {}
    if regional_documents:
        configuration_name, receipt_name = regional_documents
        profile = WITHDRAWAL_PROFILE if release == WITHDRAWAL_REVIEW_RELEASE else PHONE_PROFILE
        require(release in STRICT_RELEASES and review.get("schema") == REGIONAL_SCHEMA and review.get("profile") == profile
                and review.get("configuration_sha256") == pins[configuration_name]
                and review.get("configuration_receipt_sha256") == pins[receipt_name],
                "Regional HAR review must match the exact release profile and provider sources")
        provider = {"configuration": documents[configuration_name], "configuration_receipt": documents[receipt_name]}
    else:
        require(review.get("schema") == SCHEMA, "Expected the canonical or India HAR review descriptor")

    replay = inspect(capture, review, capture_pin, review_pin, **provider)
    require(replay["status"] == "ADS_HAR_NETWORK_FIELDS_EXTRACTED"
            and all(projection[key] == value for key, value in replay["network_fields"].items()),
            "Granted Ads transport projection does not match the original browser evidence")
    return capture_pin
