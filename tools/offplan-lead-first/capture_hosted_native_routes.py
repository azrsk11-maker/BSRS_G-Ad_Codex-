"""Capture read-only public HTML and reviewed first-party asset hashes."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import check_hosted_native_routes as check
from check_ads_settings_readback import pinned_capture, require
from normalize_hosted_offplan_markup import inspect_markup


MAX_BYTES = 2 * 1024 * 1024
ASSET_URL = re.compile(re.escape(check.SITE + check.ASSETS)
                       + r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:js|css)\?ver=[0-9]+\.[0-9]+\.[0-9]+")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(opener, url):
    request = Request(url, method="GET", headers={"Accept-Encoding": "identity",
                                                 "User-Agent": "BSRE hosted off-plan evidence/1.0"})
    try:
        response = opener.open(request, timeout=12)
    except HTTPError as error:
        response = error
    with response:
        body = response.read(MAX_BYTES + 1)
        require(len(body) <= MAX_BYTES and response.geturl() == url, "Unexpected response URL or size")
        return response.getcode(), response.headers.get_content_type(), body


def collect(review, opener):
    require(review["schema"] == check.REVIEW_SCHEMA and review["site_origin"] == check.SITE
            and isinstance(review["public_routes"], dict)
            and check.UAE in review["public_routes"] and review["public_routes"].keys() <= check.LOCALES.keys(),
            "Expected a review scoped to the owned off-plan routes")
    public = review["public_routes"]
    archive_sha256 = review.get("forward_archive_sha256")
    phone_release = check.uses_phone_capture(archive_sha256)
    for urls in public.values():
        require(isinstance(urls, list) and all(isinstance(url, str) and ASSET_URL.fullmatch(url) for url in urls),
                "Review asset URL is outside the first-party allowlist")
        for url in urls:
            check.uses_phone_capture(archive_sha256, url.rsplit("=", 1)[1])
    start = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows, asset_pins = {}, {}
    for path in check.LOCALES:
        url = check.SITE + path
        status, content_type, body = read(opener, url)
        require(content_type == "text/html", f"Expected an HTML response from {path}")
        row = inspect_markup(body, observe_phone_fields=phone_release)
        pins = {}
        if status == 200:
            for asset in set(public.get(path, ())) & set(row["asset_urls"]):
                if asset not in asset_pins:
                    asset_status, _, data = read(opener, asset)
                    asset_pins[asset] = sha256(data).hexdigest() if asset_status == 200 else None
                if asset_pins[asset] is not None:
                    pins[asset] = asset_pins[asset]
        rows[path] = row | {"http_status": status, "final_url": url, "redirect_count": 0,
                            "body_sha256": sha256(body).hexdigest(), "asset_sha256_by_url": pins}
    schema = check.PHONE_CAPTURE_SCHEMA if phone_release else check.CAPTURE_SCHEMA
    return {"schema": schema, "site_origin": check.SITE, "captured_at_utc": start,
            "view": dict(check.VIEW), "routes": rows}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("review_sha256")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        require(not args.out.exists(), "Output already exists")
        review = pinned_capture(args.review, args.review_sha256)
        result = collect(review, build_opener(NoRedirect()))
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(result, output, indent=2, sort_keys=True)
            output.write("\n")
    except (KeyError, OSError, TypeError, ValueError, RecursionError) as error:
        print(json.dumps({"status": "HOLD", "reason": str(error) if type(error) is ValueError
                          else "Public route capture failed"}))
        return 3
    print(json.dumps({"status": "ANONYMOUS_ROUTES_CAPTURED", "route_count": len(result["routes"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
