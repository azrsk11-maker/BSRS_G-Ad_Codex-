"""Verify the bounded busy retry derivation on the committed test fixture."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import os
import runpy
import subprocess


DIRECTORY = Path(__file__).with_name("receiver-busy-retry")
BUILD = runpy.run_path(str(DIRECTORY / "build_review.py"))


class ReceiverBusyRetryTests(TestCase):
    def test_forward_derivation_rejects_unknown_archive_or_drift(self):
        with self.assertRaisesRegex(ValueError, "exact 0.2.35"):
            BUILD["build"](b"synthetic archive")
        with self.assertRaisesRegex(ValueError, "marker"):
            BUILD["patch_script"]("Different script")
        with self.assertRaisesRegex(ValueError, "marker"):
            BUILD["patch_protocol"](BUILD["PHP_MARKER"] * 2)

    def test_patch_preserves_the_generic_failure_path(self):
        source = BUILD["PHP_MARKER"] + "    return [503, ['code' => 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID']];\n"
        result = BUILD["patch_protocol"](source)
        self.assertEqual(result.replace(BUILD["PHP_BUSY"], ""), source)
        self.assertIn("($result->accepted ?? null) === false", result)
        self.assertIn("($result->retryable ?? null) === true", result)

    def test_browser_fixture_checks_retry_identity_cancellation_and_fallback(self):
        fixture = DIRECTORY.parents[1] / "staging-lab/fixtures/bsre-enquiries/assets/lead.js"
        raw = fixture.read_bytes().decode("utf-8")
        with TemporaryDirectory(prefix="bsre-busy-browser-") as dirname:
            review = Path(dirname) / "assets/lead.js"
            review.parent.mkdir()
            review.write_bytes(BUILD["patch_script"](raw).encode("utf-8"))
            result = subprocess.run(
                ["node", "--test", str(DIRECTORY / "browser.test.mjs")],
                env={**os.environ, "BSRE_BUSY_REVIEW_DIR": dirname, "BSRE_BUSY_BASE_FIXTURE": "1"},
                capture_output=True, text=True, encoding="utf-8", timeout=12,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
