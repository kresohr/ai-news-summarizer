"""Check what a model wrote against the article it was writing about.

Links and source names always come from the feed, never from the model. A summary
that contains a number its article does not is replaced by the source's own words.
This catches invented figures, not every possible mistake.
"""

import logging
import re

from news_digest.models import Article, DigestItem, Draft
from news_digest.text import shorten

MIN_TEXT_TO_SUMMARIZE = 80
MAX_EXCERPT_CHARACTERS = 320

logger = logging.getLogger(__name__)


def check_drafts(drafts: list[Draft], articles: list[Article], max_items: int) -> list[DigestItem]:
    """Turn drafts into digest items, ignoring unknown and repeated articles."""
    draft_by_article: dict[int, Draft] = {}
    for draft in drafts:
        if 0 <= draft.article_id < len(articles):
            draft_by_article.setdefault(draft.article_id, draft)
    checked = [
        _check(draft, articles[article_id]) for article_id, draft in draft_by_article.items()
    ]
    return checked[:max_items]


def quote_article(article: Article) -> DigestItem:
    """Describe an article in its source's own words, without any AI."""
    return DigestItem(
        headline=article.title,
        summary=shorten(article.text, MAX_EXCERPT_CHARACTERS),
        why_it_matters="",
        source_name=article.source.name,
        url=article.url,
        title=article.title,
        text=article.text,
    )


def _check(draft: Draft, article: Article) -> DigestItem:
    if len(article.text) < MIN_TEXT_TO_SUMMARIZE:
        return quote_article(article)
    known_numbers = _numbers(f"{article.title} {article.text}")
    invented = _numbers(f"{draft.headline} {draft.summary}") - known_numbers
    if invented:
        logger.warning("Quoted %s instead: unsupported number in summary", article.source.name)
        return quote_article(article)
    is_reason_supported = _numbers(draft.why_it_matters) <= known_numbers
    return DigestItem(
        headline=draft.headline,
        summary=draft.summary,
        why_it_matters=draft.why_it_matters if is_reason_supported else "",
        source_name=article.source.name,
        url=article.url,
        title=article.title,
        text=article.text,
    )


def _numbers(text: str) -> set[str]:
    """Collect numbers without separators, so 41,000 and 41.000 count as equal."""
    return {re.sub(r"[.,]", "", number) for number in re.findall(r"\d+(?:[.,]\d+)*", text)}
