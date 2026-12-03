"""Check saved GitHub evidence for the exact website-only review."""

from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote


REPO = "azrsk11-maker/BSRS_G-Ad_Codex-"
PR_NUMBER = 93
HEAD_SHA = "287f12c3a49dace119f5eaa22bcc91ff7ef25736"
BASE_SHA = "a84dee92e55a2aed67e5f6272b6dcfbc3f7c5e38"
BASE_REF = "codex/offplan-german-withdrawal"
PR_URL = f"https://api.github.com/repos/{REPO}/pulls/{PR_NUMBER}"
PACKAGE_INDEX_SHA = "680de07020b5207ea9de44fe4d330e1189283aca2c0e4426cfd92c3cbdfbf4a6"
PACKAGE_LINE = f"Reviewed website index SHA-256: {PACKAGE_INDEX_SHA}"
MAX_INPUT_BYTES = 4_000_000
SHA = re.compile(r"[a-f0-9]{40}")
OPINIONS = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
STATES = OPINIONS | {"COMMENTED", "PENDING"}


def require(condition, error):
    if not condition:
        raise ValueError(error)


def positive_int(value):
    return type(value) is int and value > 0


def identity(user):
    require(isinstance(user, dict) and positive_int(user.get("id")) and isinstance(user.get("type"), str),
            "Invalid GitHub user identity")
    return user["id"], user["type"]


def reference(value, *, base=False):
    require(isinstance(value, dict) and isinstance(value.get("repo"), dict)
            and isinstance(value["repo"].get("full_name"), str) and isinstance(value.get("sha"), str)
            and SHA.fullmatch(value["sha"]), "Invalid GitHub pull request ref")
    if base:
        require(isinstance(value.get("ref"), str), "Missing GitHub base ref name")
    return value["repo"]["full_name"], value["sha"], value.get("ref") if base else None


def pr_view(pr):
    require(isinstance(pr, dict) and positive_int(pr.get("number")) and pr.get("state") in ("open", "closed")
            and type(pr.get("draft")) is bool and type(pr.get("merged")) is bool,
            "Invalid GitHub pull request observation")
    return (pr["number"], pr["state"], pr["draft"], pr["merged"], identity(pr.get("user")),
            reference(pr.get("head")), reference(pr.get("base"), base=True))


def review_list(pages):
    require(isinstance(pages, list) and pages, "Missing GitHub review page")
    opinions = {}
    seen = set()
    count = 0
    previous = None
    for number, page in enumerate(pages, 1):
        require(isinstance(page, dict) and type(page.get("page")) is int and page["page"] == number
                and type(page.get("per_page")) is int and page["per_page"] == 100,
                "Review pages must be ordered and requested with per_page=100")
        reviews = page.get("reviews")
        require(isinstance(reviews, list) and len(reviews) <= 100
                and (len(reviews) < 100 if number == len(pages) else len(reviews) == 100),
                "Review pagination does not prove a complete list")
        for review in reviews:
            require(isinstance(review, dict) and positive_int(review.get("id")) and review["id"] not in seen
                    and isinstance(review.get("pull_request_url"), str)
                    and unquote(review["pull_request_url"]) == PR_URL
                    and isinstance(review.get("state"), str) and review["state"] in STATES,
                    "Invalid, repeated or foreign GitHub review")
            seen.add(review["id"])
            count += 1
            if review["state"] == "PENDING":
                continue
            actor, actor_type = identity(review.get("user"))
            stamp = review.get("submitted_at")
            require(isinstance(stamp, str), "Missing review submission time")
            observed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
            require(observed.strftime("%Y-%m-%dT%H:%M:%SZ") == stamp
                    and (previous is None or observed >= previous), "Reviews are not in submission order")
            previous = observed
            if review["state"] in OPINIONS:
                opinions[actor] = (actor_type, review)
    return opinions, count


def eligible_reviewer(reviewer, author_id):
    if reviewer is None:
        return None
    require(isinstance(reviewer, dict) and positive_int(reviewer.get("reviewer_id"))
            and isinstance(reviewer.get("implementation_actor_ids"), list)
            and reviewer["implementation_actor_ids"]
            and all(positive_int(value) for value in reviewer["implementation_actor_ids"])
            and isinstance(reviewer.get("permission_readback"), dict),
            "Invalid privately verified reviewer evidence")
    candidate = reviewer["reviewer_id"]
    permitted, kind = identity(reviewer["permission_readback"].get("user"))
    if (candidate != permitted or kind != "User" or candidate == author_id
            or candidate in reviewer["implementation_actor_ids"]
            or reviewer["permission_readback"].get("permission") not in ("admin", "maintain", "write")):
        return None
    return candidate


def result(reason, count, review=None):
    report = {
        "status": "MATCHED_EXACT_REVIEW" if review else "HOLD",
        "reason": reason, "pull_request": PR_NUMBER, "head_sha": HEAD_SHA,
        "package_index_sha256": PACKAGE_INDEX_SHA, "review_count": count,
        "provider_provenance_verified": False, "deployment_authorized": False,
    }
    if review:
        ref = f"{PR_URL}#review-{review['id']}"
        report["review_ref_sha256"] = sha256(ref.encode("utf-8")).hexdigest()
    return report


def verify_website_review(snapshot, reviewer=None):
    require(isinstance(snapshot, dict) and set(snapshot) == {"pr_before", "review_pages", "pr_after"},
            "Expected a bracketed GitHub pull request and review snapshot")
    before, after = (pr_view(snapshot[key]) for key in ("pr_before", "pr_after"))
    opinions, count = review_list(snapshot["review_pages"])
    expected = (PR_NUMBER, "open", False, False, before[4],
                (REPO, HEAD_SHA, None), (REPO, BASE_SHA, BASE_REF))
    if before != after or before != expected or before[4][1] != "User":
        return result("PULL_REQUEST_SCOPE_OR_STATE_DIFFERS", count)
    if not count:
        return result("NO_SUBMITTED_REVIEW", count)
    actor = eligible_reviewer(reviewer, before[4][0])
    if actor is None:
        return result("REVIEWER_AUTHORITY_OR_INDEPENDENCE_UNVERIFIED", count)
    if actor not in opinions:
        return result("NO_SUBMITTED_REVIEWER_OPINION", count)
    kind, review = opinions[actor]
    if kind != "User" or review["state"] != "APPROVED" or review.get("commit_id") != HEAD_SHA:
        return result("NO_CURRENT_EXACT_REVIEWER_APPROVAL", count)
    if not isinstance(review.get("body"), str) or PACKAGE_LINE not in review["body"].splitlines():
        return result("EXACT_PRIVATE_PACKAGE_ACKNOWLEDGEMENT_UNVERIFIED", count)
    return result("EXACT_REVIEW_AND_PACKAGE_MATCH", count, review)


def read_json(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    require(len(raw) <= MAX_INPUT_BYTES, "Review input exceeds comparison limit")
    return json.loads(raw)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--reviewer-evidence", type=Path)
    args = parser.parse_args()
    try:
        reviewer = read_json(args.reviewer_evidence) if args.reviewer_evidence else None
        print(json.dumps(verify_website_review(read_json(args.snapshot), reviewer), sort_keys=True))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
