"""Check the effective negative inventory against the reviewed off-plan keyword roster."""

from functools import lru_cache
from pathlib import Path
import sys

from check_offplan_activation_scope import valid_group_id
from check_offplan_ad_destinations import DUBAI, capture_time, valid_digest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "keyword-system"))
try:
    from negative_review_match import ReviewResult, review_negative_match
finally:
    sys.path.pop(0)


DOCUMENT = "ads_effective_negatives"
SCHEMA = "bsre.offplan.effective-negative-inventory.v1"
SOURCE = "AUTHENTICATED_GOOGLE_ADS_NEGATIVE_KEYWORD_INVENTORY"
INVALID = "Effective negative inventory or scope is incomplete"
CONFLICT = "An effective negative conflicts with a reviewed positive keyword"
AMBIGUOUS = "An effective negative needs review for unsegmented Han text"
PROVIDER_SYNTAX = "An effective negative comparison needs review for provider syntax"
STALE = "Effective negative inventory is outside the current keyword review window"
VIEW_FIELDS = {"total", "other_filters", "rows"}
MATCH_TYPES = {"EXACT", "PHRASE", "BROAD"}


def require(condition, message=INVALID):
    if not condition:
        raise ValueError(message)


def whole_view(view):
    require(isinstance(view, dict) and view.keys() == VIEW_FIELDS and view["other_filters"] == [])
    rows = view["rows"]
    require(isinstance(rows, dict) and type(view["total"]) is int and view["total"] == len(rows)
            and all(valid_group_id(identity) for identity in rows))
    return rows.values()


def criteria(view):
    rows = []
    for row in whole_view(view):
        require(isinstance(row, dict) and row.keys() == {"text", "match_type"})
        text, match_type = row["text"], row["match_type"]
        require(isinstance(text, str) and 1 <= len(text) <= 512 and text == text.strip()
                and any(char.isalnum() for char in text) and not any(char in text for char in ('\r', '\n', '\0'))
                and isinstance(match_type, str) and match_type in MATCH_TYPES)
        rows.append((text, match_type))
    return rows


def shared_criteria(inventory, campaign_ids):
    by_campaign = {campaign: [] for campaign in campaign_ids}
    for row in whole_view(inventory):
        require(isinstance(row, dict) and row.keys() == {"attachment_total", "campaign_ids", "criteria"})
        attached = row["campaign_ids"]
        require(isinstance(attached, list) and all(valid_group_id(identity) for identity in attached)
                and type(row["attachment_total"]) is int and row["attachment_total"] == len(attached)
                and len(attached) == len(set(attached)))
        applicable = by_campaign.keys() & set(attached)
        if applicable:
            rows = criteria(row["criteria"])
            for campaign in applicable:
                by_campaign[campaign].extend(rows)
        else:
            require(row["criteria"] is None)
    return by_campaign


def verify_effective_negatives(documents, pins, *, not_before, now):
    """Consume pinned inputs after the caller has matched the current positive keyword view."""
    inventory = documents[DOCUMENT]
    positive = documents["ads_keyword_review"]
    bound = {
        "scope_sha256": pins.get("ads_scope"),
        "keyword_review_sha256": pins.get("ads_keyword_review"),
        "keyword_url_capture_sha256": pins.get("ads_url_options_capture"),
    }
    require(isinstance(inventory, dict) and inventory.keys() == bound.keys() | {
        "schema", "source", "account_id", "observed_at_utc", "changes_made", "account", "campaigns", "ad_groups",
        "shared_lists",
    } and inventory["schema"] == SCHEMA and inventory["source"] == SOURCE
            and inventory["account_id"] == positive["account_id"] and inventory["changes_made"] is False
            and valid_digest(pins.get(DOCUMENT))
            and all(valid_digest(pin) and inventory[key] == pin for key, pin in bound.items()))
    observed = capture_time(inventory["observed_at_utc"])
    positive_completed = capture_time(documents["ads_url_options_capture"]["completed_at_utc"])
    require(not_before <= positive_completed <= observed <= now
            and not_before.astimezone(DUBAI).date() == now.astimezone(DUBAI).date(), STALE)

    groups = positive["groups"]
    campaign_ids = {group["campaign_id"] for group in groups.values()}
    campaigns = inventory["campaigns"]
    ad_groups = inventory["ad_groups"]
    require(isinstance(campaigns, dict) and campaigns.keys() == campaign_ids
            and isinstance(ad_groups, dict) and ad_groups.keys() == groups.keys())
    account_negatives = criteria(inventory["account"])
    campaign_negatives = {campaign: criteria(view) for campaign, view in campaigns.items()}
    shared_negatives = shared_criteria(inventory["shared_lists"], campaign_ids)

    comparisons = 0
    # Reuse lexical results only inside this review. Each effective pair still
    # enters its original group, order, count and conflict/ambiguity checks.
    cached_verdict = lru_cache(maxsize=4096)(review_negative_match)
    for group_id, group in groups.items():
        campaign = group["campaign_id"]
        effective = (account_negatives + campaign_negatives[campaign] + shared_negatives[campaign]
                     + criteria(ad_groups[group_id]))
        for positive_keyword in group["criteria"].values():
            query = positive_keyword["text"]
            cacheable = type(query) is str and len(query) <= 512
            for text, match_type in effective:
                regular_pair = cacheable and type(text) is str and type(match_type) is str
                matcher = cached_verdict if regular_pair else review_negative_match
                verdict = matcher(text, match_type, query)
                require(verdict != ReviewResult.LEXICAL_MATCH, CONFLICT)
                require(verdict != ReviewResult.HOLD_PROVIDER_SYNTAX, PROVIDER_SYNTAX)
                require(verdict != ReviewResult.HOLD_UNSEGMENTED_HAN, AMBIGUOUS)
                comparisons += 1
    return {"inventory_sha256": pins[DOCUMENT], "observed_at_utc": inventory["observed_at_utc"],
            "selected_groups": len(groups), "comparisons": comparisons, "provider_verified": False,
            "launch_authorized": False}
