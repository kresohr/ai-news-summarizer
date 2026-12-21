"""Download and parse the trusted feeds."""

import calendar
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser
import requests

from news_digest.models import Article, Source
from news_digest.text import canonical_url, shorten, strip_html

USER_AGENT = "ai-daily-digest/2.0 (+https://github.com/kresohr/ai-news-summarizer)"
TIMEOUT_SECONDS = 20
PARALLEL_DOWNLOADS = 8
MAX_ARTICLE_CHARACTERS = 900

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FetchResult:
    articles: list[Article]
    working_sources: int


def fetch_articles(sources: list[Source]) -> FetchResult:
    """Read every feed. A broken feed is logged and skipped."""
    with ThreadPoolExecutor(max_workers=PARALLEL_DOWNLOADS) as pool:
        results = list(pool.map(_fetch_or_none, sources))
    working = [articles for articles in results if articles is not None]
    return FetchResult(
        articles=[article for articles in working for article in articles],
        working_sources=len(working),
    )


def parse_feed(content: bytes, source: Source) -> list[Article]:
    feed = feedparser.parse(content)
    if feed.bozo and not feed.entries:
        raise ValueError("not a readable feed")
    parsed = (_to_article(entry, source) for entry in feed.entries)
    return [article for article in parsed if article is not None]


def _fetch_or_none(source: Source) -> list[Article] | None:
    try:
        response = requests.get(
            source.url, timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}
        )
        response.raise_for_status()
        return parse_feed(response.content, source)
    except (requests.RequestException, ValueError) as error:
        logger.warning("Feed failed: %s (%s)", source.name, error)
        return None


def _to_article(entry: feedparser.FeedParserDict, source: Source) -> Article | None:
    """Return None when a post lacks a title, a web link or a date we can trust."""
    title = strip_html(entry.get("title", ""))
    link = entry.get("link", "")
    published = entry.get("published_parsed") or entry.get("updated_parsed")
    if not title or not link.startswith("http") or not published:
        return None
    return Article(
        title=title,
        url=canonical_url(link),
        text=shorten(_body_text(entry), MAX_ARTICLE_CHARACTERS),
        published_at=datetime.fromtimestamp(calendar.timegm(published), tz=UTC),
        source=source,
    )


def _body_text(entry: feedparser.FeedParserDict) -> str:
    """Use the full text when the feed carries it, otherwise its short description."""
    bodies = [part.get("value", "") for part in entry.get("content", [])]
    bodies.append(entry.get("summary", ""))
    return max((strip_html(body) for body in bodies), key=len)
