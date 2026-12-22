"""Remember what was sent, so no story or day is repeated."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from news_digest.config import TIMEZONE
from news_digest.models import Article, DigestItem
from news_digest.text import canonical_url

KEEP_LINKS_FOR = timedelta(days=30)
KEEP_STORIES_FOR = timedelta(days=3)


@dataclass(frozen=True, slots=True)
class SentStory:
    """A story already sent, kept long enough to catch the same news under another link."""

    url: str
    title: str
    text: str
    sent_on: date


@dataclass(slots=True)
class History:
    last_sent_at: datetime | None = None
    sent_on_by_url: dict[str, date] = field(default_factory=dict)
    stories: list[SentStory] = field(default_factory=list)

    def contains(self, url: str) -> bool:
        return canonical_url(url) in self.sent_on_by_url

    def was_sent_on(self, day: date) -> bool:
        if self.last_sent_at is None:
            return False
        return self.last_sent_at.astimezone(TIMEZONE).date() == day

    def recent_stories(self, today: date) -> list[SentStory]:
        return [story for story in self.stories if story.sent_on >= today - KEEP_STORIES_FOR]

    def remember_visible_stories(self, articles: list[Article], today: date) -> None:
        """Fill in titles for recently sent links that are still in the feeds.

        Older history files stored only links. Without the title, the same story
        could return tomorrow under a different outlet's address.
        """
        known = {story.url for story in self.stories}
        for article in articles:
            url = canonical_url(article.url)
            sent_on = self.sent_on_by_url.get(url)
            if sent_on is None or url in known or sent_on < today - KEEP_STORIES_FOR:
                continue
            self.stories.append(
                SentStory(url=url, title=article.title, text=article.text, sent_on=sent_on)
            )
            known.add(url)

    def record(
        self,
        urls: list[str],
        sent_at: datetime,
        items: list[DigestItem] | None = None,
    ) -> None:
        today = sent_at.astimezone(TIMEZONE).date()
        self.last_sent_at = sent_at
        self.sent_on_by_url |= {canonical_url(url): today for url in urls}
        self.sent_on_by_url = {
            url: sent_on
            for url, sent_on in self.sent_on_by_url.items()
            if sent_on >= today - KEEP_LINKS_FOR
        }
        if items:
            kept = {story.url: story for story in self.stories}
            for item in items:
                if not item.title:
                    continue
                kept[canonical_url(item.url)] = SentStory(
                    url=canonical_url(item.url),
                    title=item.title,
                    text=item.text,
                    sent_on=today,
                )
            self.stories = list(kept.values())
        self.stories = [
            story for story in self.stories if story.sent_on >= today - KEEP_STORIES_FOR
        ]


def load_history(path: Path) -> History:
    """Load sent.json. A damaged file raises, because guessing could resend old news."""
    if not path.exists():
        return History()
    stored = json.loads(path.read_text(encoding="utf-8"))
    return History(
        last_sent_at=_read_last_sent_at(stored),
        sent_on_by_url={
            canonical_url(url): date.fromisoformat(sent_on)
            for url, sent_on in stored.get("links", {}).items()
        },
        stories=[
            SentStory(
                url=canonical_url(entry["url"]),
                title=entry.get("title", ""),
                text=entry.get("text", ""),
                sent_on=date.fromisoformat(entry["sent_on"]),
            )
            for entry in stored.get("stories", [])
        ],
    )


def save_history(history: History, path: Path) -> None:
    stored = {
        "last_sent_at": history.last_sent_at.isoformat() if history.last_sent_at else None,
        "links": {url: sent_on.isoformat() for url, sent_on in history.sent_on_by_url.items()},
        "stories": [
            {
                "url": story.url,
                "title": story.title,
                "text": story.text,
                "sent_on": story.sent_on.isoformat(),
            }
            for story in sorted(history.stories, key=lambda story: story.url)
        ],
    }
    path.write_text(json.dumps(stored, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _read_last_sent_at(stored: dict) -> datetime | None:
    if stored.get("last_sent_at"):
        return datetime.fromisoformat(stored["last_sent_at"])
    if stored.get("last_sent_date"):  # Version 1 stored only the day.
        return datetime.combine(
            date.fromisoformat(stored["last_sent_date"]), time.min, tzinfo=TIMEZONE
        )
    return None
