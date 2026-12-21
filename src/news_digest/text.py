"""Small text helpers shared by several steps."""

import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMETERS = {"at_medium", "at_campaign", "fbclid", "gclid", "ref"}


def strip_html(markup: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", markup)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def shorten(text: str, limit: int) -> str:
    """Cut at a sentence end when there is a good one, otherwise between words."""
    if len(text) <= limit:
        return text
    clipped = text[: limit - 1]
    sentence_end = max(clipped.rfind(mark) for mark in (". ", "! ", "? "))
    if sentence_end >= limit // 2:
        return clipped[: sentence_end + 1]
    return clipped.rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def canonical_url(url: str) -> str:
    """Drop fragments and tracking parameters so one story has one address."""
    parts = urlsplit(url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.startswith("utm_") and key not in TRACKING_PARAMETERS
    ]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))
