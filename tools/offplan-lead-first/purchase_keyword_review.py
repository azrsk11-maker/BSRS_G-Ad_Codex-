"""Compare paused keyword rows with an exact held purchase-route review."""

from check_ads_settings_readback import require
from check_offplan_ad_destinations import valid_digest
from compile import single_line


SCHEMA = "bsre.private.offplan-purchase-route-review.v1"
ACCOUNT = "573-038-4686"
REVIEW_GROUPS = {"en-DE": "planner_europe", "en-FR": "planner_europe", "en-IN": "planner_india"}
MATCH_TYPES = {"EXACT": "Exact match", "PHRASE": "Phrase match"}
HOLD_FLAGS = ("apply_authorized", "launch_authorized", "preview_verified",
              "provider_upload_artifact", "publication_authorized_by_artifact")


def reviewed_keyword_identities(groups, review, review_sha256):
    require(valid_digest(review_sha256), "An exact purchase review SHA-256 is required")
    require(review["schema"] == SCHEMA and review["account_id"] == ACCOUNT and review["status"] == "HOLD"
            and all(review[flag] is False for flag in HOLD_FLAGS), "Expected the held Real Estate purchase review")
    slots = review["group_slots"]
    require({locale for locale, slot in slots.items() if slot["purchase_intent_terms"]} == REVIEW_GROUPS.keys(),
            "Unexpected market or locale in the purchase shortlist")
    require(len(groups) == len(REVIEW_GROUPS) and {group["locale"] for group in groups.values()} == REVIEW_GROUPS.keys(),
            "Include exactly the three reviewed English purchase groups")
    counts = review["counts"]
    require(all(type(counts[field]) is int and counts[field] == expected for field, expected in {
        "groups_with_purchase_terms": 3, "market_locale_terms": 9, "held_placements": 18,
        "keyword_admissions": 0, "accepted_destinations": 0,
    }.items()), "Unexpected purchase scope or admission count")

    expected_rows = set()
    for group_id, group in groups.items():
        locale = group["locale"]
        slot = slots[locale]
        require(group["ad_group_id"] == group_id and group["country"] == locale[3:]
                and all(slot[key] == group[key] for key in ("ad_group_name", "country", "campaign_id", "locale"))
                and slot["path"] == f"/off-plan-dubai-{locale.lower()}/" and slot["ad_group_id"] is None
                and slot["status"] == "HOLD", "Purchase review does not bind the same held route and group")
        terms = slot["purchase_intent_terms"]
        require(len(terms) == 3, "Each reviewed English group must have three purchase terms")
        for term in terms:
            placements = term["placements"]
            require(term["status"] == "HOLD" and term["planner_source"] == REVIEW_GROUPS[locale]
                    and len(placements) == len(MATCH_TYPES)
                    and {placement["match"] for placement in placements} == MATCH_TYPES.keys(),
                    "Each held purchase term must retain both reviewed match types")
            keyword = single_line(term["keyword"])
            require(keyword == term["keyword"], "Purchase review keyword must preserve the exact source text")
            require(len(keyword) <= 80 and len(keyword.split()) <= 10 and not any(char in keyword for char in '[]"'),
                    "Use a literal keyword of at most 80 characters and 10 words with a separate match type")
            expected_rows.update((group_id, keyword, placement["match"])
                                 for placement in placements)

    require(len(expected_rows) == 18, "Expected 18 distinct reviewed purchase placements")
    return expected_rows


def verify_reviewed_keywords(rows, groups, review, review_sha256):
    expected_rows = {(group_id, keyword, MATCH_TYPES[match].casefold())
                     for group_id, keyword, match in reviewed_keyword_identities(groups, review, review_sha256)}
    require(all(row["Action"] == "Add" and row["Keyword status"] == "Paused" and row["Customer ID"] == ACCOUNT
                for row in rows), "Every reviewed keyword must be an explicit paused addition in Real Estate")
    offered_rows = {(row["Ad group ID"], row["Keyword"], row["Match Type"].casefold()) for row in rows}
    require(len(rows) == len(expected_rows) and offered_rows == expected_rows,
            "Keyword rows differ from the held review's exact literals, groups or match types")
    return {"keyword_review_verified": True, "keyword_review_sha256": review_sha256.lower(),
            "reviewed_keyword_placements": len(expected_rows)}
