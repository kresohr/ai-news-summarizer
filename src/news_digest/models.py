"""The data that flows through the digest, from feed to Telegram message."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Source:
    """A trusted feed listed in sources.toml."""

    name: str
    url: str
    is_first_party: bool
    needs_ai_filter: bool = False


@dataclass(frozen=True, slots=True)
class Article:
    """One story exactly as its source published it."""

    title: str
    url: str
    text: str
    published_at: datetime
    source: Source


@dataclass(frozen=True, slots=True)
class Draft:
    """What a model wrote about one article, before it has been checked."""

    article_id: int
    headline: str
    summary: str
    why_it_matters: str


@dataclass(frozen=True, slots=True)
class DigestItem:
    """One checked story, ready to send."""

    headline: str
    summary: str
    why_it_matters: str
    source_name: str
    url: str
    title: str = ""
    text: str = ""


@dataclass(frozen=True, slots=True)
class Digest:
    items: list[DigestItem]
    written_by: str
    working_sources: int
    total_sources: int
