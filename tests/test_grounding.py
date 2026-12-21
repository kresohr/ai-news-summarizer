from news_digest.grounding import check_drafts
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


def test_unknown_and_repeated_articles_are_ignored(make_article):
    drafts = [draft(article_id=9), draft(article_id=-1), draft(), draft(summary="Again.")]

    items = check_drafts(drafts, [make_article()], 8)

    assert [item.summary for item in items] == ["It is free."]
