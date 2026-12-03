"""Compare private saved Version 2 receiver binding inputs without contacting providers."""

from argparse import ArgumentParser
from datetime import datetime
import json
from pathlib import Path
import re
from runpy import run_path


SOURCE_REVIEW = run_path(str(Path(__file__).with_name("prepare-receiver-project-review.py")))
digest, read_pinned, check_content = (
    SOURCE_REVIEW[key] for key in ("digest", "read_pinned", "check_content")
)
EXPECTATION_SCHEMA = "bsre.offplan.website-receiver-binding-expectation.v1"
APPS_SCHEMA = "bsre.offplan.apps-script-receiver-binding-capture.v1"
WORDPRESS_SCHEMA = "bsre.offplan.wordpress-effective-receiver-capture.v1"
SITE = "https://blackswanrealestate.ae"
API = "https://script.googleapis.com/v1/projects/"
WEB_APP = "https://script.google.com/macros/s/"
ACCESS = {"MYSELF", "DOMAIN", "ANYONE", "ANYONE_ANONYMOUS"}
EXECUTORS = {"USER_ACCESSING", "USER_DEPLOYING"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def exact_fields(value, fields, reason):
    require(isinstance(value, dict) and set(value) == fields, reason)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def valid_digest(value):
    return matches(r"[a-f0-9]{64}", value)


def valid_time(value):
    require(matches(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z", value),
            "Expected a UTC RFC3339 observation time")
    return datetime.fromisoformat(value)


def original_get(record, url, message):
    exact_fields(record, {"request", "http_status", "observed_at_utc", "response"}, message)
    require(record["request"] == {"method": "GET", "url": url}
            and type(record["http_status"]) is int and record["http_status"] == 200
            and isinstance(record["response"], dict), message)
    return valid_time(record["observed_at_utc"])


def compare(expectation, apps, wordpress, source_files):
    exact_fields(expectation, {"schema", "project_id_sha256", "deployment_id_sha256", "execute_as", "access"},
                 "Expected a separately pinned receiver binding decision")
    require(expectation["schema"] == EXPECTATION_SCHEMA and valid_digest(expectation["project_id_sha256"])
            and valid_digest(expectation["deployment_id_sha256"])
            and isinstance(expectation["access"], str) and expectation["access"] in ACCESS
            and isinstance(expectation["execute_as"], str) and expectation["execute_as"] in EXECUTORS,
            "Invalid receiver binding expectation")
    exact_fields(wordpress, {"schema", "site_origin", "setting", "receiver_url_sha256", "observed_at_utc"},
                 "Expected an effective WordPress receiver digest capture")
    require(wordpress["schema"] == WORDPRESS_SCHEMA and wordpress["site_origin"] == SITE
            and wordpress["setting"] == "BSRE_LEAD_RECEIVER_URL"
            and valid_digest(wordpress["receiver_url_sha256"]), "WordPress receiver scope or digest differs")
    valid_time(wordpress["observed_at_utc"])

    exact_fields(apps, {"schema", "deployment", "content"}, "Expected both original Apps Script captures")
    require(apps["schema"] == APPS_SCHEMA, "Unexpected Apps Script capture schema")
    saved_deployment = apps["deployment"]
    deployment = saved_deployment.get("response") if isinstance(saved_deployment, dict) else None
    require(isinstance(deployment, dict), "Missing native deployment response")
    config = deployment.get("deploymentConfig")
    require(isinstance(config, dict), "Missing native deployment configuration")
    project_id, deployment_id = config.get("scriptId"), deployment.get("deploymentId")
    require(matches(r"[A-Za-z0-9_-]+", project_id)
            and digest(project_id.encode("utf-8")) == expectation["project_id_sha256"],
            "Deployment project differs from its reviewed identity")
    require(matches(r"[A-Za-z0-9_-]+", deployment_id)
            and digest(deployment_id.encode("utf-8")) == expectation["deployment_id_sha256"],
            "Deployment differs from its reviewed identity")
    project_path = API + project_id
    observed = original_get(saved_deployment, project_path + "/deployments/" + deployment_id,
                            "Deployment capture must contain the original successful scoped GET")
    require(valid_time(deployment.get("updateTime")) <= observed, "Deployment update time follows its observation")
    require(type(config.get("versionNumber")) is int and config["versionNumber"] == 2,
            "The saved deployment must select immutable Version 2")

    entries = deployment.get("entryPoints")
    require(isinstance(entries, list) and len(entries) == 1 and isinstance(entries[0], dict)
            and entries[0].get("entryPointType") == "WEB_APP", "Expected exactly one native web-app entry point")
    exact_fields(entries[0], {"entryPointType", "webApp"}, "Unexpected native entry-point fields")
    web_app = entries[0].get("webApp")
    exact_fields(web_app, {"url", "entryPointConfig"}, "Missing or unexpected web-app URL and configuration fields")
    endpoint = WEB_APP + deployment_id + "/exec"
    require(web_app.get("url") == endpoint, "Web-app URL is not the exact scoped deployment /exec")
    require(digest(endpoint.encode("utf-8")) == wordpress["receiver_url_sha256"],
            "Effective WordPress receiver does not match the deployment /exec")
    web_config = web_app.get("entryPointConfig")
    exact_fields(web_config, {"executeAs", "access"}, "Unexpected web-app execution or access fields")
    require(web_config["executeAs"] == expectation["execute_as"] and web_config["access"] == expectation["access"],
            "Web-app execution or access differs from the reviewed scope")

    saved_content = apps["content"]
    original_get(saved_content, project_path + "/content?versionNumber=2",
                 "Content capture must contain the original successful Version 2 GET")
    content = saved_content["response"]
    exact_fields(content, {"scriptId", "files"}, "Unexpected native Content response fields")
    source_match = check_content(content, source_files, expectation["project_id_sha256"])["match"]
    return {"status": "MATCHED_SAVED_VERSION_2_RECEIVER_BINDING_INPUTS", "input_consistency_verified": True,
            "matched_version": 2, "source_match": source_match, "evidence_provenance_verified": False,
            "current_hosted_match_verified": False, "deployment_authorized": False,
            "website_publication_authorized": False}


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Private input contains duplicate JSON fields")
    return obj


def load_capture(path, pin, label):
    require(valid_digest(pin), f"Expected the SHA-256 pin for the {label}")
    try:
        return json.loads(read_pinned(path, pin), object_pairs_hook=unique_keys)
    except (OSError, ValueError):
        raise ValueError(f"Unreadable, ambiguous or changed {label}") from None


def load_v2(bundle):
    try:
        read_pinned(bundle / "MANIFEST.json", SOURCE_REVIEW["PROJECT_REVIEW_SHA"])
        return {name: read_pinned(bundle / "saved-version-2" / name, SOURCE_REVIEW[pin]) for name, pin in
                (("Code.gs", "V2_CODE_SHA"), ("appsscript.json", "V2_MANIFEST_SHA"))}
    except (OSError, ValueError):
        raise ValueError("Held Version 2 source bundle differs") from None


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source_bundle", type=Path)
    parser.add_argument("expectation", type=Path)
    parser.add_argument("expectation_sha256")
    parser.add_argument("apps_capture", type=Path)
    parser.add_argument("apps_capture_sha256")
    parser.add_argument("wordpress_capture", type=Path)
    parser.add_argument("wordpress_capture_sha256")
    args = parser.parse_args()
    try:
        result = compare(load_capture(args.expectation, args.expectation_sha256, "binding expectation"),
                         load_capture(args.apps_capture, args.apps_capture_sha256, "Apps Script capture"),
                         load_capture(args.wordpress_capture, args.wordpress_capture_sha256, "WordPress capture"),
                         load_v2(args.source_bundle))
    except ValueError as error:
        parser.exit(1, f"HOLD: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
