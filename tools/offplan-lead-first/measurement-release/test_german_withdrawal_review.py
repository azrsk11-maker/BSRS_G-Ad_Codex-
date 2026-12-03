import unittest

from compose_country_review import DIRECT_GERMAN_WITHDRAWAL_RECOVERY, GERMAN_WITHDRAWAL_FORWARD_SHA256, compose, read_profile


PROFILES = {
    "german-withdrawal-0235": ("localized-privacy-0233",
                              "cd524435a2bf4fa2406037d009eb5a5151dd75ac9228b314ede9dc8e5eecb9c3"),
    "german-withdrawal-recovery-0236": ("localized-privacy-recovery-0234",
                                       "beac86fdc2d729f3f8da9b7f94253eccbcfa22ad631b70c5c996e6a2ffc881c4"),
}
ADDED = {"includes/offplan-german-withdrawal.php", "assets/offplan-german-withdrawal.js"}
EDITED = {"bsre-enquiries.php", "includes/offplan-country-pages.php", "includes/parent-isolation.php", "templates/page.php"}


class GermanWithdrawalReviewTest(unittest.TestCase):
    def test_both_archives_keep_their_existing_measurement_and_intake_members(self):
        for profile, (baseline, pin) in PROFILES.items():
            with self.subTest(profile=profile):
                prior = read_profile(baseline)["candidate_members"]
                review = read_profile(profile)
                result = review["candidate_members"]
                self.assertEqual(review["base_archive_sha256"], pin)
                self.assertEqual(len(result), 62)
                self.assertEqual(result.keys() - prior.keys(), ADDED)
                self.assertEqual(prior.keys() - result.keys(), set())
                self.assertEqual({name for name in prior if prior[name] != result[name]}, EDITED)
                self.assertEqual(set(review["changes"]), ADDED | EDITED)
                self.assertTrue(all(change["before"] == prior.get(name)
                                    for name, change in review["changes"].items()))
                with self.assertRaisesRegex(ValueError, "pinned private forward"):
                    compose(b"wrong predecessor", review, profile)

    def test_forward_and_recovery_use_identical_withdrawal_code(self):
        forward, recovery = (read_profile(profile) for profile in PROFILES)
        for name in ADDED:
            self.assertEqual(forward["candidate_members"][name], recovery["candidate_members"][name])
            self.assertEqual(forward["changes"][name], recovery["changes"][name])

    def test_direct_recovery_reuses_the_exact_recovery_inventory(self):
        forward, recovery = (read_profile(profile)["candidate_members"] for profile in PROFILES)
        direct = read_profile(DIRECT_GERMAN_WITHDRAWAL_RECOVERY)
        self.assertEqual(direct["base_archive_sha256"], GERMAN_WITHDRAWAL_FORWARD_SHA256)
        self.assertEqual(direct["base_member_count"], 62)
        self.assertEqual(direct["candidate_members"], recovery)
        self.assertEqual(set(direct["changes"]), {name for name in forward if forward[name] != recovery[name]})
        self.assertEqual(len(direct["changes"]), 5)
        self.assertTrue(ADDED.isdisjoint(direct["changes"]))
        with self.assertRaisesRegex(ValueError, "pinned private forward"):
            compose(b"wrong predecessor", direct, DIRECT_GERMAN_WITHDRAWAL_RECOVERY)


if __name__ == "__main__":
    unittest.main()
