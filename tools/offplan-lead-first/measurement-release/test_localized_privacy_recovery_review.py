import unittest

from compose_country_review import DIRECT_PHONE_RECOVERY, compose, read_profile


FORWARD = "localized-privacy-0233"
RECOVERY = "localized-privacy-recovery-0234"
TRANSPORT = "includes/offplan-country-transport.php"
GERMAN = "    '/off-plan-dubai-de-de/' => 'bsre-de-offplan-ads-local-notice-v2',\n"


class LocalizedPrivacyRecoveryReviewTest(unittest.TestCase):
    def test_recovery_binds_exact_60_member_parent_and_preserves_notice_bytes(self):
        forward = read_profile(FORWARD)["candidate_members"]
        recovery = read_profile(RECOVERY)
        result = recovery["candidate_members"]
        self.assertEqual(recovery["base_archive_sha256"],
                         "cd524435a2bf4fa2406037d009eb5a5151dd75ac9228b314ede9dc8e5eecb9c3")
        self.assertEqual(len(result), 60)
        self.assertEqual(forward.keys(), result.keys())
        changed = {name for name in forward if forward[name] != result[name]}
        self.assertEqual(changed, {"bsre-enquiries.php", TRANSPORT, "includes/consent-store.php",
                                   "includes/measurement-runtime.php", "includes/offplan-country-advertising.php"})
        self.assertEqual(set(recovery["changes"]), changed)
        for name, delta in recovery["changes"].items():
            self.assertEqual(delta["before"], forward[name])
        with self.assertRaisesRegex(ValueError, "pinned private forward"):
            compose(b"wrong predecessor", recovery, RECOVERY)

    def test_recovery_reuses_reviewed_lock_changes_and_extends_only_the_notice_roster(self):
        previous = read_profile(DIRECT_PHONE_RECOVERY)["changes"]
        current = read_profile(RECOVERY)["changes"]
        for name in ("includes/consent-store.php", "includes/measurement-runtime.php"):
            self.assertEqual(current[name], previous[name])
        edits = current[TRANSPORT]["edits"]
        original = previous[TRANSPORT]["edits"]
        self.assertEqual(edits[1:], original[1:])
        self.assertEqual(edits[0]["lines"].count(GERMAN), 1)
        self.assertEqual([line for line in edits[0]["lines"] if line != GERMAN], original[0]["lines"])


if __name__ == "__main__":
    unittest.main()
