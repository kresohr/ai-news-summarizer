from dataclasses import dataclass, replace
from datetime import timedelta

import pytest

from news_digest import main as app
from news_digest.config import Settings
from news_digest.feeds import FetchResult
from news_digest.history import History, load_history, save_history
from news_digest.models import Draft
from news_digest.summarizers import Brief, SummaryError
from news_digest.telegram import DeliveryError, TelegramChat

SETTINGS = Settings.from_environment({"TG_TOKEN": "t", "TG_CHAT_ID": "1"})


@dataclass
class FakeWriter:
    name: str
    drafts: list[Draft] | None = None

    def summarize(self, brief):
        if self.drafts is None:
            raise SummaryError("HTTP 404")
        return self.drafts


@pytest.fixture
def sent_messages(monkeypatch):
    messages = []
    monkeypatch.setattr(TelegramChat, "send", lambda _, message: messages.append(message))
    return messages


@pytest.fixture
def history_file(monkeypatch, tmp_path):
    path = tmp_path / "sent.json"
    monkeypatch.setattr(app, "HISTORY_FILE", path)
    return path


@pytest.fixture
def one_article(monkeypatch, make_article):
    article = make_article()
    monkeypatch.setattr(app, "fetch_articles", lambda _: FetchResult([article], 25))
    return article


@pytest.mark.parametrize(
    ("hour", "days_since_last", "expected"),
    [(5, 1, False), (6, 1, True), (16, 1, True), (23, 12, True), (16, 0, False)],
)
def test_digest_is_due_once_a_day_however_late_github_starts(now, hour, days_since_last, expected):
    history = History(last_sent_at=now - timedelta(days=days_since_last))

    assert app.is_due(history, now.replace(hour=hour)) is expected


def test_next_writer_takes_over(make_article):
    brief = Brief([make_article()], "", "English", 8)
    draft = Draft(article_id=0, headline="Headline", summary="Summary.", why_it_matters="")

    items, written_by = app.write_items(brief, [FakeWriter("First"), FakeWriter("Second", [draft])])

    assert written_by == "Second"
    assert items[0].headline == "Headline"


def test_writer_cannot_keep_two_copies_of_one_story(make_article):
    first = make_article(
        title="Claude Opus 5.6 and Claude Sonnet 5.6 in GitHub Copilot",
        url="https://github.example/copilot",
        text="Claude Opus 5.6 and Claude Sonnet 5.6 are now available in GitHub Copilot.",
    )
    second = make_article(
        title="How to prompt Claude Opus 5.6 according to Anthropic's new guide",
        url="https://news.example/guide",
        text="Anthropic has published a guide to Claude Opus 5.6.",
    )
    brief = Brief([first, second], "", "English", 8)
    drafts = [
        Draft(
            article_id=0,
            headline="Copilot gets Opus",
            summary="It is available.",
            why_it_matters="",
        ),
        Draft(
            article_id=1,
            headline="How to prompt Opus",
            summary="A guide is out.",
            why_it_matters="",
        ),
    ]

    items, written_by = app.write_items(brief, [FakeWriter("Writer", drafts)])

    assert written_by == "Writer"
    assert [item.url for item in items] == [first.url]


def test_sources_are_quoted_when_every_writer_fails(make_article):
    article = make_article()
    brief = Brief([article], "", "English", 8)

    items, written_by = app.write_items(brief, [FakeWriter("First")])

    assert written_by == "Source excerpts, no AI"
    assert items[0].headline == article.title


def test_second_run_on_the_same_day_sends_nothing(sent_messages, history_file, one_article, now):
    assert app.deliver(SETTINGS, now) == 0
    assert app.deliver(SETTINGS, now + timedelta(hours=3)) == 0

    assert len(sent_messages) == 1
    saved = load_history(history_file)
    assert saved.contains(one_article.url)
    assert saved.stories[0].title == one_article.title


def test_manual_run_ignores_the_schedule(sent_messages, history_file, one_article, now):
    save_history(History(last_sent_at=now), history_file)

    app.deliver(replace(SETTINGS, is_manual_run=True), now)

    assert len(sent_messages) == 1


def test_failed_delivery_is_not_remembered(monkeypatch, history_file, one_article, now):
    def fail(*_):
        raise DeliveryError("HTTP 400")

    monkeypatch.setattr(TelegramChat, "send", fail)

    assert app.deliver(SETTINGS, now) == 1
    assert not history_file.exists()


def test_missing_telegram_settings_stop_delivery(now):
    assert app.deliver(Settings.from_environment({}), now) == 1


def test_first_run_with_no_history_is_due(now):
    assert app.is_due(History(), now) is True
    assert app.is_due(History(), now.replace(hour=5)) is False


def test_dry_run_prints_without_sending_or_saving(
    monkeypatch, sent_messages, history_file, one_article, now, capsys
):
    monkeypatch.setattr(app, "available_summarizers", lambda _: [])

    assert app.preview(SETTINGS, now) == 0

    printed = capsys.readouterr().out
    assert one_article.title in printed
    assert sent_messages == []
    assert not history_file.exists()


def test_nothing_new_sends_nothing(monkeypatch, sent_messages, history_file, now):
    monkeypatch.setattr(app, "fetch_articles", lambda _: FetchResult([], 25))

    assert app.deliver(SETTINGS, now) == 0
    assert sent_messages == []
    assert not history_file.exists()


def test_reader_is_warned_when_every_feed_fails(monkeypatch, sent_messages, history_file, now):
    monkeypatch.setattr(app, "fetch_articles", lambda _: FetchResult([], 0))

    assert app.deliver(SETTINGS, now) == 1
    assert "could not be built" in sent_messages[0]
