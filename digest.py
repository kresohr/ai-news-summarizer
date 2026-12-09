"""Build a short AI-news digest and deliver it to Telegram."""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Zagreb")
STATE = "sent.json"
KEEP_DAYS = 30
TG_LIMIT = 3900
MANUAL = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

SAMPLE_ITEMS = [
    {
        "headline": "Example lab ships a smaller open coding model",
        "summary": (
            "A sample item for local formatting checks. It names a fictional "
            "12B model, a $0 API tier, and a Tuesday release."
        ),
        "why": "Useful if you try new coding models during the week.",
        "source_name": "Example Daily",
        "url": "https://example.com/ai-digest-sample-1",
    },
    {
        "headline": "Video tool adds a longer free render",
        "summary": (
            "Another sample. A fictional editor now allows 20-second clips "
            "on the free plan, up from 8 seconds."
        ),
        "why": "",
        "source_name": "Example Desk",
        "url": "https://example.com/ai-digest-sample-2",
    },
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


def build_prompt(state, now):
    profile = ""
    if os.path.exists("profile.md"):
        with open("profile.md", encoding="utf-8") as handle:
            profile = handle.read().strip()
    recent = list(state["links"].keys())[-60:]
    lang = os.getenv("DIGEST_LANG", "English")
    return f"""You are a personal AI-news editor. Today is {now:%A %d %B %Y}.
Search the web for the most important AI news from the last 24 hours.
Pick exactly 5 items most useful for this reader:
{profile}

Rules:
- Only real news published in the last ~24h, each with its original source URL.
- Skip anything already covered at these URLs: {json.dumps(recent)}
- For each item: a bold-worthy one-sentence headline, 2-3 sentence summary with
  concrete facts (names, numbers, versions, prices), and one short line on why it
  matters to this reader (only if it genuinely does; otherwise an empty string).
- Write in {lang}, plain and friendly, no hype.
Return ONLY JSON, no markdown fences, no prose, in this shape:
{{"items":[{{"headline":"...","summary":"...","why":"...","source_name":"...","url":"https://..."}}]}}"""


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
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.4,
        ),
    )
    return parse_json(response_text(response))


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


def ask_groq(prompt):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("missing API key")
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
    }
    # groq/compound (retired 2026-09-21) searched on its own.
    # Current free-tier search uses browser_search on GPT-OSS models.
    if "compound" not in model and model.startswith("openai/gpt-oss"):
        body["tools"] = [{"type": "browser_search"}]
        body["tool_choice"] = "required"
        body["reasoning_effort"] = "low"
        body["max_completion_tokens"] = 4096
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=body,
        timeout=180,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError("empty choices")
    message = choices[0].get("message") or {}
    return parse_json(_groq_text(message))


def format_msg(items, now):
    escape = html.escape
    parts = [f"<b>AI digest · {now:%d.%m.%Y}</b>"]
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

    prompt = build_prompt(state, now)
    # Groq browser search works on the free tier. Gemini Google Search
    # grounding does not, so Gemini runs only when Groq is unset or fails.
    chain = []
    if os.getenv("GROQ_API_KEY"):
        chain.append(("groq", ask_groq))
    if os.getenv("GEMINI_API_KEY"):
        chain.append(("gemini", ask_gemini))
    if not chain:
        log("no provider configured")
        warn_and_exit()
    items = []
    for name, fetch in chain:
        try:
            items = fetch(prompt)
            if items:
                log(f"{name}: {len(items)} items")
                break
            log(f"{name}: 0 items")
        except Exception as ex:
            log(f"{name} failed: {safe_reason(ex)}")

    fresh = []
    seen = set(state["links"])
    for item in items:
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        fresh.append(item)
        if len(fresh) == 5:
            break
    if not fresh:
        log("no new items")
        warn_and_exit()

    try:
        send_telegram(format_msg(fresh, now))
    except Exception as ex:
        log(f"telegram failed: {safe_reason(ex)}")
        sys.exit(1)

    today = now.date().isoformat()
    for item in fresh:
        state["links"][item["url"]] = today
    state["last_sent_date"] = today
    save_state(state, now.date())
    log("Sent OK")


def dry_run():
    now = dt.datetime.now(TZ)
    parts = format_msg(SAMPLE_ITEMS, now)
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
