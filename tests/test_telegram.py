import json

import pytest
import requests

from news_digest import telegram
from news_digest.models import Digest, DigestItem
from news_digest.telegram import DeliveryError, TelegramChat, format_messages


@pytest.fixture
def chat():
    return TelegramChat(chat_id="1", token="secret-token")


def make_digest(count=1, headline="Title", summary="Text", url="https://example.com/a"):
    item = DigestItem(
        headline=headline, summary=summary, why_it_matters="", source_name="Example", url=url
    )
    return Digest(items=[item] * count, written_by="Gemma 4", working_sources=24, total_sources=25)


def reply(status, body=None):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body or {}).encode()
    return response


def test_html_is_escaped(now):
    digest = make_digest(headline="A <b> & B", url='https://example.com/?a=1&b="2"')

    [message] = format_messages(digest, now)

    assert "A &lt;b&gt; &amp; B" in message
    assert 'href="https://example.com/?a=1&amp;b=&quot;2&quot;"' in message
    assert "Gemma 4 · 24/25 sources" in message


def test_long_digest_is_split_between_stories(now):
    messages = format_messages(make_digest(count=8, summary="word " * 300), now)

    assert len(messages) > 1
    for message in messages:
        assert len(message) <= telegram.MAX_MESSAGE_CHARACTERS
        assert message.count("<b>") == message.count("</b>")
        assert message.count("<a ") == message.count("</a>")


def test_rate_limit_is_respected(monkeypatch, chat):
    replies = iter([reply(429, {"parameters": {"retry_after": 7}}), reply(200)])
    waits = []
    monkeypatch.setattr(telegram.requests, "post", lambda *_, **__: next(replies))
    monkeypatch.setattr(telegram.time, "sleep", waits.append)

    chat.send("hello")

    assert waits == [7]


def test_rejected_message_raises_without_retrying(monkeypatch, chat):
    replies = iter([reply(400)])
    monkeypatch.setattr(telegram.requests, "post", lambda *_, **__: next(replies))

    with pytest.raises(DeliveryError, match="400"):
        chat.send("hello")


def test_connection_errors_do_not_reveal_the_token(monkeypatch, chat):
    def fail(url, **_):
        raise requests.ConnectionError(f"cannot reach {url}")

    monkeypatch.setattr(telegram.requests, "post", fail)

    with pytest.raises(DeliveryError) as caught:
        chat.send("hello")

    assert "secret-token" not in str(caught.value)
    assert "secret-token" not in repr(chat)
    assert caught.value.__suppress_context__
