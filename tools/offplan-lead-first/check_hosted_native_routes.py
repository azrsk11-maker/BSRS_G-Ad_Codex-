"""Reconcile pinned native page identities with an anonymous hosted off-plan capture."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from check_ads_settings_readback import pinned_capture, require
import check_native_draft_batch as batch
import check_native_draft_readback as native
from check_uae_activation_scope import timestamp
from normalize_hosted_offplan_markup import CORRECTED_PHONE_PATTERN
from release_review_common import (
    JOINED_RETRY_RELEASE, PHONE_RELEASE, STRICT_RELEASES, WITHDRAWAL_RELEASES, WITHDRAWAL_REVIEW_RELEASE,
)


SITE = native.SITE
UAE = "/enquire/off-plan/"
INDIA = f"/{native.INDIA_SLUG}/"
LOCALES = dict(zip((f"/{slug}/" for slug in native.NEW_SLUGS),
                   ("en-DE", "de-DE", "en-FR", "fr-FR", "en-TW", "zh-Hant-TW", "ar-AE", "hi-IN")))
LOCALES.update({UAE: "en", INDIA: "en-IN"})
OPTION_ROUTES = {
    "bsre_offplan_country_page_ids_v1": {f"/{slug}/" for slug in native.COUNTRY_SLUGS},
    "bsre_offplan_regional_intake_page_ids_v1": {f"/{slug}/" for slug in native.REGIONAL_SLUGS},
}
ASSETS = "/wp-content/plugins/bsre-enquiries/assets/"
ASSET_URL = re.compile(re.escape(SITE + ASSETS)
                       + r"(?P<name>(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:js|css))"
                       + r"\?ver=(?P<version>[0-9]+\.[0-9]+\.[0-9]+)"
                       + r"(?P<suffix>-admission-1(?:-recovery-1)?)?")
REVIEW_SCHEMA = "bsre.offplan.hosted-route-review.v1"
CAPTURE_SCHEMA = "bsre.offplan.anonymous-route-evidence.v1"
PHONE_CAPTURE_SCHEMA = "bsre.offplan.anonymous-route-evidence.v2"
VIEW = {"method": "GET", "authenticated": False, "executed_javascript": False,
        "forms_submitted": 0, "vendor_requests": 0}
MARKUP = {"canonical_urls", "language", "form_count", "enabled_form_count", "context_path", "lead_path",
          "asset_urls"}
OBSERVATION = MARKUP | {"http_status", "final_url", "redirect_count", "body_sha256", "asset_sha256_by_url"}
OTHER_GATES = {"publication_authorized": False, "editorial_approval_verified": False,
               "provider_acceptance_verified": False, "activation_ready": False}
PHONE_FORWARD_VERSIONS = {release.forward_sha256: release.forward_version
                          for release in STRICT_RELEASES}
WITHDRAWAL_RECOVERY_HASHES = {release.recovery_sha256 for release in WITHDRAWAL_RELEASES}


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def uses_phone_capture(archive_sha256, version=None):
    # The joined inverse shares the forward version. Only the older 0.2.36 recovery has a reserved version.
    require(archive_sha256 not in WITHDRAWAL_RECOVERY_HASHES
            and version != WITHDRAWAL_REVIEW_RELEASE.recovery_version,
            "Withdrawal recovery cannot be used as a forward archive")
    reviewed_version = PHONE_FORWARD_VERSIONS.get(archive_sha256)
    if version is not None and (reviewed_version is not None or version in PHONE_FORWARD_VERSIONS.values()):
        require(version == reviewed_version, "Phone forward version or archive differs")
    return reviewed_version is not None


def reviewed_asset_name(url, archive_sha256, version=None):
    match = ASSET_URL.fullmatch(url) if isinstance(url, str) else None
    require(match is not None, "Review asset URL is outside the first-party allowlist")
    asset, asset_version, suffix = match.group("name", "version", "suffix")
    require(version is None or asset_version == version, "First-party asset origin or cache key differs")
    uses_phone_capture(archive_sha256, asset_version)
    allowed = {None}
    if archive_sha256 == JOINED_RETRY_RELEASE.forward_sha256 and asset.rsplit("/", 1)[-1] in ("lead.js", "wordpress.js"):
        allowed = {"-admission-1"}
        if asset == "de-DE/lead.js":
            allowed.add("-admission-1-recovery-1")
    require(suffix in allowed, "First-party asset origin or cache key differs")
    return asset


def read_release_assets(raw, expected):
    require(isinstance(raw, bytes) and digest(expected) and sha256(raw).hexdigest() == expected,
            "Forward archive hash differs")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            names = archive.namelist()
            require(len(names) == len(set(names)), "Forward archive contains duplicate paths")
            prefix = "bsre-enquiries/"
            plugin = archive.read(prefix + "bsre-enquiries.php").decode("utf-8")
            versions = re.findall(r"(?m)^\s*\*?\s*Version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", plugin)
            require(len(versions) == 1, "Expected one plugin archive version header")
            uses_phone_capture(expected, versions[0])
            assets = {name[len(prefix + "assets/"):]: sha256(archive.read(name)).hexdigest()
                      for name in names if name.startswith(prefix + "assets/") and not name.endswith("/")}
    except BadZipFile as error:
        raise ValueError("Forward archive cannot be read") from error
    return versions[0], assets


def load_release_assets(path, expected):
    return read_release_assets(path.read_bytes(), expected)


def ids_from_batch(staged, captured, *, draft_scope=None, draft_scope_sha256=None):
    expected_paths = set(batch.reviewed_draft_paths(draft_scope, draft_scope_sha256))
    if staged is None:
        require(draft_scope is None, "A reviewed draft scope requires its earlier draft batch")
        return {}
    require(isinstance(staged, dict) and staged["status"] == "NATIVE_DRAFT_BATCH_RECONCILED"
            and staged["scope"] == "NATIVE_PAGE_INVENTORY_ONLY" and staged["site_origin"] == SITE
            and timestamp(staged["before_captured_at_utc"]) < timestamp(staged["after_captured_at_utc"]) < captured
            and digest(staged["before_capture_sha256"]) and digest(staged["after_capture_sha256"]),
            "Expected a pinned, earlier draft batch reconciliation")
    if draft_scope is None:
        require("schema" not in staged and "draft_scope_sha256" not in staged,
                "A scoped draft batch requires its pinned draft scope")
    else:
        native.exact_fields(staged, batch.SCOPED_RECEIPT_FIELDS, "Expected the scoped draft batch receipt")
        require(staged["schema"] == batch.SCOPED_RECEIPT_SCHEMA
                and staged["draft_scope_sha256"] == draft_scope_sha256.lower()
                and all(staged[key] is False for key in batch.UNVERIFIED),
                "Draft batch does not match the pinned draft scope")
    rows = staged["drafts"]
    result = {row["path"]: row["cms_page_id"] for row in rows}
    require(len(rows) == len(result) == len(expected_paths) and result.keys() == expected_paths
            and all(type(value) is int and value > 0 and value not in (26750, 26751, 26865)
                    for value in result.values())
            and len(set(result.values())) == len(result), "Draft batch paths or IDs differ")
    return result


def verify_native(inventory, staged, selected, now, *, draft_scope=None, draft_scope_sha256=None):
    pages = native.verify_inventory(inventory, now)
    options = inventory["options"]
    native.verify_protected(pages, options, india_published=INDIA in selected)
    captured = timestamp(inventory["captured_at_utc"])
    draft_ids = ids_from_batch(staged, captured, draft_scope=draft_scope, draft_scope_sha256=draft_scope_sha256)
    ids = {UAE: 26751, INDIA: 26865, **draft_ids}
    require(selected <= ids.keys(), "A selected route lacks its staged native CMS ID")

    for key, paths in OPTION_ROUTES.items():
        mapped = options[key]
        require((selected & paths) <= mapped.keys() <= (paths & draft_ids.keys())
                and all(type(value) is int and ids[path] == value for path, value in mapped.items()),
                "Country or regional alias options do not match their staged CMS IDs")

    for path in LOCALES.keys() - {UAE}:
        slug = path.strip("/")
        page_id = ids.get(path)
        claims = [page for page in pages.values() if native.claims_route(page, slug, 0)]
        require([page["id"] for page in claims] == ([] if page_id is None else [page_id]),
                f"Native route occupancy differs for {path}")
        if claims:
            page = claims[0]
            live = path in selected
            require(page["post_status"] == ("publish" if live else "draft")
                    and page["post_parent"] == 0 and page["page_uri"] == page["post_name"] == slug
                    and page["page_template"] == "" and not page["password_protected"]
                    and page["public_permalink"] == (SITE + path if live else None)
                    and not page["prior_slugs"] and not page["bsre_service_meta"] and not page["bsre_parent_meta"],
                    f"Native status, identity or permalink differs for {path}")
    return ids, captured


def route_assets(row, expected, archive_assets, version, archive_sha256):
    require(isinstance(expected, list) and expected and all(isinstance(url, str) for url in expected)
            and len(expected) == len(set(expected)) and row["asset_urls"] == sorted(expected),
            "Declared first-party asset roster differs from the review")
    names = {}
    for url in expected:
        name = reviewed_asset_name(url, archive_sha256, version)
        require(name in archive_assets, "First-party asset is absent from the forward archive")
        names[url] = name
    require({name.rsplit("/", 1)[-1] for name in names.values()} >= {"lead.js", "assets.css"},
            "Reviewed route lacks the native form script or stylesheet")
    require(row["asset_sha256_by_url"] == {url: archive_assets[name] for url, name in names.items()},
            "Served first-party asset bytes differ from the forward archive")


def verify_phone_field(forms, path):
    error = f"Published native form lacks one required telephone field with the corrected pattern at {path}"
    require(isinstance(forms, list) and len(forms) == 1
            and isinstance(forms[0], list) and len(forms[0]) == 1, error)
    field = forms[0][0]
    native.exact_fields(field, {"pattern", "required", "usable"}, error)
    require(field["pattern"] == CORRECTED_PHONE_PATTERN and field["required"] is True
            and field["usable"] is True, error)


def verify(inventory, staged, capture, review, version, archive_assets, archive_sha256, *,
           draft_scope=None, draft_scope_sha256=None, now=None):
    now = now if now is not None else datetime.now(timezone.utc)
    native.exact_fields(review, {"schema", "site_origin", "forward_archive_sha256", "public_routes"},
                        "Expected the pinned hosted route review")
    require(review["schema"] == REVIEW_SCHEMA and review["site_origin"] == SITE
            and isinstance(version, str) and digest(archive_sha256)
            and review["forward_archive_sha256"] == archive_sha256,
            "Review site or forward archive differs")
    phone_release = uses_phone_capture(archive_sha256, version)
    public = review["public_routes"]
    require(isinstance(public, dict) and UAE in public and public.keys() <= LOCALES.keys(),
            "Review must cover the canonical page and only owned off-plan routes")
    ids, captured = verify_native(inventory, staged, set(public), now,
                                 draft_scope=draft_scope, draft_scope_sha256=draft_scope_sha256)

    native.exact_fields(capture, {"schema", "site_origin", "captured_at_utc", "view", "routes"},
                        "Expected anonymous hosted route evidence")
    schema = PHONE_CAPTURE_SCHEMA if phone_release else CAPTURE_SCHEMA
    require(capture["schema"] == schema and capture["site_origin"] == SITE and capture["view"] == VIEW
            and all(type(capture["view"][key]) is type(value) for key, value in VIEW.items()),
            "Anonymous direct GET evidence is required")
    observed = timestamp(capture["captured_at_utc"])
    require(captured <= observed <= now and observed.astimezone(native.DUBAI).date() == now.astimezone(native.DUBAI).date(),
            "Hosted route readback must follow the native inventory on the current Dubai date")
    rows = capture["routes"]
    native.exact_fields(rows, LOCALES.keys(), "Capture must cover every known off-plan route")
    observation = OBSERVATION | {"phone_fields_by_form"} if phone_release else OBSERVATION
    for path, row in rows.items():
        native.exact_fields(row, observation, f"Hosted evidence fields differ for {path}")
        url = SITE + path
        require(row["final_url"] == url and type(row["redirect_count"]) is int and row["redirect_count"] == 0
                and type(row["http_status"]) is int and digest(row["body_sha256"]),
                f"Exact direct response evidence required for {path}")
        require(type(row["form_count"]) is int and type(row["enabled_form_count"]) is int
                and 0 <= row["enabled_form_count"] <= row["form_count"],
                f"Invalid hosted form counts for {path}")
        if path not in public:
            require(row["http_status"] in (404, 503) and row["enabled_form_count"] == 0
                    and row["context_path"] is None and row["lead_path"] is None
                    and (not phone_release or row["phone_fields_by_form"] == []),
                    f"Held route exposes a public page or lead configuration at {path}")
            continue
        base = "/wp-json/bsre/v1"
        if path not in (UAE, INDIA):
            base += "/offplan-country/" + path.strip("/")
        require(row["http_status"] == 200 and row["canonical_urls"] == [url] and row["language"] == LOCALES[path]
                and row["form_count"] == row["enabled_form_count"] == 1
                and (row["context_path"], row["lead_path"]) == (base + "/context", base + "/lead"),
                f"Published native form, canonical, language or intake endpoints differ for {path}")
        route_assets(row, public[path], archive_assets, version, archive_sha256)
        if phone_release:
            verify_phone_field(row["phone_fields_by_form"], path)
    result = {"status": "HOSTED_ROUTE_IDENTITY_RECONCILED", "scope": "HOSTED_ROUTE_IDENTITY_ONLY",
              "forward_archive_sha256": archive_sha256, "version": version,
              "native_capture_utc": inventory["captured_at_utc"], "web_capture_utc": capture["captured_at_utc"],
              "public_routes": {path: ids[path] for path in sorted(public)},
              "held_routes": sorted(LOCALES.keys() - public.keys()), **OTHER_GATES}
    if phone_release:
        result["phone_pattern_verified"] = True
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("inventory", "capture", "review", "archive"):
        parser.add_argument(name, type=Path)
        parser.add_argument(f"{name}_sha256")
    parser.add_argument("--draft-batch", nargs=2, metavar=("PATH", "SHA256"))
    parser.add_argument("--draft-scope", nargs=2, metavar=("PATH", "SHA256"))
    args = parser.parse_args()
    try:
        inventory, capture, review = (pinned_capture(getattr(args, name), getattr(args, f"{name}_sha256"))
                                      for name in ("inventory", "capture", "review"))
        staged = pinned_capture(Path(args.draft_batch[0]), args.draft_batch[1]) if args.draft_batch else None
        scope, scope_sha256 = None, None
        if args.draft_scope:
            scope_path, scope_sha256 = args.draft_scope
            scope = pinned_capture(Path(scope_path), scope_sha256)
        version, assets = load_release_assets(args.archive, args.archive_sha256)
        result = verify(inventory, staged, capture, review, version, assets, args.archive_sha256,
                        draft_scope=scope, draft_scope_sha256=scope_sha256)
    except (OSError, TypeError, ValueError, KeyError, BadZipFile, RecursionError) as error:
        result = {"status": "HOLD", "reason": str(error) if type(error) is ValueError
                  else "Hosted route evidence is unavailable", **OTHER_GATES}
    print(json.dumps(result))
    return 3 if result["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
