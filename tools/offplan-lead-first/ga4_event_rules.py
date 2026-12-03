"""Read and screen complete saved Analytics Admin rule pages without network calls."""

import re

from check_ads_settings_readback import require


# Bound to the previously observed Real Estate property and web stream.
PROPERTY = "properties/559502861"
STREAM = f"{PROPERTY}/dataStreams/16159906474"
HOST = "https://analyticsadmin.googleapis.com/v1alpha"
PARENTS = {"eventEditRules": STREAM, "eventCreateRules": STREAM, "audiences": PROPERTY}
EVENT_NAME_FIELDS = {"eventName", "event_name"}


def requests():
    return {kind: {"method": "GET", "url": f"{HOST}/{parent}/{kind}", "query": {"pageSize": 200}}
            for kind, parent in PARENTS.items()}


def complete_rules(pages, kind):
    require(isinstance(pages, list) and pages, "Missing Analytics Admin response page")
    initial = requests()[kind]
    prefix = f"{PARENTS[kind]}/{kind}/"
    token = ""
    seen_tokens, seen_names = set(), set()
    rows = []
    for index, page in enumerate(pages):
        query = initial["query"] | ({"pageToken": token} if index else {})
        require(isinstance(page, dict) and page.keys() == {"request", "response"}
                and page["request"] == initial | {"query": query}, "Unexpected Analytics Admin request")
        response = page["response"]
        require(isinstance(response, dict) and response.keys() <= {kind, "nextPageToken"},
                "Invalid Analytics Admin response")
        batch, token = response.get(kind, []), response.get("nextPageToken", "")
        require(isinstance(batch, list) and len(batch) <= 200 and isinstance(token, str)
                and bool(token) == (index < len(pages) - 1)
                and (not token or token not in seen_tokens), "Incomplete or repeated Analytics Admin page")
        seen_tokens.add(token)
        for row in batch:
            name = row.get("name") if isinstance(row, dict) else None
            require(isinstance(name, str) and name.startswith(prefix)
                    and re.fullmatch(r"[A-Za-z0-9_-]+", name[len(prefix):]) and name not in seen_names,
                    "Unexpected or repeated Analytics Admin resource")
            rows.append(row)
            seen_names.add(name)
    return rows


def event_name(value):
    return isinstance(value, str) and 1 <= len(value) <= 40 and value[0].isalpha() and all(
        character.isalnum() or character == "_" for character in value
    )


def rule_conditions(rule, name):
    """Return false, true, or unknown without guessing runtime parameter values."""
    conditions = rule["eventConditions"]
    require(isinstance(conditions, list) and 1 <= len(conditions) <= 10, "Invalid event rule conditions")
    results = []
    for condition in conditions:
        require(isinstance(condition, dict)
                and {"field", "comparisonType", "value"} <= condition.keys()
                and condition.keys() <= {"field", "comparisonType", "value", "negated"},
                "Invalid Analytics Admin matching predicate")
        field, comparison, value = (condition[key] for key in ("field", "comparisonType", "value"))
        negate = condition.get("negated", False)
        require(isinstance(field, str) and field and isinstance(comparison, str) and comparison
                and isinstance(value, str) and type(negate) is bool, "Invalid event rule predicate value")
        result = None
        insensitive = comparison.endswith("_CASE_INSENSITIVE")
        if field in EVENT_NAME_FIELDS and (not insensitive or (name.isascii() and value.isascii())):
            if insensitive:
                left, right = name.lower(), value.lower()
                comparison = comparison.removesuffix("_CASE_INSENSITIVE")
            else:
                left, right = name, value
            if comparison == "EQUALS":
                result = left == right
            elif comparison == "CONTAINS":
                result = right in left
            elif comparison == "STARTS_WITH":
                result = left.startswith(right)
            elif comparison == "ENDS_WITH":
                result = left.endswith(right)
        results.append(result != negate if result is not None else None)
    return False if False in results else (None if None in results else True)


def edit_order(rule):
    value = rule.get("processingOrder", "0")
    require(isinstance(value, str) and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value)
            and -(2**63) <= int(value) < 2**63,
            "Invalid Analytics event edit order")
    return int(value)


def edited_name(rule):
    mutations = rule.get("parameterMutations", [])
    require(isinstance(mutations, list) and len(mutations) <= 20, "Invalid event parameter mutations")
    seen = set()
    destination = None
    for mutation in mutations:
        require(isinstance(mutation, dict) and mutation.keys() == {"parameter", "parameterValue"},
                "Invalid Analytics Admin parameter mutation")
        parameter, value = mutation["parameter"], mutation["parameterValue"]
        require(isinstance(parameter, str) and parameter and parameter not in seen
                and isinstance(value, str), "Invalid or repeated event parameter mutation")
        seen.add(parameter)
        if parameter in EVENT_NAME_FIELDS:
            require(destination is None, "Repeated event name mutation")
            destination = value
    return destination


def verify_rules(pages, *, receipt_event, enabled_imports):
    """Reject an imported alias or a runtime-dependent route that cannot rule one out."""
    require(isinstance(pages, dict) and pages.keys() == PARENTS.keys(), "Incomplete Analytics Admin inventory")
    edits, creates, audiences = (complete_rules(pages[kind], kind) for kind in PARENTS)
    orders = [edit_order(rule) for rule in edits]
    require(len(set(orders)) == len(orders), "Analytics event edit order is ambiguous")

    # Google applies edits in order before independently evaluating create rules.
    names = {receipt_event}
    for rule in sorted(edits, key=edit_order):
        destination = edited_name(rule)
        next_names = set()
        for name in names:
            applies = rule_conditions(rule, name)
            if destination is None or applies is not True:
                next_names.add(name)
            if destination is not None and applies is not False:
                require(event_name(destination), "Runtime event rename could duplicate the native enquiry action")
                next_names.add(destination)
        names = next_names

    possible = set(names)
    for rule in creates:
        destination = rule["destinationEvent"]
        require(event_name(destination), "Invalid Analytics event create destination")
        matches = [rule_conditions(rule, name) for name in names]
        if any(match is not False for match in matches):
            possible.add(destination)
    require(possible.isdisjoint(enabled_imports), "An enabled GA4 derived event may duplicate the native enquiry action")

    for audience in audiences:
        if "eventTrigger" in audience:
            trigger = audience["eventTrigger"]
            require(isinstance(trigger, dict) and event_name(trigger.get("eventName")),
                    "Invalid Analytics audience event trigger")
            require(trigger["eventName"] not in enabled_imports,
                    "An enabled GA4 import matches an audience trigger requiring qualification review")
    return {"edit_rules_checked": len(edits), "create_rules_checked": len(creates),
            "audiences_checked": len(audiences)}
