"""Verify registered draft routes and optionally read their public HTTP status."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile


ORIGIN = "https://blackswanrealestate.ae"
MEMBER = "black-swan-implementation/full-scope/pages/page-registry.json"
ORIGINAL_SHA256 = "db9f0dcfea2511afb850d8a2d7feb2856658b5d02f9bd7ff359ae0e456c855da"
RETAINED_SHA256 = "76e49ccb094a1af0f13d9447f263e8e8d1d314ba31c6d6d84d5e0eb16f9eff31"
GUIDE_FAMILIES = {
    "COMMUNITY": ("communities", "resale"),
    "PROJECT": ("projects", "off_plan"),
    "OFF-PLAN": ("investment", "off_plan"),
    "DEVELOPER": ("developers", "off_plan"),
    "INTERNATIONAL": ("international/[a-z0-9-]+", "off_plan"),
    "FINANCE": ("investment", "resale"),
    "READY": ("property", "resale"),
    "COMMERCIAL": ("property", "resale"),
    "LUXURY": ("property", "resale"),
    "ROI": ("investment", "resale"),
    "COMPARISON-EVENT": ("compare", "off_plan"),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_register(raw, expected):
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Register SHA-256 does not match the reviewed source")
    pages = json.loads(raw)["pages"]
    indexed = {page["page_id"]: page for page in pages}
    if len(pages) != 300 or len(indexed) != len(pages):
        raise ValueError("Expected 300 distinct registered page IDs")
    return indexed


def guide_scope(original, retained, requested, resale_only):
    scope = {}
    for guide in requested:
        family, _, number = guide.rpartition("-")
        if family not in GUIDE_FAMILIES or not re.fullmatch(r"[0-9]{3}", number):
            raise ValueError(f"Unexpected guide ID: {guide}")
        parent_pattern, role = GUIDE_FAMILIES[family]
        if family == "COMPARISON-EVENT" and 13 <= int(number) <= 20:
            parent_pattern = "events"
        key = f"BSRE-PAGE-{guide}"
        first, second = original[key], retained[key]
        route = first["route"]
        if (route != second["route"] or not re.fullmatch(rf"/{parent_pattern}/[a-z0-9-]+/", route)
                or any(row["form_context"]["role"] != role for row in (first, second))):
            raise ValueError(f"Register route or primary enquiry mismatch: {guide}")
        registered_resale = family in {"FINANCE", "READY", "COMMERCIAL", "LUXURY", "ROI"}
        if registered_resale and any(row["conversion_route"] != "/enquire/resale/" for row in (first, second)):
            raise ValueError(f"Register resale CTA mismatch: {guide}")
        if family == "COMPARISON-EVENT" and any(row["conversion_route"] != "/enquire/off-plan/" for row in (first, second)):
            raise ValueError(f"Register comparison CTA mismatch: {guide}")
        links = [f"{ORIGIN}/enquire/resale/"] if role == "resale" else []
        if not registered_resale and guide not in resale_only:
            links.append(f"{ORIGIN}/enquire/off-plan/")
        scope[guide] = {"route": route, "enquiry_links": links}
    if len({entry["route"] for entry in scope.values()}) != len(scope):
        raise ValueError("Selected guides share a route")
    return scope


def public_status(entry):
    url = ORIGIN + entry["route"]
    request = Request(url, headers={"Accept": "text/html"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=12) as response:
            status = response.status
    except HTTPError as error:
        status = error.code
        error.close()
    return {"url": url, "status": status, "redirect": 300 <= status < 400}


def write_json(path, value):
    # Preserve the audited register-scope bytes across operating systems.
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\r\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--original-zip", required=True, type=Path)
    parser.add_argument("--retained-register", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--guides", nargs="+", required=True)
    parser.add_argument("--resale-only", nargs="*", default=[], help="Selected community IDs using only resale")
    parser.add_argument("--read-public", action="store_true")
    args = parser.parse_args()
    selected_communities = {guide for guide in args.guides if guide.startswith("COMMUNITY-")}
    if len(set(args.guides)) != len(args.guides) or not set(args.resale_only) <= selected_communities:
        parser.error("Provide distinct guide IDs and select resale-only community IDs from that cohort")
    try:
        with ZipFile(args.original_zip) as archive:
            original = read_register(archive.read(MEMBER), ORIGINAL_SHA256)
        retained = read_register(args.retained_register.read_bytes(), RETAINED_SHA256)
        scope = guide_scope(original, retained, args.guides, args.resale_only)
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "CHECK-SCOPE.private.json", scope)
        result = {"guides": len(scope)}
        if args.read_public:
            with ThreadPoolExecutor(max_workers=min(4, len(scope))) as pool:
                routes = list(pool.map(public_status, scope.values()))
            write_json(args.output / "PUBLIC-ROUTES.json", {
                "readback_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "routes": routes,
            })
            result["public_http_statuses"] = [route["status"] for route in routes]
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Guide scope held. {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
