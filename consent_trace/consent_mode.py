"""Google Consent Mode signals as they appear on the wire.

Google tags attach two query parameters to their requests:

* ``gcs`` (documented): ``G1xy`` where x is ad_storage and y is
  analytics_storage, 1 = granted, 0 = denied.
* ``gcd`` (not officially documented): one letter per signal, in the order
  ad_storage, analytics_storage, ad_user_data, ad_personalization. The letter
  meanings below come from community reverse engineering, so decoded ``gcd``
  values are reported as an aid and the raw string is always kept next to them.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

GCD_SIGNALS = ("ad_storage", "analytics_storage", "ad_user_data", "ad_personalization")
_GCS_STATE = {"1": "granted", "0": "denied", "-": "not_set"}
_GCD_LETTERS = {
    "l": "not_set",
    "p": "denied (default, no update)",
    "q": "denied (default and update)",
    "t": "granted (default, no update)",
    "r": "granted (default denied, updated to granted)",
    "m": "denied (update only)",
    "n": "granted (update only)",
    "u": "denied (default granted, updated to denied)",
    "v": "granted (default and update)",
}
_GOOGLE_HOST = re.compile(
    r"(^|\.)(google-analytics\.com|analytics\.google\.com|doubleclick\.net|googleadservices\.com|"
    r"googlesyndication\.com|googletagmanager\.com|google\.[a-z.]{2,6})$"
)


def parse_gcs(value: str) -> dict[str, str] | None:
    match = re.fullmatch(r"G1([01-])([01-])", value or "")
    if not match:
        return None
    return {
        "ad_storage": _GCS_STATE[match.group(1)],
        "analytics_storage": _GCS_STATE[match.group(2)],
    }


def parse_gcd(value: str) -> dict[str, str] | None:
    # "13r3r3r2r5l1": a version digit, then a separator and a letter per signal.
    # Read by position (2, 4, 6, 8): the separator is not always a digit
    # ("13r3rPr2r5l1"), and a letter this table does not know stays in its place.
    value = value or ""
    letters = [value[i] for i in (2, 4, 6, 8)] if len(value) >= 9 and value[0].isdigit() else []
    if len(letters) < 4 or not all(letter.isalpha() for letter in letters):
        return None
    return {
        signal: _GCD_LETTERS.get(letter, f"unknown ({letter})")
        for signal, letter in zip(GCD_SIGNALS, letters)
    }


def signals_from_url(url: str) -> dict[str, str] | None:
    """Return the raw gcs/gcd values carried by a Google request, if any."""
    parts = urlsplit(url)
    if "gcs=" not in parts.query and "gcd=" not in parts.query:
        return None
    query = parse_qs(parts.query)
    gcs = (query.get("gcs") or [""])[0]
    gcd = (query.get("gcd") or [""])[0]
    if not gcs and not gcd:
        return None
    # First-party (server-side) tagging keeps the same parameters on the
    # site's own host, so the host is not used to reject a signal, only noted.
    return {
        "gcs": gcs,
        "gcd": gcd,
        "google_host": "yes" if _GOOGLE_HOST.search(parts.hostname or "") else "no",
    }


def describe_gcs(value: str) -> str:
    parsed = parse_gcs(value)
    if not parsed:
        return value
    return f"{value} (ad_storage={parsed['ad_storage']}, analytics_storage={parsed['analytics_storage']})"
