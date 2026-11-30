import unittest

from compose_country_review import (
    DIRECT_LOCALIZED_RECOVERY,
    DIRECT_PHONE_RECOVERY,
    LOCALIZED_FORWARD_SHA256,
    PHONE_FORWARD_SHA256,
    compose,
    read_profile,
)


TEMPLATES = {
    "templates/source/off-plan.html",
    *(f"templates/source/off-plan.{locale}.php" for locale in
      ("ar-AE", "de-DE", "en-IN", "fr-FR", "hi-IN", "zh-Hant-TW")),
}
ENTRY = "bsre-enquiries.php"
ORIGINAL_PATTERN = 'pattern="[+0-9() .-]{7,35}"'
CORRECTED_PATTERN = r'pattern="[+0-9\(\) .\-]{7,35}"'
PAIR = (
    ("localized-whatsapp-0229", "phone-pattern-0231", LOCALIZED_FORWARD_SHA256, "0.2.31"),
    ("localized-whatsapp-recovery-0230", "phone-pattern-recovery-0232",
     "9dd71b76a657c6700430bdb357d5841519d6cd668368331120d1ca4510eacdee", "0.2.32"),
)


class PhonePatternReviewTest(unittest.TestCase):
    def test_correction_binds_only_the_exact_template_and_version_edits(self):
        for base_profile, profile, pin, version in PAIR:
            with self.subTest(profile=profile):
                baseline = read_profile(base_profile)["candidate_members"]
                review = read_profile(profile)
                self.assertEqual(review["base_archive_sha256"], pin)
                self.assertEqual(review["candidate_members"].keys(), baseline.keys())
                self.assertEqual(len(baseline), 59)
                changed = {name for name in baseline if baseline[name] != review["candidate_members"][name]}
                self.assertEqual(changed, TEMPLATES | {ENTRY})
                self.assertEqual(set(review["changes"]), changed)
                for name in changed:
                    self.assertEqual(review["changes"][name]["before"], baseline[name])
                for template in TEMPLATES:
                    edit, = review["changes"][template]["edits"]
                    self.assertEqual((edit["remove"], edit["lines"]), (len(ORIGINAL_PATTERN), [CORRECTED_PATTERN]))
                self.assertEqual([edit["lines"] for edit in review["changes"][ENTRY]["edits"]],
                                 [[version], [version]])

    def test_direct_recovery_preserves_correction_and_original_runtime_scope(self):
        forward = read_profile("phone-pattern-0231")["candidate_members"]
        historical = read_profile(DIRECT_LOCALIZED_RECOVERY)["changes"]
        direct = read_profile(DIRECT_PHONE_RECOVERY)
        self.assertEqual(direct["base_archive_sha256"], PHONE_FORWARD_SHA256)
        self.assertEqual(direct["candidate_members"], read_profile("phone-pattern-recovery-0232")["candidate_members"])
        self.assertEqual(set(direct["changes"]), set(historical))
        self.assertTrue(TEMPLATES.isdisjoint(direct["changes"]))
        for name in TEMPLATES:
            self.assertEqual(forward[name], direct["candidate_members"][name])
        for name in historical.keys() - {ENTRY}:
            self.assertEqual(direct["changes"][name], historical[name])
        self.assertEqual(direct["changes"][ENTRY]["before"], forward[ENTRY])
        edits = direct["changes"][ENTRY]["edits"]
        self.assertEqual([edit["lines"] for edit in edits[:2]],
                         [[" * Version: 0.2.32\n"], ["const PLUGIN_VERSION = '0.2.32';\n"]])
        self.assertEqual(edits[2:], historical[ENTRY]["edits"][2:])
        with self.assertRaisesRegex(ValueError, "pinned private forward"):
            compose(b"wrong predecessor", direct, DIRECT_PHONE_RECOVERY)


if __name__ == "__main__":
    unittest.main()
