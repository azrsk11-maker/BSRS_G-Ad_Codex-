"""Exercise the website receiver binding check with synthetic private inputs."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import unittest


TOOL = run_path(str(Path(__file__).with_name("check-website-receiver-binding.py")))
PROJECT = "synthetic-marketing-project"
DEPLOYMENT = "synthetic-version-two-deployment"
PROJECT_API = f"https://script.googleapis.com/v1/projects/{PROJECT}"
ENDPOINT = f"https://script.google.com/macros/s/{DEPLOYMENT}/exec"
WHEN = "2026-12-03T19:07:00Z"
FILES = {"Code.gs": b"function doPost() {}\n", "appsscript.json": b'{"runtimeVersion":"V8"}\n'}


def pin(text):
    return sha256(text.encode("utf-8")).hexdigest()


def inputs():
    def observed(url, response):
        return {"request": {"method": "GET", "url": url}, "http_status": 200,
                "observed_at_utc": WHEN, "response": response}

    expectation = {
        "schema": TOOL["EXPECTATION_SCHEMA"], "project_id_sha256": pin(PROJECT),
        "deployment_id_sha256": pin(DEPLOYMENT), "access": "ANYONE_ANONYMOUS", "execute_as": "USER_DEPLOYING",
    }
    wordpress = {
        "schema": TOOL["WORDPRESS_SCHEMA"], "site_origin": "https://blackswanrealestate.ae",
        "setting": "BSRE_LEAD_RECEIVER_URL", "receiver_url_sha256": pin(ENDPOINT), "observed_at_utc": WHEN,
    }
    deployment = {
        "deploymentId": DEPLOYMENT,
        "deploymentConfig": {"scriptId": PROJECT, "versionNumber": 2, "manifestFileName": "appsscript",
                             "description": "Synthetic Version 2"},
        "updateTime": "2026-10-24T19:17:11.823123456Z",
        "entryPoints": [{"entryPointType": "WEB_APP", "webApp": {
            "url": ENDPOINT, "entryPointConfig": {"access": "ANYONE_ANONYMOUS", "executeAs": "USER_DEPLOYING"},
        }}],
    }
    content = {"scriptId": PROJECT, "files": [
        {"name": "appsscript", "type": "JSON", "source": FILES["appsscript.json"].decode("utf-8")},
        {"name": "Code", "type": "SERVER_JS", "source": FILES["Code.gs"].decode("utf-8")},
    ]}
    apps = {
        "schema": TOOL["APPS_SCHEMA"],
        "deployment": observed(f"{PROJECT_API}/deployments/{DEPLOYMENT}", deployment),
        "content": observed(f"{PROJECT_API}/content?versionNumber=2", content),
    }
    return expectation, apps, wordpress


def compare(values):
    return TOOL["compare"](*values, FILES)


class WebsiteReceiverBindingTests(unittest.TestCase):
    def test_exact_binding_yields_only_input_consistency(self):
        self.assertEqual(compare(inputs()), {
            "status": "MATCHED_SAVED_VERSION_2_RECEIVER_BINDING_INPUTS",
            "input_consistency_verified": True, "matched_version": 2,
            "source_match": {"Code.gs": "EXACT_BYTES", "appsscript.json": "EXACT_BYTES"},
            "evidence_provenance_verified": False, "current_hosted_match_verified": False,
            "deployment_authorized": False, "website_publication_authorized": False,
        })

    def test_identical_version_two_bytes_cannot_substitute_for_requested_version(self):
        for query in ("", "?versionNumber=7", "?versionNumber=02", "?versionNumber=2&versionNumber=7"):
            with self.subTest(query=query):
                values = inputs()
                values[1]["content"]["request"]["url"] = f"{PROJECT_API}/content{query}"
                with self.assertRaisesRegex(ValueError, "original successful Version 2 GET"):
                    compare(values)
        values = inputs()
        del values[1]["content"]["request"]["url"]
        values[1]["content"]["response"]["versionNumber"] = 2
        with self.assertRaisesRegex(ValueError, "original successful Version 2 GET"):
            compare(values)

    def test_identical_content_cannot_substitute_for_active_deployment_version(self):
        for version in (1, 3, "2", 2.0, True, None):
            with self.subTest(version=version):
                values = inputs()
                values[1]["deployment"]["response"]["deploymentConfig"]["versionNumber"] = version
                with self.assertRaisesRegex(ValueError, "select immutable Version 2"):
                    compare(values)

    def test_consistently_wrong_project_or_deployment_still_requires_its_independent_pin(self):
        expected, apps, wordpress = inputs()
        values = (expected, deepcopy(apps), wordpress)
        values[1]["deployment"]["response"]["deploymentConfig"]["scriptId"] = "other-project"
        values[1]["deployment"]["request"]["url"] = f"https://script.googleapis.com/v1/projects/other-project/deployments/{DEPLOYMENT}"
        values[1]["content"]["request"]["url"] = "https://script.googleapis.com/v1/projects/other-project/content?versionNumber=2"
        values[1]["content"]["response"]["scriptId"] = "other-project"
        with self.assertRaisesRegex(ValueError, "Deployment project differs"):
            compare(values)
        values = (expected, deepcopy(apps), dict(wordpress))
        values[1]["deployment"]["request"]["url"] = f"{PROJECT_API}/deployments/other-deployment"
        values[1]["deployment"]["response"]["deploymentId"] = "other-deployment"
        other_endpoint = "https://script.google.com/macros/s/other-deployment/exec"
        values[1]["deployment"]["response"]["entryPoints"][0]["webApp"]["url"] = other_endpoint
        values[2]["receiver_url_sha256"] = pin(other_endpoint)
        with self.assertRaisesRegex(ValueError, "Deployment differs"):
            compare(values)

    def test_wrong_effective_url_and_development_endpoint_are_rejected(self):
        expected, apps, wordpress = inputs()
        with self.assertRaisesRegex(ValueError, "Effective WordPress receiver does not match"):
            compare((expected, apps, wordpress | {"receiver_url_sha256": pin(ENDPOINT + "?stale=1")}))
        other_endpoint = ENDPOINT.removesuffix("/exec") + "/dev"
        apps["deployment"]["response"]["entryPoints"][0]["webApp"]["url"] = other_endpoint
        with self.assertRaisesRegex(ValueError, "exact scoped deployment /exec"):
            compare((expected, apps, wordpress | {"receiver_url_sha256": pin(other_endpoint)}))

    def test_web_app_access_and_execution_must_match_reviewed_pins(self):
        for key, value in (("access", "DOMAIN"), ("executeAs", "USER_ACCESSING")):
            with self.subTest(key=key):
                values = inputs()
                config = values[1]["deployment"]["response"]["entryPoints"][0]["webApp"]["entryPointConfig"]
                config[key] = value
                with self.assertRaisesRegex(ValueError, "execution or access differs"):
                    compare(values)

    def test_native_get_and_versioned_project_identity_are_both_checked(self):
        values = inputs()
        values[1]["deployment"]["http_status"] = 302
        with self.assertRaisesRegex(ValueError, "successful scoped GET"):
            compare(values)
        values = inputs()
        values[1]["content"]["response"]["scriptId"] = "different-project"
        with self.assertRaisesRegex(ValueError, "Project identity differs"):
            compare(values)
        values = inputs()
        values[1]["deployment"]["response"]["entryPoints"].append({"entryPointType": "EXECUTION_API"})
        with self.assertRaisesRegex(ValueError, "one native web-app"):
            compare(values)

    def test_original_capture_hash_and_duplicate_fields_are_rejected_without_paths(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "private-diagnostic-name.json"
            source = '{"http_status":200,"http_status":302}'
            path.write_text(source, encoding="utf-8", newline="\n")
            for expected in (pin(source), "0" * 64):
                with self.subTest(expected=expected):
                    with self.assertRaisesRegex(ValueError, "^Unreadable, ambiguous or changed Apps Script capture$"):
                        TOOL["load_capture"](path, expected, "Apps Script capture")


if __name__ == "__main__":
    unittest.main()
