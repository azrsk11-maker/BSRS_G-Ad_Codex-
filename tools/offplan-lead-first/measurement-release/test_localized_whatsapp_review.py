import unittest
from urllib.parse import parse_qs, urlsplit

from compose_country_review import (
    DIRECT_LOCALIZED_RECOVERY,
    HERE,
    LOCALIZED_FORWARD_SHA256,
    PROFILES,
    compose,
    read_json,
    read_profile,
)


LOCALES = {"ar-AE", "de-DE", "fr-FR", "hi-IN", "zh-Hant-TW"}
TEMPLATES = {f"templates/source/off-plan.{locale}.php" for locale in LOCALES}
PLUGIN = "bsre-enquiries.php"
PAIRS = (
    ("localized-whatsapp-0229", "regional-replay-0226",
     "d48af0e98eaed162500cdf90ed498daa7751c6b75af4470b63facb2ab192c384", "0.2.29"),
    ("localized-whatsapp-recovery-0230", "regional-recovery-0227",
     "6ecf1ad37d3002bf6bb59835e700707bb82d00bdeb40e58271e507eb79683623", "0.2.30"),
)


def review(profile):
    return read_json(HERE / PROFILES[profile][0])


class LocalizedWhatsAppReviewTest(unittest.TestCase):
    def test_direct_recovery_reuses_only_the_reviewed_runtime_changes(self):
        result = read_profile(DIRECT_LOCALIZED_RECOVERY)
        old = review("regional-recovery-0227")["changes"]
        self.assertEqual(result["base_archive_sha256"], LOCALIZED_FORWARD_SHA256)
        self.assertEqual(result["candidate_members"], review(PAIRS[1][0])["candidate_members"])
        self.assertEqual(set(result["changes"]), set(old))
        self.assertTrue(TEMPLATES.isdisjoint(result["changes"]))
        for path in old.keys() - {PLUGIN}:
            self.assertEqual(result["changes"][path], old[path])
        entry_edits = result["changes"][PLUGIN]["edits"]
        self.assertEqual([item["lines"] for item in entry_edits[:2]],
                         [[" * Version: 0.2.30\n"], ["const PLUGIN_VERSION = '0.2.30';\n"]])
        self.assertEqual(entry_edits[2:], old[PLUGIN]["edits"][2:])
        with self.assertRaisesRegex(ValueError, "pinned private forward"):
            compose(b"wrong forward archive", result, DIRECT_LOCALIZED_RECOVERY)

    def test_only_five_templates_and_two_version_markers_change(self):
        for profile, base_profile, pin, version in PAIRS:
            with self.subTest(profile=profile):
                base = review(base_profile)["candidate_members"]
                selected = review(profile)
                self.assertEqual(selected["base_archive_sha256"], pin)
                self.assertEqual(selected["candidate_members"].keys(), base.keys())
                changed = {key for key, digest in base.items() if selected["candidate_members"][key] != digest}
                self.assertEqual(changed, TEMPLATES | {PLUGIN})
                self.assertEqual(set(selected["changes"]), changed)
                self.assertTrue(all(selected["changes"][key]["before"] == base[key] for key in changed))
                self.assertEqual([edit["lines"] for edit in selected["changes"][PLUGIN]["edits"]],
                                 [[version], [version]])

    def test_static_language_handoffs_keep_the_approved_contact_and_public_path(self):
        forward = review(PAIRS[0][0])
        recovery = review(PAIRS[1][0])
        greetings = set()
        for template in sorted(TEMPLATES):
            with self.subTest(template=template):
                changes = forward["changes"][template]
                self.assertEqual(changes, recovery["changes"][template])
                self.assertEqual(forward["candidate_members"][template], recovery["candidate_members"][template])
                hrefs = ["".join(edit["lines"]) for edit in changes["edits"]]
                self.assertEqual(len(hrefs), 2)
                self.assertEqual(hrefs[0], hrefs[1])
                url = urlsplit(hrefs[0])
                self.assertEqual((url.scheme, url.netloc, url.path, url.fragment),
                                 ("https", "wa.me", "/971506878663", ""))
                query = parse_qs(url.query, strict_parsing=True)
                self.assertEqual(set(query), {"text"})
                text, = query["text"]
                self.assertIn("Black Swan Real Estate", text)
                self.assertTrue(text.endswith(" /enquire/off-plan/"))
                self.assertNotIn("http", text)
                self.assertNotIn("gclid", text.lower())
                self.assertNotIn("I would like to discuss", text)
                greetings.add(text)
        self.assertEqual(len(greetings), len(LOCALES))
