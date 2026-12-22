from news_digest.text import canonical_url, shorten, strip_html


def test_html_is_stripped_and_entities_are_decoded():
    assert strip_html("<p>Model &amp; <b>tools</b></p>") == "Model & tools"


def test_short_text_is_left_alone():
    assert shorten("A short note.", 40) == "A short note."


def test_long_text_is_cut_at_a_sentence_when_one_fits():
    text = "First sentence is long enough. Second sentence continues past the limit."

    shortened = shorten(text, 40)

    assert shortened == "First sentence is long enough."


def test_long_text_without_a_sentence_is_cut_between_words():
    shortened = shorten("one two three four five six seven eight", 20)

    assert shortened.endswith("…")
    assert " " in shortened
    assert len(shortened) <= 20


def test_tracking_parameters_and_fragments_are_removed():
    url = "https://Example.com/story?utm_source=rss&id=7&fbclid=abc#top"

    assert canonical_url(url) == "https://example.com/story?id=7"
