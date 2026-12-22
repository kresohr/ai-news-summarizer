"""Decide which articles are worth showing to the writer."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import zip_longest

from news_digest.history import History
from news_digest.models import Article

MAX_CANDIDATES = 24
MAX_PER_SOURCE = 3
SHORTEST_LOOKBACK = timedelta(hours=30)
LONGEST_LOOKBACK = timedelta(hours=72)
DUPLICATE_TITLE_OVERLAP = 0.6

AI_TERMS = re.compile(
    r"\b(?:AI|LLMs?|GPT(?:-[\w.]+)?"
    r"|(?i:artificial intelligence|machine learning|deep learning|neural networks?"
    r"|generative|agentic|chatbots?|chatgpt|openai|anthropic|copilot|deepseek|hugging face))\b"
)
COMMON_WORDS = frozenset(
    {"a", "an", "and", "are", "as", "at", "by", "for", "from", "has", "how", "in"}
    | {"is", "it", "its", "new", "of", "on", "or", "that", "the", "to", "with"}
)
# Headline words that are too common to identify one story by themselves.
HEADLINE_STOP = COMMON_WORDS | frozenset(
    [
        "ai",
        "model",
        "models",
        "agent",
        "agents",
        "says",
        "said",
        "say",
        "will",
        "can",
        "now",
        "about",
        "after",
        "into",
        "over",
        "than",
        "then",
        "also",
        "more",
        "most",
        "just",
        "this",
        "that",
        "have",
        "was",
        "were",
        "been",
        "being",
        "what",
        "when",
        "why",
        "who",
        "here",
        "could",
        "would",
        "should",
        "your",
        "their",
        "they",
        "them",
        "you",
        "our",
        "not",
        "but",
        "year",
        "years",
        "day",
        "days",
        "talk",
        "talks",
        "open",
        "opens",
        "source",
        "deal",
        "deals",
        "call",
        "calls",
        "block",
        "blocks",
        "google",
        "meta",
        "openai",
        "anthropic",
        "microsoft",
        "apple",
        "amazon",
        "aws",
        "nvidia",
        "github",
        "copilot",
        "china",
        "chinese",
        "trump",
        "house",
        "senate",
        "congress",
        "chip",
        "chips",
        "export",
        "exports",
        "bill",
        "bills",
        "company",
        "companies",
        "introducing",
        "launch",
        "launches",
        "launched",
        "release",
        "releases",
        "released",
        "announce",
        "announces",
        "announced",
        "bring",
        "brings",
        "bringing",
        "make",
        "makes",
        "made",
        "get",
        "gets",
        "use",
        "uses",
        "using",
        "used",
        "work",
        "works",
        "first",
        "last",
        "news",
        "passe",
        "passes",
        "pass",
        "launche",
        "skill",
        "skills",
        "cyber",
        "data",
        "search",
        "warning",
        "danger",
        "dangers",
        "against",
        "center",
        "centers",
        "agentcore",
        "bedrock",
        "datasette",
        "advent",
        "control",
        "controls",
        "scandal",
    ]
)
MODEL_FAMILIES = (
    "opus|sonnet|haiku|claude|gpt|gemini|gemma|llama|grok|mistral|deepseek|qwen|nova|fable|lfm"
)
VERSION_RE = re.compile(rf"\b({MODEL_FAMILIES})[\s-]*(\d+(?:\.\d+)*)\b", re.I)
VERSION_BEFORE_RE = re.compile(rf"\b(\d+(?:\.\d+)+)\s+({MODEL_FAMILIES})\b", re.I)
FAMILY_RE = re.compile(r"\b(opus|sonnet|haiku)\b", re.I)
CLAUDE_FAMILIES = frozenset({"claude", "opus", "sonnet", "haiku"})
LAUNCH_RE = re.compile(
    r"\b(?:introduc\w*|launch\w*|unveil\w*|announc\w*|releas\w*|debut\w*)\b", re.I
)
DASHES = str.maketrans({"‑": "-", "–": "-", "—": "-", "’": "'", "‘": "'"})


def select_candidates(articles: list[Article], history: History, now: datetime) -> list[Article]:
    """Return fresh, unseen, distinct AI stories, mixed across sources."""
    history.remember_visible_stories(articles, now.date())
    oldest_allowed = now - _lookback(history, now)
    eligible = [
        article
        for article in articles
        if oldest_allowed <= article.published_at <= now
        and not history.contains(article.url)
        and not _repeats_recent_story(article, history, now)
        and _is_about_ai(article)
    ]
    return _mix_sources(_drop_duplicates(eligible))[:MAX_CANDIDATES]


def same_story(first: Article, second: Article) -> bool:
    """Return True when two articles cover the same news, even if the headlines differ."""
    return _same_story(first.title, first.text, second.title, second.text, first.url, second.url)


def drop_repeated_stories(items: list, articles: list[Article]) -> list:
    """Keep the first digest item for each story. Later copies are dropped."""
    by_url = {article.url: article for article in articles}
    kept_articles: list[Article] = []
    kept = []
    for item in items:
        article = by_url.get(item.url)
        if article is not None and any(same_story(article, other) for other in kept_articles):
            continue
        if article is not None:
            kept_articles.append(article)
        kept.append(item)
    return kept


def _lookback(history: History, now: datetime) -> timedelta:
    """Reach back to the last digest, so a missed day does not lose its news."""
    if history.last_sent_at is None:
        return SHORTEST_LOOKBACK
    return min(max(now - history.last_sent_at, SHORTEST_LOOKBACK), LONGEST_LOOKBACK)


def _is_about_ai(article: Article) -> bool:
    if not article.source.needs_ai_filter:
        return True
    return AI_TERMS.search(f"{article.title} {article.text}") is not None


def _repeats_recent_story(article: Article, history: History, now: datetime) -> bool:
    return any(
        _same_story(article.title, article.text, story.title, story.text)
        for story in history.recent_stories(now.date())
    )


def _drop_duplicates(articles: list[Article]) -> list[Article]:
    """Keep one article per story, preferring first-party posts, then the newest."""
    by_preference = sorted(
        articles,
        key=lambda article: (article.source.is_first_party, article.published_at),
        reverse=True,
    )
    kept: list[Article] = []
    for article in by_preference:
        if not any(same_story(article, other) for other in kept):
            kept.append(article)
    return kept


def _same_story(
    first_title: str,
    first_text: str,
    second_title: str,
    second_text: str,
    first_url: str = "",
    second_url: str = "",
) -> bool:
    if first_url and first_url == second_url:
        return True
    first_title, second_title = _normalize(first_title), _normalize(second_title)
    first_text, second_text = _normalize(first_text), _normalize(second_text)
    first_lead, second_lead = _lead(first_title, first_text), _lead(second_title, second_text)
    first_versions, second_versions = _versions(first_lead), _versions(second_lead)
    if _versions_conflict(first_versions, second_versions):
        return False
    if _title_overlap(first_title, second_title) >= DUPLICATE_TITLE_OVERLAP:
        return True
    if _shared_versions(first_versions, second_versions):
        return True
    if _same_model_family(first_title, second_title, first_versions, second_versions):
        return True
    return _shared_distinctive_story(first_title, second_title)


def _normalize(text: str) -> str:
    return text.translate(DASHES)


def _lead(title: str, text: str) -> str:
    sentence = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0] if text.strip() else ""
    return f"{title} {sentence}".strip()


def _title_overlap(first: str, second: str) -> float:
    first_words, second_words = _title_words(first), _title_words(second)
    if not first_words or not second_words:
        return 0.0
    return len(first_words & second_words) / len(first_words | second_words)


def _title_words(title: str) -> set[str]:
    return {_stem(word) for word in re.findall(r"[\w.]+", title.lower())} - COMMON_WORDS


def _versions(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for match in VERSION_RE.finditer(text):
        family, version = match.group(1).lower(), match.group(2)
        if len(version) == 4 and "." not in version:
            continue
        found.setdefault(family, set()).add(version)
    for match in VERSION_BEFORE_RE.finditer(text):
        found.setdefault(match.group(2).lower(), set()).add(match.group(1))
    return found


def _versions_conflict(first: dict[str, set[str]], second: dict[str, set[str]]) -> bool:
    return any(first[family].isdisjoint(second[family]) for family in first.keys() & second.keys())


def _shared_versions(first: dict[str, set[str]], second: dict[str, set[str]]) -> bool:
    first_pairs = {(family, version) for family, versions in first.items() for version in versions}
    second_pairs = {
        (family, version) for family, versions in second.items() for version in versions
    }
    if first_pairs & second_pairs:
        return True
    # "Claude 5.6" and "Opus 5.6" are the same release written two ways.
    first_claude = {
        version
        for family, versions in first.items()
        if family in CLAUDE_FAMILIES
        for version in versions
    }
    second_claude = {
        version
        for family, versions in second.items()
        if family in CLAUDE_FAMILIES
        for version in versions
    }
    return bool(first_claude and second_claude and first_claude & second_claude)


def _same_model_family(
    first_title: str,
    second_title: str,
    first_versions: dict[str, set[str]],
    second_versions: dict[str, set[str]],
) -> bool:
    first_families = {match.group(1).lower() for match in FAMILY_RE.finditer(first_title)}
    second_families = {match.group(1).lower() for match in FAMILY_RE.finditer(second_title)}
    if first_families & second_families:
        return True
    # One headline names Opus or Sonnet, the other names the numbered release in its opening line.
    if first_families and CLAUDE_FAMILIES & second_versions.keys():
        return True
    return bool(second_families and CLAUDE_FAMILIES & first_versions.keys())


def _shared_distinctive_story(first_title: str, second_title: str) -> bool:
    """Match rewritten headlines only when they share unusual words, not a topic."""
    shared = {
        word for word in _rare_tokens(first_title) & _rare_tokens(second_title) if len(word) >= 6
    }
    if len(shared) >= 2:
        return True
    # Two launch headlines about the same named product, such as Voyager.
    return bool(shared and LAUNCH_RE.search(first_title) and LAUNCH_RE.search(second_title))


def _rare_tokens(text: str) -> set[str]:
    return {word for word in _content_words(text) if len(word) >= 4 and not word[:1].isdigit()}


def _content_words(text: str) -> set[str]:
    return {
        _stem(word) for word in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())
    } - HEADLINE_STOP


def _stem(word: str) -> str:
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _mix_sources(articles: list[Article]) -> list[Article]:
    """Take each source's newest story first, so no busy feed crowds out the rest."""
    by_source: dict[str, list[Article]] = defaultdict(list)
    for article in sorted(articles, key=lambda article: article.published_at, reverse=True):
        if len(by_source[article.source.name]) < MAX_PER_SOURCE:
            by_source[article.source.name].append(article)
    rounds = zip_longest(*by_source.values())
    return [article for one_round in rounds for article in one_round if article is not None]
