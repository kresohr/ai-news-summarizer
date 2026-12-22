from datetime import UTC, datetime

import pytest
import requests

from news_digest import feeds
from news_digest.config import load_sources
from news_digest.models import Source

SOURCE = Source(name="Example", url="https://example.com/feed", is_first_party=False)

RSS = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item>
  <title>Model &amp; tools</title>
  <link>https://example.com/a?utm_source=rss&amp;id=7#top</link>
  <description>Short.</description>
  <content:encoded><![CDATA[<p>The <b>full</b> story text.</p>]]></content:encoded>
  <pubDate>Mon, 21 Dec 2026 05:00:00 GMT</pubDate>
</item>
<item><title>No date</title><link>https://example.com/b</link></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom"><entry>
  <title>Atom post</title>
  <link href="https://example.com/atom"/>
  <updated>2026-12-21T05:00:00Z</updated>
  <summary>Atom summary</summary>
</entry></feed>"""


def test_rss_prefers_full_text_and_cleans_links():
    [article] = feeds.parse_feed(RSS, SOURCE)

    assert article.title == "Model & tools"
    assert article.url == "https://example.com/a?id=7"
    assert article.text == "The full story text."
    assert article.published_at == datetime(2026, 12, 21, 5, tzinfo=UTC)


def test_atom_is_supported():
    [article] = feeds.parse_feed(ATOM, SOURCE)

    assert article.url == "https://example.com/atom"
    assert article.text == "Atom summary"


def test_unreadable_feed_is_rejected():
    with pytest.raises(ValueError):
        feeds.parse_feed(b"<html><body>Blocked", SOURCE)


def test_one_broken_feed_does_not_stop_the_others(monkeypatch):
    broken = Source(name="Broken", url="https://broken.example/feed", is_first_party=False)

    def fake_get(url, **_):
        if url == broken.url:
            raise requests.ConnectionError("offline")
        response = requests.Response()
        response.status_code = 200
        response._content = ATOM
        return response

    monkeypatch.setattr(feeds.requests, "get", fake_get)

    result = feeds.fetch_articles([broken, SOURCE])

    assert result.working_sources == 1
    assert [article.title for article in result.articles] == ["Atom post"]


def test_http_error_skips_the_feed(monkeypatch):
    def fake_get(url, **_):
        response = requests.Response()
        response.status_code = 503
        response.url = url
        return response

    monkeypatch.setattr(feeds.requests, "get", fake_get)

    result = feeds.fetch_articles([SOURCE])

    assert result.working_sources == 0
    assert result.articles == []


def test_posts_without_a_title_link_or_date_are_dropped():
    feed = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title></title><link>https://example.com/no-title</link>
  <pubDate>Mon, 21 Dec 2026 05:00:00 GMT</pubDate></item>
<item><title>No link</title><link>ftp://example.com/file</link>
  <pubDate>Mon, 21 Dec 2026 05:00:00 GMT</pubDate></item>
<item><title>No date</title><link>https://example.com/no-date</link></item>
<item><title>Kept</title><link>https://example.com/kept</link>
  <pubDate>Mon, 21 Dec 2026 05:00:00 GMT</pubDate>
  <description>A usable post.</description></item>
</channel></rss>"""

    [article] = feeds.parse_feed(feed, SOURCE)

    assert article.title == "Kept"
    assert article.url == "https://example.com/kept"


def test_article_text_is_capped():
    body = "word " * 400
    feed = f"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>Long post</title><link>https://example.com/long</link>
  <pubDate>Mon, 21 Dec 2026 05:00:00 GMT</pubDate>
  <description>{body}</description></item>
</channel></rss>""".encode()

    [article] = feeds.parse_feed(feed, SOURCE)

    assert len(article.text) <= feeds.MAX_ARTICLE_CHARACTERS
    assert article.text.endswith("…")


def test_project_source_list_is_valid():
    sources = load_sources()

    assert len({source.name for source in sources}) == len(sources)
    assert len({source.url for source in sources}) == len(sources)
    assert all(source.url.startswith("https://") for source in sources)
