"""Check the held receiver project source comparator with synthetic content."""

from hashlib import sha256
from pathlib import Path
from runpy import run_path
import unittest


check_content = run_path(str(Path(__file__).with_name("prepare-receiver-project-review.py")))["check_content"]
PROJECT = "synthetic-receiver-project-01"
PROJECT_SHA = sha256(PROJECT.encode("utf-8")).hexdigest()
CODE = "function status() {\r\n  return 'Réception';\r\n}\r\n".encode("utf-8")
MANIFEST = b'{\n  "runtimeVersion": "V8",\n  "timeZone": "Etc/UTC"\n}\n'
EXPECTED = {"Code.gs": CODE, "appsscript.json": MANIFEST}
EXACT = {"matched": True, "match": {"Code.gs": "EXACT_BYTES", "appsscript.json": "EXACT_BYTES"}}


def content():
    return {"scriptId": PROJECT, "versionNumber": 2, "files": [
        {"name": "Code", "type": "SERVER_JS", "source": CODE.decode("utf-8"), "updateTime": "2026-10-24T19:17:11Z"},
        {"name": "appsscript", "type": "JSON", "source": MANIFEST.decode("utf-8")},
    ]}


class ReceiverProjectReadbackTests(unittest.TestCase):
    def test_exact_bytes_with_reordered_files_and_provider_metadata(self):
        observed = content()
        observed["files"].reverse()
        observed["versionNumber"] = 44
        self.assertEqual(check_content(observed, EXPECTED, PROJECT_SHA), EXACT)

    def test_only_complete_code_crlf_to_lf_normalization_is_accepted(self):
        observed = content()
        observed["files"][0]["source"] = CODE.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(check_content(observed, EXPECTED, PROJECT_SHA),
                         {"matched": True, "match": {"Code.gs": "REVIEWED_LF_BYTES", "appsscript.json": "EXACT_BYTES"}})

    def test_project_identity_uses_the_exact_requested_digest(self):
        for wrong in ("synthetic-receiver-project-02", PROJECT.upper(), PROJECT + " ", "", None):
            with self.subTest(identity=wrong), self.assertRaises(ValueError):
                check_content(content() | {"scriptId": wrong}, EXPECTED, PROJECT_SHA)
        observed = content()
        del observed["scriptId"]
        with self.assertRaises(ValueError):
            check_content(observed, EXPECTED, PROJECT_SHA)

    def test_extra_editor_files_and_duplicate_or_missing_names_are_rejected(self):
        base = content()["files"]
        extra = {"name": "UnpublishedEditorHelper", "type": "SERVER_JS", "source": "// synthetic editor draft"}
        cases = (base + [extra], base + [base[0]], [base[0], base[0]], base[:1], [], None)
        for files in cases:
            with self.subTest(length=None if files is None else len(files)), self.assertRaises(ValueError):
                check_content(content() | {"files": files}, EXPECTED, PROJECT_SHA)

    def test_google_api_file_names_and_types_are_required(self):
        for index, key, value in ((0, "name", "Code.gs"), (1, "name", "appsscript.json"),
                                  (0, "type", "HTML"), (1, "type", "SERVER_JS")):
            observed = content()
            observed["files"][index][key] = value
            with self.subTest(index=index, key=key, value=value), self.assertRaises(ValueError):
                check_content(observed, EXPECTED, PROJECT_SHA)

    def test_missing_or_changed_source_fails_closed(self):
        for index, changed in ((0, None), (0, b"function status() {}"), (0, "function status() {}"),
                               (1, None), (1, '{"runtimeVersion":"V9"}')):
            observed = content()
            observed["files"][index]["source"] = changed
            with self.subTest(index=index, value_kind=type(changed).__name__), self.assertRaises(ValueError):
                check_content(observed, EXPECTED, PROJECT_SHA)
        observed = content()
        del observed["files"][0]["source"]
        with self.assertRaises(ValueError):
            check_content(observed, EXPECTED, PROJECT_SHA)

    def test_other_whitespace_and_normalization_drift_is_rejected(self):
        source = CODE.decode("utf-8")
        for changed in (source.replace("\r\n", "\n", 1), source.rstrip(), source.replace("  return", " return"),
                        "\ufeff" + source, source.replace("é", "e\u0301")):
            observed = content()
            observed["files"][0]["source"] = changed
            with self.subTest(code_source=changed), self.assertRaises(ValueError):
                check_content(observed, EXPECTED, PROJECT_SHA)
        observed = content()
        observed["files"][1]["source"] = MANIFEST.decode("utf-8").replace("\n", "\r\n")
        with self.assertRaises(ValueError):
            check_content(observed, EXPECTED, PROJECT_SHA)


if __name__ == "__main__":
    unittest.main()
