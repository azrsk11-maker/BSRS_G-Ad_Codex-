"""Parse timestamps without discarding precision used in eligibility checks."""

from datetime import datetime
import re


def when(value):
    if not isinstance(value, str):
        raise ValueError("INVALID_TIMESTAMP")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("TIMESTAMP_WITHOUT_ZONE")
    # datetime truncates fractional seconds past the sixth digit.
    for remainder in re.findall(r"[.,][0-9]{6}([0-9]+)", value):
        if remainder.strip("0"):
            raise ValueError("TIMESTAMP_PRECISION_UNSUPPORTED")
    return parsed
