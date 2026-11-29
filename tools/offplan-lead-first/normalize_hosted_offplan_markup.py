"""Project an already captured off-plan HTML body without executing it."""

from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit


HOST = "blackswanrealestate.ae"
ASSETS = "/wp-content/plugins/bsre-enquiries/assets/"
REST = "/wp-json/bsre/v1/"
CANONICAL_FORM_PATH = "/enquire/off-plan/"
WORDPRESS_ASSIGNMENT = re.compile(r"\bwindow\s*\.\s*BSREWordPress\s*=(?!=)")
SCRIPT_TYPES = {"", "text/javascript", "application/javascript", "module"}
INERT_TAGS = {"noscript", "template"}


def split_url(value):
    if not isinstance(value, str) or not value or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return None
    try:
        return urlsplit(value)
    except ValueError:
        return None


def absolute_url(value):
    url = split_url(value)
    return url if url and url.scheme in {"http", "https"} and url.netloc else None


def endpoint_path(value):
    url = absolute_url(value)
    if (url is None or url.scheme != "https" or url.netloc != HOST or "?" in value or "#" in value
            or not url.path.startswith(REST)):
        return None
    return url.path


def json_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Ambiguous JSON object")
    return result


def wordpress_paths(scripts):
    assignments = [(source, match) for source in scripts for match in WORDPRESS_ASSIGNMENT.finditer(source)]
    if len(assignments) != 1:
        return None, None
    source, match = assignments[0]
    if source[:match.start()].strip():
        return None, None
    payload = source[match.end():].lstrip()
    try:
        document, end = json.JSONDecoder(object_pairs_hook=json_object).raw_decode(payload)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(document, dict) or not payload[end:].lstrip().startswith(";"):
        return None, None
    return endpoint_path(document.get("contextEndpoint")), endpoint_path(document.get("leadEndpoint"))


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.languages = []
        self.canonicals = []
        self.asset_urls = set()
        self.form_count = 0
        self.enabled_form_count = 0
        self.inert = []
        self.fieldsets = []
        self.forms = []
        self.inline_script = None
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == "form":
            self.form_count += 1
        if tag in INERT_TAGS:
            self.inert.append(tag)
        if self.inert:
            return

        attributes = dict(attrs)
        unique = len(attributes) == len(attrs)
        if tag == "html":
            self.languages.append(attributes.get("lang") if unique else None)
        if tag == "link":
            relationships = (attributes.get("rel") or "").casefold().split()
            href = attributes.get("href")
            if "canonical" in relationships:
                self.canonicals.append(href if unique and absolute_url(href) else None)
            if unique and "stylesheet" in relationships:
                self.add_asset(href)
        if tag == "form":
            self.forms.append(unique and not any(self.fieldsets) and "data-bsre-form" in attributes
                              and attributes.get("data-role") == "off_plan"
                              and attributes.get("data-landing-path") == CANONICAL_FORM_PATH
                              and "hidden" not in attributes and "disabled" not in attributes)
        if tag == "fieldset":
            disabled = "disabled" in attributes
            self.fieldsets.append(disabled)
            if disabled:
                self.forms[:] = [False] * len(self.forms)
        if tag == "script" and unique:
            if "src" in attributes:
                self.add_asset(attributes["src"])
            elif (attributes.get("type") or "").strip().casefold() in SCRIPT_TYPES:
                self.inline_script = []

    def handle_startendtag(self, tag, attrs):
        if tag == "link":
            self.handle_starttag(tag, attrs)
        elif tag == "form":
            self.form_count += 1

    def handle_data(self, data):
        if self.inline_script is not None:
            self.inline_script.append(data)

    def handle_endtag(self, tag):
        if self.inert:
            if tag == self.inert[-1]:
                self.inert.pop()
            return
        if tag == "form" and self.forms:
            self.enabled_form_count += self.forms.pop()
        if tag == "fieldset" and self.fieldsets:
            self.fieldsets.pop()
        if tag == "script" and self.inline_script is not None:
            self.scripts.append("".join(self.inline_script))
            self.inline_script = None

    def add_asset(self, value):
        url = absolute_url(value)
        if url and url.scheme == "https" and url.netloc == HOST and url.path.startswith(ASSETS):
            self.asset_urls.add(value)


def inspect_markup(body: bytes) -> dict:
    """Return response-body observations. Transport and asset bytes come from separate captures."""
    page = Markup()
    page.feed(body.decode("utf-8-sig"))
    page.close()
    context_path, lead_path = wordpress_paths(page.scripts)
    return {
        "canonical_urls": page.canonicals if None not in page.canonicals else [],
        "language": page.languages[0] if len(page.languages) == 1 else None,
        "form_count": page.form_count,
        "enabled_form_count": page.enabled_form_count,
        "context_path": context_path,
        "lead_path": lead_path,
        "asset_urls": sorted(page.asset_urls),
    }
