"""Compose a held Taiwan contact-copy variant from one exact reviewed archive."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from pack_plugin_review import PLUGIN, archive_bytes, valid_member


TEMPLATE = "templates/source/off-plan.zh-Hant-TW.php"
TEMPLATE_SHA256 = "c1ef381ae5783c76160fa3b111cc8b5cd6a8b9c3b13023293fd559bf4e01ea10"
CONTACT_TEMPLATE_SHA256 = "717145a54a5cc192fceb0505804d61985ec730bf128c2162fabd6088dbc50a83"
BASE_SHA256 = {
    "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea",
    "7613bb086261604dc26f7b2f7197e9ab07411c68a8a012675664011f45152727",
}
LABELS = {
    '<a class="skip" lang="en"': '<a class="skip" lang="zh-Hant-TW"',
    '<header class="header" lang="en"': '<header class="header" lang="zh-Hant-TW"',
    '<footer class="footer" lang="en"': '<footer class="footer" lang="zh-Hant-TW"',
    '<div class="sticky-call" lang="en"': '<div class="sticky-call" lang="zh-Hant-TW"',
    "Skip to content": "跳至主要內容",
    "Black Swan Real Estate official website": "Black Swan Real Estate 官方網站",
    "WhatsApp enquiry ↗": "WhatsApp 諮詢 ↗",
    "Speak with Black Swan": "致電 Black Swan Real Estate",
    "Black Swan Real Estate · Dubai property enquiries": "Black Swan Real Estate · 杜拜房地產諮詢",
    "Contact details": "聯絡方式",
    "Call Black Swan": "致電 Black Swan Real Estate",
    "WhatsApp ↗": "WhatsApp 諮詢 ↗",
}
BUYER_WORDING = (
    (">洽詢預售物業購買需求<", ">洽詢杜拜預售屋<", 2),
    ('class="form-kicker">杜拜預售物業購屋諮詢</p>', 'class="form-kicker">杜拜預售屋諮詢</p>', 1),
    ('<label for="property_type">物業類型 *</label>', '<label for="property_type">物件類型 *</label>', 1),
)
PREFILL = re.compile(r'(href="https://wa\.me/[0-9]+\?text=[^"&]*)%2Fenquire%2Foff-plan%2F(")')
TAIWAN_REFERENCE = "%2Foff-plan-dubai-zh-hant-tw%2F"
CANONICAL_INTAKE = 'data-landing-path="/enquire/off-plan/"'


def digest(raw):
    return sha256(raw).hexdigest()


def rewrite_template(source):
    text = source.decode("utf-8")
    if text.count(CANONICAL_INTAKE) != 1:
        raise ValueError("Canonical intake binding differs")
    for old, new in LABELS.items():
        if text.count(old) != 1:
            raise ValueError(f"Expected one Taiwan control label: {old}")
        text = text.replace(old, new)
    text, replacements = PREFILL.subn(lambda match: match[1] + TAIWAN_REFERENCE + match[2], text)
    if replacements != 2 or text.count(CANONICAL_INTAKE) != 1:
        raise ValueError("Expected two Taiwan WhatsApp references and unchanged canonical intake")
    return text.encode("utf-8")


def rewrite_buyer_wording(contact_template):
    text = contact_template.decode("utf-8")
    for old, new, count in BUYER_WORDING:
        if text.count(old) != count or new in text:
            raise ValueError("Taiwan buyer wording differs from the reviewed contact template")
        text = text.replace(old, new)
    return text.encode("utf-8")


def compose(base, *, buyer_wording=False):
    if digest(base) not in BASE_SHA256:
        raise ValueError("Expected exact 0.2.35 forward or 0.2.36 scoped recovery bytes")
    with ZipFile(BytesIO(base)) as archive:
        entries = archive.namelist()
        names = {entry: entry.removeprefix(f"{PLUGIN}/") for entry in entries}
        if len(entries) != len(names) or len(names) != 62 or any(
            entry == name or not valid_member(name) for entry, name in names.items()
        ):
            raise ValueError("Expected the reviewed 62 unique plugin members")
        files = {name: archive.read(entry) for entry, name in names.items()}
    if digest(files[TEMPLATE]) != TEMPLATE_SHA256:
        raise ValueError("The exact Taiwan template differs")
    contact_template = rewrite_template(files[TEMPLATE])
    if buyer_wording:
        if digest(contact_template) != CONTACT_TEMPLATE_SHA256:
            raise ValueError("The exact Taiwan contact overlay differs")
        contact_template = rewrite_buyer_wording(contact_template)
    files[TEMPLATE] = contact_template
    return archive_bytes(files)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--buyer-wording", action="store_true", help="also apply the held Taiwan buyer wording")
    args = parser.parse_args()
    candidate = compose(args.base.read_bytes(), buyer_wording=args.buyer_wording)
    if args.verify:
        if args.candidate.read_bytes() != candidate:
            raise ValueError("Retained candidate bytes differ")
    else:
        with args.candidate.open("xb") as stream:
            stream.write(candidate)
    print(f"Taiwan contact review only, 1 changed member, SHA-256 {digest(candidate)}")


if __name__ == "__main__":
    main()
