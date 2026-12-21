"""Remember what was sent, so no story or day is repeated."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from news_digest.config import TIMEZONE
from news_digest.text import canonical_url

KEEP_LINKS_FOR = timedelta(days=30)


@dataclass(slots=True)
class History:
    last_sent_at: datetime | None = None
    sent_on_by_url: dict[str, date] = field(default_factory=dict)

    def contains(self, url: str) -> bool:
        return canonical_url(url) in self.sent_on_by_url

    def was_sent_on(self, day: date) -> bool:
        if self.last_sent_at is None:
            return False
        return self.last_sent_at.astimezone(TIMEZONE).date() == day

    def record(self, urls: list[str], sent_at: datetime) -> None:
        today = sent_at.astimezone(TIMEZONE).date()
        self.last_sent_at = sent_at
        self.sent_on_by_url |= {canonical_url(url): today for url in urls}
        self.sent_on_by_url = {
            url: sent_on
            for url, sent_on in self.sent_on_by_url.items()
            if sent_on >= today - KEEP_LINKS_FOR
        }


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
    )


def save_history(history: History, path: Path) -> None:
    stored = {
        "last_sent_at": history.last_sent_at.isoformat() if history.last_sent_at else None,
        "links": {url: sent_on.isoformat() for url, sent_on in history.sent_on_by_url.items()},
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
