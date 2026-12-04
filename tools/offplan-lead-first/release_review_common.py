"""Identities for the reviewed off-plan forward and direct recovery archives."""

from dataclasses import dataclass


FORWARD_VERSION = "0.2.29"
FORWARD_SHA256 = "6588819c1b559a9ce2686f01dc38da3f85aaebb6ae8a9f644110174cba6283c7"
RECOVERY_VERSION = "0.2.30"
RECOVERY_SHA256 = "9dd71b76a657c6700430bdb357d5841519d6cd668368331120d1ca4510eacdee"
MAX_HAR_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True)
class ReleasePair:
    forward_version: str
    forward_sha256: str
    recovery_version: str
    recovery_sha256: str


R7_RELEASE = ReleasePair(FORWARD_VERSION, FORWARD_SHA256, RECOVERY_VERSION, RECOVERY_SHA256)
PHONE_RELEASE = ReleasePair(
    "0.2.31", "5316e41a4f6341296624e78b1320af3fb2f10060ae87774b58452b337dc522b8",
    "0.2.32", "c3a32b7b664dfd1e0a3c35ac9cd0bebcce2699ffc104ef94733b1e28d61cbec7",
)
WITHDRAWAL_REVIEW_RELEASE = ReleasePair(
    "0.2.35", "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea",
    "0.2.36", "7613bb086261604dc26f7b2f7197e9ab07411c68a8a012675664011f45152727",
)
JOINED_RETRY_PROFILE = "joined-retry"
JOINED_RETRY_RELEASE = ReleasePair(
    "0.2.35", "af5daffc0e8b60ac0dd3ccd317e225e715d11cb4901195e391423a0f512a5990",
    "0.2.35", "e2f514942a6f32d5d3bb9990f975aee003897cff5907886c5415c0031e0d4016",
)
WITHDRAWAL_RELEASES = (WITHDRAWAL_REVIEW_RELEASE, JOINED_RETRY_RELEASE)
STRICT_RELEASES = (PHONE_RELEASE, *WITHDRAWAL_RELEASES)

# English review routes from OFFPLAN_COUNTRY_AD_POLICIES in the exact 0.2.31 archive.
REGIONAL_ADVERTISING_POLICIES = {
    "/off-plan-dubai-en-de/": ("DE", "bsre-en-de-offplan-ads-review-v1"),
    "/off-plan-dubai-en-fr/": ("FR", "bsre-en-fr-offplan-ads-review-v1"),
    "/off-plan-dubai-en-tw/": ("TW", "bsre-en-tw-offplan-ads-review-v1"),
}
GERMAN_ADVERTISING_ROUTE = "/off-plan-dubai-de-de/"
GERMAN_ADVERTISING_POLICY = ("DE", "bsre-de-offplan-ads-local-notice-v2")


def regional_advertising_policy(path, release):
    if path == GERMAN_ADVERTISING_ROUTE and release in WITHDRAWAL_RELEASES:
        return GERMAN_ADVERTISING_POLICY
    return REGIONAL_ADVERTISING_POLICIES.get(path)
