from datetime import datetime, timedelta

import pytest

from news_digest.config import TIMEZONE
from news_digest.models import Article, Source

NOW = datetime(2026, 12, 21, 7, 15, tzinfo=TIMEZONE)
ARTICLE_TEXT = (
    "Example Lab released a coding model with 12 billion parameters on Monday. "
    "It is free to download and runs on a laptop."
)


@pytest.fixture
def now() -> datetime:
    return NOW


@pytest.fixture
def make_article():
    def build(
        title="Example Lab releases a coding model",
        url="https://example.com/model",
        text=ARTICLE_TEXT,
        hours_old=2,
        source_name="Example News",
        is_first_party=False,
        needs_ai_filter=False,
    ) -> Article:
        return Article(
            title=title,
            url=url,
            text=text,
            published_at=NOW - timedelta(hours=hours_old),
            source=Source(
                name=source_name,
                url="https://example.com/feed",
                is_first_party=is_first_party,
                needs_ai_filter=needs_ai_filter,
            ),
        )

    return build
