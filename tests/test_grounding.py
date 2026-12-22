from news_digest.grounding import check_drafts, quote_article
from news_digest.models import Draft


def draft(article_id=0, headline="New coding model", summary="It is free.", why=""):
    return Draft(article_id=article_id, headline=headline, summary=summary, why_it_matters=why)


def test_supported_summary_is_kept_with_the_feed_link(make_article):
    article = make_article()

    [item] = check_drafts([draft(summary="It has 12 billion parameters.")], [article], 8)

    assert item.summary == "It has 12 billion parameters."
    assert (item.url, item.source_name) == (article.url, article.source.name)


def test_invented_number_falls_back_to_the_source_text(make_article):
    article = make_article()

    [item] = check_drafts([draft(summary="It has 70 billion parameters.")], [article], 8)

    assert item.headline == article.title
    assert "70" not in item.summary


def test_invented_number_in_the_reason_drops_only_the_reason(make_article):
    [item] = check_drafts([draft(why="Saves you 50% on tools.")], [make_article()], 8)

    assert item.summary == "It is free."
    assert item.why_it_matters == ""


def test_thousands_separators_do_not_matter(make_article):
    article = make_article(
        text="The company now employs 41,000 people across its many offices " * 2
    )

    [item] = check_drafts([draft(summary="It employs 41.000 people.")], [article], 8)

    assert item.summary == "It employs 41.000 people."


def test_title_only_articles_are_quoted(make_article):
    article = make_article(title="Big release", text="")

    [item] = check_drafts([draft(summary="A guess about the release.")], [article], 8)

    assert (item.headline, item.summary) == ("Big release", "")


def test_digest_stops_at_the_item_limit(make_article):
    articles = [make_article(title=f"Story {n}", url=f"https://example.com/{n}") for n in range(3)]
    drafts = [draft(article_id=n, summary="It is free.") for n in range(3)]

    items = check_drafts(drafts, articles, 2)

    assert [item.url for item in items] == ["https://example.com/0", "https://example.com/1"]


def test_quoted_item_keeps_the_source_title_and_text(make_article):
    article = make_article()

    item = quote_article(article)

    assert item.headline == article.title
    assert item.title == article.title
    assert item.text == article.text
    assert item.url == article.url


def test_unknown_and_repeated_articles_are_ignored(make_article):
    drafts = [draft(article_id=9), draft(article_id=-1), draft(), draft(summary="Again.")]

    items = check_drafts(drafts, [make_article()], 8)

    assert [item.summary for item in items] == ["It is free."]
