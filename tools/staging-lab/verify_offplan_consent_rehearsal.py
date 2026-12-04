"""Verify exact private receipt bytes for the isolated off-plan consent rehearsal."""

import argparse
from hashlib import sha256
from hmac import compare_digest
import json
from pathlib import Path
import re


SCOPE = "IMPORTED_OFFPLAN_NATIVE_CONSENT_GRANT_AND_WITHDRAWAL"
SHARED = {"/enquire/off-plan/", "/off-plan-dubai-en-in/"}
COUNTRY = {f"/off-plan-dubai-{locale}/" for locale in ("de-de", "en-de", "en-fr", "en-tw")}
INTAKE_ONLY = {f"/off-plan-dubai-{locale}/" for locale in ("fr-fr", "zh-hant-tw")}
PAID = SHARED | COUNTRY
MAX_RECEIPT_BYTES = 1024 * 1024
EXPECTED_LEDGER = {"original_states": 7, "original_history": 12, "original_captures": 3,
                   "new_states": 6, "new_history": 12, "new_captures": 0}
SHARED_CHECKS = {
    "fresh_anonymous_session", "default_denied", "advertising_only_acknowledged", "advertising_runtime_granted",
    "analytics_runtime_denied", "withdrawal_acknowledged", "withdrawal_persisted",
    "advertising_runtime_denied_after_withdrawal",
}
COUNTRY_CHECKS = {
    "initial_anonymous", "ads_only_grant", "ads_frame_available", "lease_status_valid",
    "withdrawal_acknowledged", "stale_lease_denied", "withdrawn_frame_denied",
}
REQUIRED_CHECKS = {
    "Exact retained WordPress, WXR and importer",
    "All four paid country bindings use exact imported fixture IDs",
    "All six paid profiles completed grant, native runtime and withdrawal",
    "The same four Enquiries tables remain with exact capture rows",
    "Scoped options match their original fingerprints",
    "Exactly six distinct fixture consent subjects, twelve revisions and zero new captures",
    "Profile native configuration remains immutable throughout consent interactions",
    "Exact configuration and option preimages restored",
    "No receiver, HTTP, mail or cron attempts from the fixture",
    "Isolated workspace removed",
    *(f"Exact original storage schema and rows survive consent_{name}" for name in ("state", "history", "captures")),
    *(f"Subject {number} records one Ads-only grant followed by denied preferences" for number in range(1, 7)),
}


class ReceiptError(ValueError):
    """An input failed the local receipt contract."""


def require(condition, message):
    if not condition:
        raise ReceiptError(message)


