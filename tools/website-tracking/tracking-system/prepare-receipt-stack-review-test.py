"""Exercise receipt overlay order and exact inverses using public fixture bytes."""

from pathlib import Path
from runpy import run_path
import unittest


compose = run_path(str(Path(__file__).with_name("prepare-receipt-stack-review.py")))["compose"]
PARENT = "wordpress-plugin/includes/parent-isolation.php"
PRESENTATION = "wordpress-plugin/includes/presentation.php"
RECEIVER = "receiver/Code.gs"
UAE_ASSET = "wordpress-plugin/assets/lead-receipt-recovery.js"
REGIONAL_HANDLER = "wordpress-sidecar/bsre-uae-receipt-recovery/regional-receipt-recovery-wordpress.php"
PAID_ASSET = "wordpress-plugin/assets/en-DE/lead-regional-receipt-recovery.js"


def layer(review, rollback):
    return {"review/" + member: data for member, data in review.items()} | {
        "rollback/" + member: data for member, data in rollback.items()
    }


class StackCompositionTests(unittest.TestCase):
    def setUp(self):
        self.base = {PARENT: b"stock parent", PRESENTATION: b"stock presentation", RECEIVER: b"stock receiver"}
        self.uae = layer(
            {PARENT: b"UAE parent", PRESENTATION: b"UAE presentation", UAE_ASSET: b"UAE asset", RECEIVER: b"status receiver"},
            self.base,
        )
        self.regional = layer(
            {PARENT: b"regional parent", PRESENTATION: b"regional presentation", REGIONAL_HANDLER: b"regional routes"},
            {PARENT: b"UAE parent", PRESENTATION: b"UAE presentation"},
        )
        self.paid = layer(
            {PARENT: b"paid parent", REGIONAL_HANDLER: b"paid and regional routes", PAID_ASSET: b"paid asset"},
            {PARENT: b"regional parent", REGIONAL_HANDLER: b"regional routes"},
        )

    def test_common_member_replacements_persist_only_on_the_correct_predecessor(self):
        layers = [("uae", self.uae), ("regional", self.regional), ("paid", self.paid)]
        original = self.base.copy(), [(name, files.copy()) for name, files in layers]
        final, records = compose(self.base, layers)
        self.assertEqual((self.base, layers), original)
        self.assertEqual(final, {PARENT: b"paid parent", PRESENTATION: b"regional presentation", RECEIVER: b"status receiver",
                                 UAE_ASSET: b"UAE asset", REGIONAL_HANDLER: b"paid and regional routes", PAID_ASSET: b"paid asset"})
        self.assertEqual([record["layer"] for record in records], ["uae", "regional", "paid"])
        self.assertEqual([set(record["add"]) for record in records], [{UAE_ASSET}, {REGIONAL_HANDLER}, {PAID_ASSET}])
        self.assertEqual([set(record["replace"]) for record in records],
                         [{PARENT, PRESENTATION, RECEIVER}, {PARENT, PRESENTATION}, {PARENT, REGIONAL_HANDLER}])

    def test_inverse_must_match_immediate_predecessor(self):
        wrong = self.regional | {"rollback/" + PARENT: self.base[PARENT]}
        with self.assertRaises(ValueError):
            compose(self.base, [("uae", self.uae), ("regional", wrong)])

    def test_reverse_or_incomplete_layers_are_rejected(self):
        with self.assertRaises(ValueError):
            compose(self.base, [("regional", self.regional), ("uae", self.uae)])
        with self.assertRaises(ValueError):
            compose(self.base, [("uae", self.uae), ("paid", self.paid)])

    def test_missing_and_extraneous_inverses_are_rejected(self):
        missing = self.uae.copy()
        del missing["rollback/" + RECEIVER]
        cases = (
            ("missing replacement preimage", [("uae", missing)]),
            ("preimage for an addition", [("uae", self.uae | {"rollback/" + UAE_ASSET: b"not a preimage"})]),
            ("preimage for an untouched member", [("uae", self.uae),
                                                 ("regional", self.regional | {"rollback/" + RECEIVER: b"status receiver"})]),
        )
        for label, layers in cases:
            with self.subTest(label=label), self.assertRaises(ValueError):
                compose(self.base, layers)

    def test_bad_logical_paths_are_rejected(self):
        for path in ("review/wordpress-plugin/../receiver/Code.gs", "review/wordpress-plugin//includes/config.php",
                     "review/wordpress-plugin/includes\\config.php", "review/site-config/wp-config.php",
                     "rollback/wordpress-sidecar/../../Code.gs", "unscoped/wordpress-plugin/includes/config.php"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                compose(self.base, [("uae", self.uae | {path: b"untrusted path"})])


if __name__ == "__main__":
    unittest.main()
