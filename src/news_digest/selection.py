"""Decide which articles are worth showing to the writer."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import zip_longest

from news_digest.history import History
from news_digest.models import Article

MAX_CANDIDATES = 24
MAX_PER_SOURCE = 3
SHORTEST_LOOKBACK = timedelta(hours=30)
LONGEST_LOOKBACK = timedelta(hours=72)
DUPLICATE_TITLE_OVERLAP = 0.6

AI_TERMS = re.compile(
    r"\b(?:AI|LLMs?|GPT(?:-[\w.]+)?"
    r"|(?i:artificial intelligence|machine learning|deep learning|neural networks?"
    r"|generative|agentic|chatbots?|chatgpt|openai|anthropic|copilot|deepseek|hugging face))\b"
)
COMMON_WORDS = frozenset(
    {"a", "an", "and", "are", "as", "at", "by", "for", "from", "has", "how", "in"}
    | {"is", "it", "its", "new", "of", "on", "or", "that", "the", "to", "with"}
)


def select_candidates(articles: list[Article], history: History, now: datetime) -> list[Article]:
    """Return fresh, unseen, distinct AI stories, mixed across sources."""
    oldest_allowed = now - _lookback(history, now)
    eligible = [
        article
        for article in articles
        if oldest_allowed <= article.published_at <= now
        and not history.contains(article.url)
        and _is_about_ai(article)
    ]
    return _mix_sources(_drop_duplicates(eligible))[:MAX_CANDIDATES]


def _lookback(history: History, now: datetime) -> timedelta:
    """Reach back to the last digest, so a missed day does not lose its news."""
    if history.last_sent_at is None:
        return SHORTEST_LOOKBACK
    return min(max(now - history.last_sent_at, SHORTEST_LOOKBACK), LONGEST_LOOKBACK)


def _is_about_ai(article: Article) -> bool:
    if not article.source.needs_ai_filter:
        return True
    return AI_TERMS.search(f"{article.title} {article.text}") is not None


def _drop_duplicates(articles: list[Article]) -> list[Article]:
    """Keep one article per story, preferring first-party posts, then the newest."""
    by_preference = sorted(
        articles,
        key=lambda article: (article.source.is_first_party, article.published_at),
        reverse=True,
    )
    kept: list[Article] = []
    for article in by_preference:
        if not any(_is_same_story(article, other) for other in kept):
            kept.append(article)
    return kept


def _is_same_story(first: Article, second: Article) -> bool:
    if first.url == second.url:
        return True
    first_words, second_words = _title_words(first), _title_words(second)
    if not first_words or not second_words:
        return False
    overlap = len(first_words & second_words) / len(first_words | second_words)
    return overlap >= DUPLICATE_TITLE_OVERLAP


def _title_words(article: Article) -> set[str]:
    return set(re.findall(r"[\w.]+", article.title.lower())) - COMMON_WORDS


def _mix_sources(articles: list[Article]) -> list[Article]:
    """Take each source's newest story first, so no busy feed crowds out the rest."""
    by_source: dict[str, list[Article]] = defaultdict(list)
    for article in sorted(articles, key=lambda article: article.published_at, reverse=True):
        if len(by_source[article.source.name]) < MAX_PER_SOURCE:
            by_source[article.source.name].append(article)
    rounds = zip_longest(*by_source.values())
    return [article for one_round in rounds for article in one_round if article is not None]
