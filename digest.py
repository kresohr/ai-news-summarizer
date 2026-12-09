"""Build a short AI-news digest and deliver it to Telegram."""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Zagreb")
STATE = "sent.json"
KEEP_DAYS = 30
TG_LIMIT = 3900
FEEDS_FILE = "feeds.txt"
FEED_HOURS = 30
FEED_LIMIT = 40
EXCERPT_CHARS = 500
MANUAL = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

SAMPLE_SECTIONS = [
    (
        "From the web",
        [
            {
                "headline": "Example lab ships a smaller open coding model",
                "summary": (
                    "A sample item for local formatting checks. It names a fictional "
                    "12B model, a $0 API tier, and a Tuesday release."
                ),
                "why": "Useful if you try new coding models during the week.",
                "source_name": "Example Daily",
                "url": "https://example.com/ai-digest-sample-1",
            }
        ],
    ),
    (
        "From feeds",
        [
            {
                "headline": "Video tool adds a longer free render",
                "summary": (
                    "Another sample. A fictional editor now allows 20-second clips "
                    "on the free plan, up from 8 seconds."
                ),
                "why": "",
                "source_name": "Example Desk",
                "url": "https://example.com/ai-digest-sample-2",
            }
        ],
    ),
]


def log(msg):
    print(msg, flush=True)


def safe_reason(ex):
    text = str(ex).replace("\n", " ")
    text = re.sub(r"https?://\S+", "[url]", text)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[redacted]", text)
    text = re.sub(r"(?i)(api[_ ]?key|token|secret)\s*[:=]\s*\S+", r"\1=[redacted]", text)
    text = text.strip()[:120]
    if text:
        return f"{type(ex).__name__}: {text}"
    return type(ex).__name__


