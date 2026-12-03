"""Verify scoped Google Trends Related queries exports for research."""

from collections import Counter, defaultdict
import csv
import io
import re

from keyword_audit import normalize


SECTIONS = ("TOP", "RISING")
HAN = r"[\u3400-\u4dbf\u4e00-\u9fff]"
BETWEEN_HAN = re.compile(rf"(?<={HAN}) (?={HAN})")


def han_spacing_identity(phrase: str) -> str:
    """Compare provider spacing without modifying originals or Ads identities."""
    return BETWEEN_HAN.sub("", normalize(phrase))


def read_related_queries(raw: bytes, *, category: str, scope_line: str, top_rows: int, rising_rows: int) -> dict:
    """Keep source line numbers and relative indicators under the exact captured scope."""
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, None) != [f"Category: {category}"] or next(reader, None) != [scope_line]:
        raise ValueError("Trends export scope differs from the captured view")

    sections = []
    counts = Counter()
    observed = defaultdict(list)
    seen = set()
    for row in reader:
        if not row:
            continue
        if len(row) == 1 and len(sections) < len(SECTIONS) and row[0] == SECTIONS[len(sections)]:
            sections.append(row[0])
            continue
        if len(row) != 2 or not sections:
            raise ValueError(f"Unexpected Trends row at line {reader.line_num}")
        section = sections[-1]
        original, indicator = row
        phrase = normalize(original)
        if section == "TOP":
            valid = bool(re.fullmatch(r"(?:[1-9][0-9]?|100)", indicator))
        else:
            valid = indicator == "Breakout" or bool(re.fullmatch(r"\+[0-9]+(?:,[0-9]{3})*%", indicator))
        identity = (section, phrase)
        if not valid or not phrase or identity in seen:
            raise ValueError(f"Invalid or duplicate Trends row at line {reader.line_num}")
        seen.add(identity)
        counts[section] += 1
        observed[phrase].append({"line": reader.line_num, "original": original, "section": section,
                                 "relative_indicator": indicator})

    if tuple(sections) != SECTIONS or (counts["TOP"], counts["RISING"]) != (top_rows, rising_rows):
        raise ValueError("Trends section counts differ from the captured view")
    return dict(observed)
