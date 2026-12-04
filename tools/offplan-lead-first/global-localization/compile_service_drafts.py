"""Project the retained non-off-plan service previews into private WordPress draft bodies."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timedelta
import json
from pathlib import Path

from compile_native_drafts import EditorPreview, LOCALE, digest, require


SOURCE_PIN = "1ca75ad714a21e5e0e6d9c5fd2f2d9363257e475289456c4681470b04a6df9c9"
MANIFEST_NAME = "SERVICE-EDITOR-REVIEW-MANIFEST.private.json"
SCHEMA = "bsre.service.editor-review-packet.v1"
SERVICE_ROLES = {"let": "landlord", "rent": "tenant", "resale": "resale", "sell": "seller"}
PLAN = Path(__file__).resolve().parents[2] / "native-wordpress/native-page-manifest.json"


class ServicePreview(EditorPreview):
    """Check source fields while projecting visible content without active controls or links."""

    def __init__(self, source):
        super().__init__(source, canonical_enquiry=None)
        self.fields = []
        self.options = {}
        self.select = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if self.in_body and tag in {"input", "select", "textarea"} and "name" in attributes:
            name = attributes["name"]
            self.fields.append((tag, name, "required" in attributes))
            if tag == "select":
                self.select = name
                self.options[name] = []
        if self.in_body and tag == "option":
            require(self.select is not None and "value" in attributes,
                    f"Unbound field choice in {self.source}")
            self.options[self.select].append(attributes["value"])
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "select":
            self.select = None
        super().handle_endtag(tag)


def read_pinned(root, name, expected):
    data = (root / name).read_bytes()
    require(digest(data) == expected, f"Retained service source changed: {name}")
    return data


def compile_packet(root, plan=PLAN):
    source = json.loads(read_pinned(root, "manifest.json", SOURCE_PIN))
    require((source["scope"], source["launch_scope"], source["countries"], source["previews"])
            == ("REVIEW_ONLY", "off-plan", 35, 414), "Unexpected retained service review scope")
    pins = source["file_hashes"]
    rows = json.loads(read_pinned(root, "page-review.json", pins["page-review.json"]))
    contract = json.loads(read_pinned(root, "field-mapping.json", pins["field-mapping.json"]))
    roster = {row["locale"] for row in rows if row["service"] == "off-plan"}
    selected = sorted((row for row in rows if row["service"] in SERVICE_ROLES),
                      key=lambda row: (row["service"], row["locale"]))
    require(len(roster) == 69 and len(selected) == 276 and len(rows) == 414,
            "Unexpected market or locale roster")
    planning = json.loads(plan.read_bytes())
    occupied = {row["proposed_path"] for row in planning["pages"]}
    require(len(occupied) == 360, "The native campaign registry must contain 360 distinct paths")
    for service, role in SERVICE_ROLES.items():
        market_rows = [row for row in selected if row["service"] == service]
        countries = {row["country"] for row in market_rows}
        defaults = Counter(row["country"] for row in market_rows if row["default"])
        require(len(market_rows) == 69 and {row["locale"] for row in market_rows} == roster
                and len(countries) == 35 and not countries & {"BD", "PK"}
                and defaults == dict.fromkeys(countries, 1), f"Unexpected locale coverage for {service}")
        require(contract[service]["wire_role"] == role
                and contract[service]["registered_intake_path"] == f"/enquire/{service}/",
                f"Unexpected canonical intake binding for {service}")

    drafts = []
    emitted = {}
    service_options = {}
    for row in selected:
        service, locale, country = (row[key] for key in ("service", "locale", "country"))
        slug = f"property-{service}-dubai-{locale.lower()}"
        path = f"/{slug}/"
        preview = f"pages/{country.lower()}/{service}/{locale}.html"
        filename = f"{slug}.private.html"
        require(LOCALE.fullmatch(locale) and locale.rsplit("-", 1)[1] == country
                and row["preview"] == preview and row["proposed_path"] == path
                and row["release_scope"] == "PREPARED_HOLD" and row["live_url"] is None
                and (not row["default"] or locale.startswith("en-"))
                and path not in occupied and filename not in emitted, f"Invalid held route: {preview}")
        parser = ServicePreview(preview)
        parser.feed(read_pinned(root, preview, pins[preview]).decode("utf-8"))
        parser.close()
        direction = "rtl" if locale.startswith("ar-") else "ltr"
        title, body = parser.render(locale, direction)
        fields = [(item["tag"], item["attributes"]["name"], "required" in item["attributes"])
                  for item in contract[service]["control_order"] if "name" in item["attributes"]]
        require(parser.fields == fields and set(parser.options) == {name for tag, name, _ in fields if tag == "select"},
                f"Changed canonical field mapping: {preview}")
        require(parser.options == service_options.setdefault(service, parser.options),
                f"Changed option wire values: {preview}")
        emitted[filename] = body
        date = datetime(2000, 1, 2) + timedelta(seconds=len(drafts) + 1)
        drafts.append({
            "subject": f"{service}:{locale}",
            "service": service,
            "locale": locale,
            "path": path,
            "editor_body_file": filename,
            "editor_body_sha256": digest(body),
            "editor_title": title,
            "editor_title_sha256": digest(title.encode("utf-8")),
            "fixture_date": date.isoformat(sep=" "),
        })

    packet = {"schema": SCHEMA, "source_manifest_sha256": SOURCE_PIN, "drafts": drafts}
    emitted[MANIFEST_NAME] = (json.dumps(packet, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return emitted


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--review", required=True, type=Path, help="retained all-service review directory")
    parser.add_argument("--out", required=True, type=Path, help="private draft packet directory")
    parser.add_argument("--verify", action="store_true", help="compare the existing packet without writing")
    args = parser.parse_args()
    root, output = args.review.resolve(), args.out.resolve()
    try:
        require(not output.is_relative_to(root), "The output must be outside the pinned review source")
        packet = compile_packet(root)
        if args.verify:
            require({path.name for path in output.iterdir()} == packet.keys(), "Packet inventory changed")
            for name, data in packet.items():
                require((output / name).read_bytes() == data, f"Packet file changed: {name}")
        else:
            output.mkdir(parents=True, exist_ok=False)
            for name, data in packet.items():
                (output / name).write_bytes(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"drafts": len(packet) - 1, "manifest_sha256": digest(packet[MANIFEST_NAME]),
                      "verified": args.verify}))


if __name__ == "__main__":
    main()
