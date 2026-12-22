"""Run the digest: fetch, select, write, check, send, remember."""

import argparse
import logging
import sys
from datetime import datetime

from news_digest.config import (
    HISTORY_FILE,
    TIMEZONE,
    Settings,
    load_profile,
    load_sources,
)
from news_digest.feeds import fetch_articles
from news_digest.grounding import check_drafts, quote_article
from news_digest.history import History, load_history, save_history
from news_digest.models import Digest, DigestItem
from news_digest.selection import drop_repeated_stories, select_candidates
from news_digest.summarizers import Brief, Summarizer, SummaryError, available_summarizers
from news_digest.telegram import DeliveryError, TelegramChat, format_messages

MAX_ITEMS = 8
EARLIEST_HOUR = 6

logger = logging.getLogger(__name__)


class DigestError(Exception):
    """The digest could not be built."""


def main(arguments: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(prog="news_digest", description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="build a real digest and print it, without sending or remembering it",
    )
    options = parser.parse_args(arguments)
    settings = Settings.from_environment()
    now = datetime.now(TIMEZONE)
    if options.dry_run:
        return preview(settings, now)
    return deliver(settings, now)


def preview(settings: Settings, now: datetime) -> int:
    digest = build_digest(settings, load_history(HISTORY_FILE), now)
    if digest is None:
        print("Nothing new to report.")
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n\n--- next message ---\n\n".join(format_messages(digest, now)))
    return 0


def deliver(settings: Settings, now: datetime) -> int:
    if not settings.telegram_token or not settings.telegram_chat_id:
        logger.error("TG_TOKEN and TG_CHAT_ID are required")
        return 1
    history = load_history(HISTORY_FILE)
    if not settings.is_manual_run and not is_due(history, now):
        logger.info("Not due at %s, last sent %s", f"{now:%H:%M}", history.last_sent_at)
        return 0

    chat = TelegramChat(chat_id=settings.telegram_chat_id, token=settings.telegram_token)
    try:
        digest = build_digest(settings, history, now)
        if digest is None:
            logger.info("Nothing new to report")
            return 0
        for message in format_messages(digest, now):
            chat.send(message)
    except DigestError as error:
        logger.error("%s", error)
        _warn_reader(chat)
        return 1
    except DeliveryError as error:
        logger.error("%s", error)
        return 1

    history.record([item.url for item in digest.items], now, digest.items)
    save_history(history, HISTORY_FILE)
    logger.info("Sent %d items written by %s", len(digest.items), digest.written_by)
    return 0


def is_due(history: History, now: datetime) -> bool:
    """One digest per day, at the first run after the earliest hour."""
    return now.hour >= EARLIEST_HOUR and not history.was_sent_on(now.date())


def build_digest(settings: Settings, history: History, now: datetime) -> Digest | None:
    sources = load_sources()
    fetched = fetch_articles(sources)
    if fetched.working_sources == 0:
        raise DigestError("Every feed failed")
    candidates = select_candidates(fetched.articles, history, now)
    logger.info(
        "%d/%d feeds, %d articles, %d candidates",
        fetched.working_sources,
        len(sources),
        len(fetched.articles),
        len(candidates),
    )
    if not candidates:
        return None

    brief = Brief(
        articles=candidates,
        reader_profile=load_profile(),
        language=settings.language,
        max_items=MAX_ITEMS,
    )
    items, written_by = write_items(brief, available_summarizers(settings))
    return Digest(
        items=items,
        written_by=written_by,
        working_sources=fetched.working_sources,
        total_sources=len(sources),
    )


def write_items(brief: Brief, summarizers: list[Summarizer]) -> tuple[list[DigestItem], str]:
    """Use the first writer that succeeds, or quote the sources if none does."""
    for summarizer in summarizers:
        try:
            drafts = summarizer.summarize(brief)
        except SummaryError as error:
            logger.warning("%s failed: %s", summarizer.name, error)
            continue
        items = drop_repeated_stories(
            check_drafts(drafts, brief.articles, brief.max_items), brief.articles
        )
        if items:
            return items, summarizer.name
        logger.warning("%s chose no known articles", summarizer.name)
    quoted = drop_repeated_stories(
        [quote_article(article) for article in brief.articles], brief.articles
    )
    return quoted[: brief.max_items], "Source excerpts, no AI"


def _warn_reader(chat: TelegramChat) -> None:
    try:
        chat.send("Warning: today's AI digest could not be built.")
    except DeliveryError as error:
        logger.error("%s", error)
