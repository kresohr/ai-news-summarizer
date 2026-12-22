import json
from datetime import date, timedelta

import pytest

from news_digest.grounding import quote_article
from news_digest.history import History, load_history, save_history


def test_history_survives_saving_and_loading(tmp_path, now):
    path = tmp_path / "sent.json"
    history = History()
    history.record(["https://example.com/a?utm_source=x"], now)

    save_history(history, path)
    loaded = load_history(path)

    assert loaded == history
    assert loaded.contains("https://example.com/a")
    assert loaded.was_sent_on(now.date())


def test_sent_stories_survive_saving_and_loading(tmp_path, now, make_article):
    path = tmp_path / "sent.json"
    article = make_article()
    history = History()
    history.record([article.url], now, [quote_article(article)])

    save_history(history, path)
    loaded = load_history(path)

    assert loaded.stories[0].title == article.title
    assert loaded.recent_stories(now.date())[0].url == article.url


def test_version_1_file_is_understood(tmp_path):
    path = tmp_path / "sent.json"
    path.write_text(
        json.dumps(
            {"last_sent_date": "2026-12-09", "links": {"https://example.com/a": "2026-12-09"}}
        )
    )

    history = load_history(path)

    assert history.was_sent_on(date(2026, 12, 9))
    assert history.contains("https://example.com/a")


def test_links_older_than_30_days_are_forgotten(now):
    history = History()
    history.record(["https://example.com/old"], now - timedelta(days=31))
    history.record(["https://example.com/new"], now)

    assert not history.contains("https://example.com/old")
    assert history.contains("https://example.com/new")


def test_missing_file_loads_as_empty_history(tmp_path):
    history = load_history(tmp_path / "missing.json")

    assert history.last_sent_at is None
    assert history.sent_on_by_url == {}
    assert history.stories == []


def test_story_memory_is_dropped_after_three_days(now, make_article):
    article = make_article()
    history = History()
    history.record([article.url], now - timedelta(days=4), [quote_article(article)])
    history.record(
        ["https://example.com/new"],
        now,
        [quote_article(make_article(url="https://example.com/new"))],
    )

    assert history.contains(article.url)
    assert all(story.url != article.url for story in history.stories)
    assert history.recent_stories(now.date())


def test_damaged_file_is_not_silently_reset(tmp_path):
    path = tmp_path / "sent.json"
    path.write_text("{broken")

    with pytest.raises(json.JSONDecodeError):
        load_history(path)
