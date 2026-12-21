"""Format the digest and deliver it through the Telegram Bot API."""

import time
from dataclasses import dataclass, field
from datetime import datetime
from html import escape

import requests

from news_digest.models import Digest, DigestItem
from news_digest.text import shorten

MAX_MESSAGE_CHARACTERS = 4000
MAX_HEADLINE_CHARACTERS = 200
MAX_SUMMARY_CHARACTERS = 700
MAX_REASON_CHARACTERS = 300
TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 3
DEFAULT_RETRY_SECONDS = 5
LONGEST_RETRY_SECONDS = 60


class DeliveryError(Exception):
    """Telegram did not accept a message."""


@dataclass(frozen=True, slots=True)
class TelegramChat:
    chat_id: str
    token: str = field(repr=False)

    def send(self, message: str) -> None:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = self._post(message)
            if response.ok:
                return
            is_temporary = response.status_code == 429 or response.status_code >= 500
            if not is_temporary or attempt == MAX_ATTEMPTS:
                raise DeliveryError(f"Telegram returned HTTP {response.status_code}")
            time.sleep(_retry_delay(response))

    def _post(self, message: str) -> requests.Response:
        try:
            return requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                    "link_preview_options": {"is_disabled": True},
                },
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException as error:
            # The original error contains the URL, and the URL contains the token.
            raise DeliveryError(type(error).__name__) from None


def format_messages(digest: Digest, now: datetime) -> list[str]:
    """Build HTML messages, splitting only between stories so tags stay intact."""
    blocks = [
        f"<b>AI digest · {now:%d.%m.%Y}</b>",
        *(_format_item(number, item) for number, item in enumerate(digest.items, start=1)),
        f"<i>{escape(digest.written_by)} · "
        f"{digest.working_sources}/{digest.total_sources} sources</i>",
    ]
    messages = [blocks[0]]
    for block in blocks[1:]:
        extended = f"{messages[-1]}\n\n{block}"
        if len(extended) <= MAX_MESSAGE_CHARACTERS:
            messages[-1] = extended
        else:
            messages.append(block)
    return messages


def _format_item(number: int, item: DigestItem) -> str:
    lines = [f"<b>{number}. {escape(shorten(item.headline, MAX_HEADLINE_CHARACTERS))}</b>"]
    if item.summary:
        lines.append(escape(shorten(item.summary, MAX_SUMMARY_CHARACTERS)))
    if item.why_it_matters:
        lines.append(f"<i>{escape(shorten(item.why_it_matters, MAX_REASON_CHARACTERS))}</i>")
    lines.append(f'<a href="{escape(item.url)}">{escape(item.source_name)}</a>')
    return "\n".join(lines)


def _retry_delay(response: requests.Response) -> int:
    try:
        requested = int(response.json()["parameters"]["retry_after"])
    except (ValueError, KeyError, TypeError):
        return DEFAULT_RETRY_SECONDS
    return min(requested, LONGEST_RETRY_SECONDS)