def load_state():
    try:
        with open(STATE, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {"last_sent_date": None, "links": {}}
    except (OSError, json.JSONDecodeError) as ex:
        log(f"state unreadable: {safe_reason(ex)}")
        return {"last_sent_date": None, "links": {}}
    if not isinstance(data, dict):
        return {"last_sent_date": None, "links": {}}
    links = data.get("links")
    if not isinstance(links, dict):
        links = {}
    return {"last_sent_date": data.get("last_sent_date"), "links": links}


def save_state(state, today):
    cutoff = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = {}
    for url, sent_on in state["links"].items():
        if isinstance(url, str) and isinstance(sent_on, str) and sent_on >= cutoff:
            kept[url] = sent_on
    state["links"] = kept
    with open(STATE, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, sort_keys=True)
        handle.write("\n")


def should_run(state, now):
    if MANUAL:
        return True
    if state.get("last_sent_date") == now.date().isoformat():
        return False
    return 7 <= now.hour <= 9


def load_feed_urls():
    if not os.path.exists(FEEDS_FILE):
        return []
    urls = []
    with open(FEEDS_FILE, encoding="utf-8") as handle:
        for line in handle:
            line = line.split("#", 1)[0].strip()
            if line.startswith("http"):
                urls.append(line)
    return urls


def _local_name(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _element_text(node):
    if node is None:
        return ""
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def _plain(value):
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_when(value):
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        parsed = None
    if parsed is None:
        try:
            parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def parse_feed(raw, source_name):
    root = ET.fromstring(raw)
    found = []
    for node in root.iter():
        if _local_name(node.tag) not in ("item", "entry"):
            continue
        title = link = summary = published = ""
        for child in list(node):
            name = _local_name(child.tag)
            if name == "title" and not title:
                title = _plain(_element_text(child))
            elif name == "link" and not link:
                link = (child.get("href") or _element_text(child) or "").strip()
            elif name in ("description", "summary", "content") and not summary:
                summary = _plain(_element_text(child))
            elif name in ("pubDate", "published", "updated", "date") and not published:
                published = _element_text(child)
        if title and link.startswith("http"):
            found.append(
                {
                    "title": title[:240],
                    "url": link,
                    "summary": summary[:EXCERPT_CHARS],
                    "source_name": source_name,
                    "published": parse_when(published),
                }
            )
    return found


def fetch_articles(now, known):
    urls = load_feed_urls()
    if not urls:
        log("no feeds configured")
        return []
    cutoff = now - dt.timedelta(hours=FEED_HOURS)
    articles = []
    seen = set(known)
    failed = 0
    for url in urls:
        try:
            response = requests.get(
                url,
                timeout=20,
                headers={"User-Agent": "ai-daily-digest/1.0"},
            )
            if response.status_code >= 400:
                raise RuntimeError(f"HTTP {response.status_code}")
            host = url.split("/")[2]
            parsed = parse_feed(response.content, host)
        except Exception as ex:
            failed += 1
            log(f"feed failed: {safe_reason(ex)}")
            continue
        for article in parsed:
            if article["url"] in seen:
                continue
            published = article["published"]
            if published is not None and published < cutoff:
                continue
            seen.add(article["url"])
            articles.append(article)
    articles.sort(
        key=lambda article: article["published"] or dt.datetime.min.replace(tzinfo=dt.timezone.utc),
        reverse=True,
    )
    chosen = articles[:FEED_LIMIT]
    log(f"feeds: {len(chosen)} items, {failed} feeds failed")
    for article in chosen:
        article.pop("published", None)
    return chosen


def reader_profile():
    if not os.path.exists("profile.md"):
        return ""
    with open("profile.md", encoding="utf-8") as handle:
        return handle.read().strip()


def build_prompt(now, material, source_label):
    profile = reader_profile()
    lang = os.getenv("DIGEST_LANG", "English")
    return f"""You are a personal AI-news editor. Today is {now:%A %d %B %Y}.
Do not browse. Use only the {source_label} below.
Pick up to 5 items most useful for this reader:
{profile}

Rules:
- Copy each url exactly from the material. Never invent a url.
- Headline and summary must stay faithful to the material.
  Do not add numbers, prices, or quotes that are not there.
- One short "why" line for this reader, or an empty string if it does not matter.
- Write in {lang}, plain and friendly, no hype.
Return ONLY JSON, no markdown fences, no prose, in this shape:
{{"items":[{{"headline":"...","summary":"...","why":"...","source_name":"...","url":"https://..."}}]}}

Material:
{material}"""


def parse_json(text):
    if not text or not str(text).strip():
        raise ValueError("empty model output")
    raw = str(text).strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```\s*$", "", raw)
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON in model output")
    depth = 0
    in_str = False
    escaped = False
    end = None
    for index, char in enumerate(raw[start:], start):
        if in_str:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_str = False
            continue
        if char == '"':
            in_str = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        raise ValueError("truncated JSON in model output")
    data = json.loads(raw[start:end])
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("JSON missing items")
    cleaned = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        headline = str(item.get("headline") or "").strip()
        summary = str(item.get("summary") or "").strip()
        if not url.startswith("http") or not headline or not summary:
            continue
        cleaned.append(
            {
                "headline": headline,
                "summary": summary,
                "why": str(item.get("why") or "").strip(),
                "source_name": str(item.get("source_name") or "").strip(),
                "url": url,
            }
        )
    return cleaned


def response_text(response):
    text = getattr(response, "text", None)
    if text and str(text).strip():
        return str(text)
    chunks = []
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "thought", False):
                continue
            part_text = getattr(part, "text", None)
            if part_text:
                chunks.append(part_text)
        if chunks:
            break
    return "".join(chunks)


def ask_gemini(prompt):
    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("missing API key")
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    last_code = None
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.4),
            )
            return parse_json(response_text(response))
        except Exception as ex:
            code = getattr(ex, "code", None) or getattr(ex, "status_code", None)
            if code not in (429, 500, 503) or attempt == 2:
                if code:
                    raise RuntimeError(f"HTTP {code}") from None
                raise
            last_code = code
            log(f"gemini busy: HTTP {code}")
            time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"HTTP {last_code}")


def _groq_text(message):
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        bits = []
        for part in content:
            if isinstance(part, str):
                bits.append(part)
            elif isinstance(part, dict):
                piece = part.get("text") or part.get("content") or ""
                if piece:
                    bits.append(str(piece))
        joined = "\n".join(bits).strip()
        if joined:
            return joined
    return ""


def groq_complete(prompt, search):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("missing API key")
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
        "max_completion_tokens": 4096,
    }
    # browser_search is the free-tier web search on GPT-OSS models.
    # groq/compound used to search by itself and was shut down on 2026-09-21.
    if search and "compound" not in model and model.startswith("openai/gpt-oss"):
        body["tools"] = [{"type": "browser_search"}]
        body["tool_choice"] = "required"
        body["reasoning_effort"] = "low"
    response = None
    for attempt in range(3):
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=body,
            timeout=180,
        )
        if response.status_code not in (429, 500, 503) or attempt == 2:
            break
        log(f"groq busy: HTTP {response.status_code}")
        time.sleep(20 * (attempt + 1))
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError("empty choices")
    message = choices[0].get("message") or {}
    return _groq_text(message)


def search_prompt(now, known):
    recent = list(known)[-60:]
    profile = reader_profile()
    return f"""Today is {now:%A %d %B %Y}. Search the web for the most important AI news from the last 24 hours.
Prefer stories useful to this reader:
{profile}

Skip stories already covered at these URLs: {json.dumps(recent)}
Return up to 8 items. For each one include the original https URL, the source name, a one-sentence headline, and the concrete facts you found (names, numbers, versions, prices). Do not invent URLs."""


def ask_groq(prompt):
    return parse_json(groq_complete(prompt, search=False))


def ask_openrouter(prompt):
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("missing API key")
    model = os.getenv("OPENROUTER_MODEL", "openrouter/free")
    response = None
    for attempt in range(3):
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.4,
                "max_tokens": 4096,
            },
            timeout=180,
        )
        if response.status_code not in (429, 500, 503) or attempt == 2:
            break
        log(f"openrouter busy: HTTP {response.status_code}")
        time.sleep(20 * (attempt + 1))
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError("empty choices")
    return parse_json(_groq_text(choices[0].get("message") or {}))


def format_msg(sections, now):
    escape = html.escape
    parts = [f"<b>AI digest · {now:%d.%m.%Y}</b>"]
    for title, items in sections:
        if not items:
            continue
        parts.append(f"<b>{escape(title)}</b>")
        for number, item in enumerate(items, 1):
            block = f"<b>{number}. {escape(item['headline'])}</b>\n{escape(item['summary'])}"
            if item.get("why"):
                block += f"\n<i>{escape(item['why'])}</i>"
            source = item.get("source_name") or "Source"
            href = escape(item["url"], quote=True)
            block += f'\n<a href="{href}">{escape(source)}</a>'
            parts.append(block)
    return parts


def chunk_parts(parts):
    chunks = []
    current = ""
    for part in parts:
        piece = part.strip("\n")
        if not piece:
            continue
        if len(piece) > TG_LIMIT:
            if current:
                chunks.append(current)
                current = ""
            for offset in range(0, len(piece), TG_LIMIT):
                chunks.append(piece[offset : offset + TG_LIMIT])
            continue
        candidate = piece if not current else current + "\n\n" + piece
        if len(candidate) > TG_LIMIT:
            chunks.append(current)
            current = piece
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def send_telegram(parts):
    token = os.environ["TG_TOKEN"]
    chat_id = os.environ["TG_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    chunks = chunk_parts(parts)
    if not chunks:
        raise RuntimeError("empty message")
    for chunk in chunks:
        if len(chunk) > 4096:
            raise RuntimeError("message chunk too long")
        response = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=30,
        )
        if not response.ok:
            raise RuntimeError(f"Telegram send failed (HTTP {response.status_code})")


def warn_and_exit():
    try:
        send_telegram(["Warning: AI digest could not be built today."])
    except Exception as ex:
        log(f"telegram failed: {safe_reason(ex)}")
    sys.exit(1)


def run_digest():
    now = dt.datetime.now(TZ)
    state = load_state()
    if not should_run(state, now):
        log(f"Skip: {now:%H:%M} Zagreb, last sent {state.get('last_sent_date')}")
        return

    articles = fetch_articles(now, state["links"])
    notes = ""
    if os.getenv("GROQ_API_KEY"):
        try:
            notes = groq_complete(search_prompt(now, state["links"]), search=True).strip()
            log("groq search: ok" if notes else "groq search: empty")
        except Exception as ex:
            log(f"groq search failed: {safe_reason(ex)}")
    if not articles and not notes:
        log("no new items")
        warn_and_exit()
    if not any(os.getenv(name) for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")):
        log("no provider configured")
        warn_and_exit()
    feed_sources = {article["url"]: article["source_name"] for article in articles}
    search_urls = set()
    for found in re.findall(r"https?://[^\s\]\)\"'<>]+", notes):
        search_urls.add(found.rstrip(".,;"))
    packed_feeds = json.dumps(
        [
            {
                "title": article["title"],
                "source_name": article["source_name"],
                "url": article["url"],
                "excerpt": article["summary"],
            }
            for article in articles
        ],
        ensure_ascii=False,
    )
    # Two summaries, five items each: web search, then the feeds.
    web_items = pick_items(now, (notes or "").strip()[:8000], "web search notes", search_urls, {}, "web")
    feed_allowed = set(feed_sources) - {item["url"] for item in web_items}
    feed_items = pick_items(now, packed_feeds, "RSS stories", feed_allowed, feed_sources, "feeds")
    fresh = web_items + feed_items
    if not fresh:
        log("no new items")
        warn_and_exit()

    try:
        send_telegram(
            format_msg(
                [("From the web", web_items), ("From feeds", feed_items)],
                now,
            )
        )
    except Exception as ex:
        log(f"telegram failed: {safe_reason(ex)}")
        sys.exit(1)

    today = now.date().isoformat()
    for item in fresh:
        state["links"][item["url"]] = today
    state["last_sent_date"] = today
    save_state(state, now.date())
    log("Sent OK")


def pick_items(now, material, source_label, allowed, sources, log_name):
    if not material or material == "[]":
        log(f"{log_name}: 0 items")
        return []
    prompt = build_prompt(now, material, source_label)
    chain = []
    if os.getenv("GEMINI_API_KEY"):
        chain.append(("gemini", ask_gemini))
    if os.getenv("GROQ_API_KEY"):
        chain.append(("groq", ask_groq))
    if os.getenv("OPENROUTER_API_KEY"):
        chain.append(("openrouter", ask_openrouter))
    raw = []
    for name, fetch in chain:
        try:
            raw = fetch(prompt)
            if raw:
                break
            log(f"{log_name} {name}: 0 items")
        except Exception as ex:
            log(f"{log_name} {name} failed: {safe_reason(ex)}")
    chosen = []
    seen = set()
    for item in raw:
        url = item["url"].rstrip(".,;")
        if url not in allowed or url in seen:
            continue
        item["url"] = url
        seen.add(url)
        if not item.get("source_name") and url in sources:
            item["source_name"] = sources[url]
        chosen.append(item)
        if len(chosen) == 5:
            break
    log(f"{log_name}: {len(chosen)} items")
    return chosen


def dry_run():
    now = dt.datetime.now(TZ)
    parts = format_msg(SAMPLE_SECTIONS, now)
    chunks = chunk_parts(parts)
    for index, chunk in enumerate(chunks, 1):
        print(f"--- message {index} ({len(chunk)} chars) ---")
        print(chunk)
    print(f"dry-run ok: {len(chunks)} message(s)")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Send the daily AI digest.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print a sample Telegram message and do not use the network.",
    )
    args = parser.parse_args(argv)
    if args.dry_run:
        dry_run()
        return
    run_digest()


if __name__ == "__main__":
    main()