def object_from_pairs(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Receipt contains duplicate fields.")
    return result


def exact_integers(record, expected):
    return isinstance(record, dict) and all(
        type(record.get(key)) is int and record[key] == value for key, value in expected.items()
    )


def sha256_string(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def verify_routes(receipt):
    profiles = receipt.get("profile_routes")
    require(isinstance(profiles, dict) and profiles.keys() == PAID | INTAKE_ONLY, "Website profile routes differ.")
    for path, profile in profiles.items():
        require(isinstance(profile, dict) and profile.get("ads_configured") is (path in PAID)
                and profile.get("intake_available") is True and profile.get("default_denied") is True
                and profile.get("country_choice") is (path in COUNTRY), "Website profile disposition differs.")
    consent = receipt.get("consent_routes")
    require(isinstance(consent, dict) and consent.keys() == PAID, "Paid consent routes differ.")
    for path, row in consent.items():
        if path in SHARED:
            flags = SHARED_CHECKS
            counts = {"active_status_http": 200, "withdrawn_lease_status_http": 403,
                      "native_get_requests": 5, "native_post_requests": 7}
        else:
            flags = COUNTRY_CHECKS
            counts = {"choice_posts": 2, "status_posts": 2, "runtime_reads": 3}
        require(exact_integers(row, counts) and all(row.get(flag) is True for flag in flags),
                "Advertising grant, lease or withdrawal evidence is incomplete.")


def staged_pages(snapshot):
    require(isinstance(snapshot, dict) and snapshot.keys() == {"landings", "notices", "english"},
            "The original native page snapshot is incomplete.")
    landing_slugs = {path.strip("/") for path in PAID | INTAKE_ONLY if path != "/enquire/off-plan/"}
    notice_slugs = {f"property-enquiry-privacy-notice-{locale}" for locale in ("de-de", "fr-fr", "zh-hant-tw")}
    for key, slugs in (("landings", landing_slugs), ("notices", notice_slugs)):
        pages = snapshot[key]
        require(isinstance(pages, list) and len(pages) == len(slugs)
                and all(isinstance(row, dict) and isinstance(row.get("slug"), str)
                        and row.get("status") == "draft" and sha256_string(row.get("body_sha256")) for row in pages)
                and {row["slug"] for row in pages} == slugs, "The original staged draft scope differs.")
    english = snapshot["english"]
    require(isinstance(english, dict) and english.get("slug") == "property-enquiry-privacy-notice"
            and english.get("status") == "publish" and sha256_string(english.get("body_sha256")),
            "The original English notice snapshot differs.")


def verify_restore(receipt):
    actions = receipt.get("profile_actions")
    require(isinstance(actions, dict) and actions.keys() == {"enable", "restore"}, "Paid profile actions differ.")
    for action, enabled in (("enable", True), ("restore", False)):
        row = actions[action]
        require(exact_integers(row, {"exit": 0, "external_transport_attempts": 0})
                and row.get("status") == "MATCHED_ISOLATED_PAID_PROFILE" and row.get("action") == action
                and row.get("preimage_restored") is (not enabled)
                and sha256_string(row.get("config_sha256")) and sha256_string(row.get("option_sha256")),
                "Exact paid profile transition evidence is incomplete.")
        measurement = row.get("measurement")
        expected = {"enabled": enabled, "advertising_enabled": enabled,
                    "analytics_enabled": False, "personalization": False}
        require(isinstance(measurement, dict) and measurement.keys() == expected.keys()
                and all(measurement[key] is value for key, value in expected.items()),
                "Paid profile flags differ.")
    bound = actions["enable"].get("country_ads_bindings")
    require(isinstance(bound, dict) and bound.keys() == COUNTRY
            and all(type(value) is int and value > 0 for value in bound.values())
            and len(set(bound.values())) == len(COUNTRY)
            and actions["restore"].get("country_ads_bindings") == [], "Country Ads binding restore differs.")
    editor = receipt.get("editor_calls")
    require(isinstance(editor, list)
            and all(exact_integers(call, {"exit": 0}) for call in editor)
            and [call.get("action") for call in editor] ==
            ["inspect", "publish-notices", "publish-landings", "withdraw-landings", "restore-notices"],
            "Native editor sequence differs.")
    original = editor[0].get("pages")
    staged_pages(original)
    require(original == editor[-1].get("pages"), "The exact staged page states were not restored.")


def verify_receipt(path, expected_sha256):
    require(isinstance(expected_sha256, str) and sha256_string(expected_sha256.lower()),
            "Supply a 64-character SHA-256 digest.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECEIPT_BYTES + 1)
    require(len(raw) <= MAX_RECEIPT_BYTES, "Receipt exceeds the supported size.")
    require(compare_digest(sha256(raw).hexdigest(), expected_sha256.lower()), "Receipt digest differs.")
    receipt = json.loads(raw, object_pairs_hook=object_from_pairs)
    require(isinstance(receipt, dict) and receipt.get("scope") == SCOPE
            and receipt.get("status") == "PASS" and "error" not in receipt,
            "Receipt does not record a passing isolated consent rehearsal.")
    require(exact_integers(receipt, {"production_requests": 0, "form_submissions": 0}),
            "Production or form activity was reported.")
    imported = receipt.get("native_import")
    require(exact_integers(imported, {"exit": 0, "anonymous_query_exclusions": 9, "external_transport_attempts": 0})
            and imported.get("status") == "MATCHED_ISOLATED_NINE_DRAFT_NATIVE_IMPORT"
            and imported.get("control_rows_unchanged") is True,
            "The isolated nine-draft import evidence is incomplete.")
    blocked = receipt.get("blocked_attempts")
    zeroes = dict.fromkeys(("http-attempts", "mail-attempts", "cron-runs", "mock.jsonl"), 0)
    require(exact_integers(blocked, zeroes) and blocked.keys() == zeroes.keys(),
            "The fixture recorded an outbound, receiver, mail or cron attempt.")
    checks = receipt.get("checks")
    require(isinstance(checks, dict) and REQUIRED_CHECKS <= checks.keys()
            and all(value is True for value in checks.values()), "Required rehearsal assertions are incomplete.")
    requests = receipt.get("requests")
    require(isinstance(requests, list) and requests and all(
        exact_integers(row, {"cgi_errors": 0}) and row.get("method") in ("GET", "POST")
        and type(row.get("status")) is int and row["status"] in (200, 403)
        and row.get("expected") == row["status"] for row in requests
    ), "Native request evidence differs.")
    ledger = receipt.get("consent_ledger")
    subjects = receipt.get("verified_subjects")
    require(exact_integers(ledger, EXPECTED_LEDGER) and ledger.keys() == EXPECTED_LEDGER.keys()
            and isinstance(subjects, list) and len(subjects) == 6
            and all(exact_integers(row, {"revisions": 2}) and row.get("final_ads") is False
                    and row.get("analytics") is False for row in subjects),
            "Consent storage delta differs.")
    verify_routes(receipt)
    verify_restore(receipt)
    return {
        "scope": SCOPE, "checks": len(checks), "native_requests": len(requests),
        "website_routes": len(PAID | INTAKE_ONLY), "consent_routes": len(PAID),
        "new_consent_states": ledger["new_states"], "new_consent_history": ledger["new_history"],
        "new_captures": ledger["new_captures"], "production_requests": receipt["production_requests"],
        "form_submissions": receipt["form_submissions"],
    }


def main():
    parser = argparse.ArgumentParser(
        description="Verify a digest-pinned local rehearsal receipt and print scope and counts.",
        epilog="This check covers isolated fixture evidence. Release approval is separate.",
    )
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--sha256", required=True, help="Expected SHA-256 of the exact private receipt.")
    args = parser.parse_args()
    try:
        result = verify_receipt(args.receipt, args.sha256)
    except ReceiptError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        parser.exit(1, "Receipt could not be read as bounded JSON.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
