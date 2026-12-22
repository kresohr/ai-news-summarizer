from datetime import timedelta

from news_digest.history import History
from news_digest.selection import MAX_CANDIDATES, MAX_PER_SOURCE, select_candidates


def test_old_and_future_posts_are_rejected(make_article, now):
    fresh = make_article(title="Fresh story", url="https://example.com/fresh")
    old = make_article(title="Stale report", url="https://example.com/old", hours_old=31)
    future = make_article(title="Planned event", url="https://example.com/next", hours_old=-5)

    assert select_candidates([fresh, old, future], History(), now) == [fresh]


def test_lookback_covers_a_missed_day_but_is_capped(make_article, now):
    history = History(last_sent_at=now - timedelta(days=12))
    missed = make_article(title="Missed story", url="https://example.com/missed", hours_old=70)
    ancient = make_article(title="Ancient report", url="https://example.com/ancient", hours_old=73)

    assert select_candidates([missed, ancient], history, now) == [missed]


def test_sent_articles_are_not_repeated(make_article, now):
    article = make_article()
    history = History()
    history.record([article.url], now - timedelta(days=1))

    assert select_candidates([article], history, now) == []


def test_general_feeds_are_filtered_for_ai(make_article, now):
    about_ai = make_article(
        title="Bank tests AI help desk", url="https://example.com/ai", needs_ai_filter=True
    )
    unrelated = make_article(
        title="Airline said fares rise",
        url="https://example.com/air",
        text="Tickets cost more. Officials said agents are waiting.",
        needs_ai_filter=True,
    )

    assert select_candidates([about_ai, unrelated], History(), now) == [about_ai]


def test_same_story_keeps_the_first_party_post(make_article, now):
    report = make_article(title="Example Lab releases Nova 3 model", hours_old=1)
    announcement = make_article(
        title="Example Lab releases the Nova 3 model",
        url="https://lab.example/nova-3",
        hours_old=3,
        source_name="Example Lab",
        is_first_party=True,
    )

    assert select_candidates([report, announcement], History(), now) == [announcement]


def test_rewritten_headlines_about_one_release_are_one_story(make_article, now):
    copilot = make_article(
        title="Claude Opus 5.6 and Claude Sonnet 5.6 in GitHub Copilot",
        url="https://github.example/copilot",
        text="Claude Opus 5.6 and Claude Sonnet 5.6 are now available in GitHub Copilot.",
        source_name="GitHub Changelog",
        is_first_party=True,
    )
    report = make_article(
        title="Anthropic launches Claude Opus 5.6 and Sonnet 5.6 with improved computer use",
        url="https://news.example/opus",
        text="Anthropic is rolling out Claude Opus 5.6 and Sonnet 5.6 at the same prices.",
        hours_old=1,
    )
    guide = make_article(
        title="How to prompt Claude Opus 5.6 according to Anthropic's new guide",
        url="https://news.example/guide",
        text="Anthropic has published a guide to Claude Opus 5.6.",
        hours_old=2,
        source_name="The Decoder",
    )

    assert select_candidates([report, guide, copilot], History(), now) == [copilot]


def test_same_product_launch_under_two_headlines_is_one_story(make_article, now):
    announcement = make_article(
        title="Introducing OpenAI Voyager",
        url="https://openai.example/voyager",
        source_name="OpenAI",
        is_first_party=True,
    )
    report = make_article(
        title="OpenAI launches Voyager, bringing advanced models to select companies",
        url="https://cnbc.example/voyager",
        hours_old=1,
        source_name="CNBC",
    )

    assert select_candidates([report, announcement], History(), now) == [announcement]


def test_related_but_different_stories_are_both_kept(make_article, now):
    talk = make_article(
        title="Meta Muses can now talk to each other",
        url="https://verge.example/muse-talk",
        text="Meta has given its Muse agents the ability to communicate.",
    )
    antitrust = make_article(
        title="Indian nonprofit asks regulator to block Muse on WhatsApp",
        url="https://tech.example/muse-antitrust",
        text="Meta's Muse faces an antitrust challenge in India.",
        source_name="TechCrunch",
    )

    selected = select_candidates([talk, antitrust], History(), now)

    assert {article.url for article in selected} == {talk.url, antitrust.url}


def test_a_sent_story_blocks_the_same_news_from_another_outlet(make_article, now):
    sent = make_article(
        title="Claude Opus 5.6 and Claude Sonnet 5.6 in GitHub Copilot",
        url="https://github.example/copilot",
        text="Claude Opus 5.6 and Claude Sonnet 5.6 are now available in GitHub Copilot.",
    )
    other = make_article(
        title="Anthropic launches Claude Opus 5.6 and Sonnet 5.6",
        url="https://news.example/opus",
        text="Anthropic is rolling out Claude Opus 5.6 and Sonnet 5.6.",
    )
    history = History()
    history.record([sent.url], now - timedelta(days=1))
    history.remember_visible_stories([sent], now.date())

    assert select_candidates([sent, other], history, now) == []


def test_different_versions_are_different_stories(make_article, now):
    articles = [
        make_article(title="Nova 3.1 released", url="https://example.com/31"),
        make_article(title="Nova 3.2 released", url="https://example.com/32"),
    ]

    assert len(select_candidates(articles, History(), now)) == 2


def test_candidate_list_is_capped(make_article, now):
    articles = [
        make_article(
            title=f"Unique story {n} about model{n}",
            url=f"https://example.com/{n}",
            source_name=f"Source {n}",
        )
        for n in range(MAX_CANDIDATES + 5)
    ]

    selected = select_candidates(articles, History(), now)

    assert len(selected) == MAX_CANDIDATES


def test_ai_words_in_the_article_text_are_kept(make_article, now):
    article = make_article(
        title="Lab ships a laptop tool",
        url="https://example.com/tool",
        text="The download uses a new LLM that runs on a laptop.",
        needs_ai_filter=True,
    )

    assert select_candidates([article], History(), now) == [article]


def test_story_memory_expires_after_three_days(make_article, now):
    sent = make_article(
        title="Claude Opus 5.6 and Claude Sonnet 5.6 in GitHub Copilot",
        url="https://github.example/copilot",
        text="Claude Opus 5.6 and Claude Sonnet 5.6 are now available in GitHub Copilot.",
    )
    later = make_article(
        title="Anthropic launches Claude Opus 5.6 and Sonnet 5.6",
        url="https://news.example/opus",
        text="Anthropic is rolling out Claude Opus 5.6 and Sonnet 5.6.",
        hours_old=2,
    )
    history = History()
    history.record([sent.url], now - timedelta(days=4))

    assert select_candidates([later], history, now) == [later]


def test_busy_source_does_not_crowd_out_others(make_article, now):
    busy = [
        make_article(
            title=f"Topic{n} alpha{n}", url=f"https://busy.example/{n}", source_name="Busy"
        )
        for n in range(30)
    ]
    quiet = make_article(
        title="Quiet scoop", url="https://quiet.example/1", hours_old=20, source_name="Quiet"
    )

    selected = select_candidates([*busy, quiet], History(), now)

    assert selected[1] == quiet
    assert len(selected) == MAX_PER_SOURCE + 1 <= MAX_CANDIDATES
