# AI Daily Digest

A free daily briefing of AI news, delivered to Telegram. It reads a fixed list of trusted feeds, lets a free AI model pick and summarize up to eight stories, checks the result against the sources, and sends it.

## How it works

```mermaid
flowchart LR
    feeds["Trusted feeds"] --> select["Filter and mix"]
    select --> write["AI writes"]
    write --> check["Check against source"]
    check --> send["Telegram"]
    send --> remember["sent.json"]
```

| Module | Job |
| --- | --- |
| `main.py` | Runs the steps in order |
| `config.py` | Settings, sources and reader profile |
| `feeds.py` | Downloads and parses the feeds |
| `selection.py` | Keeps fresh, unseen, distinct AI stories and mixes sources |
| `summarizers.py` | Asks the AI models, one after another |
| `grounding.py` | Checks summaries against the original articles |
| `telegram.py` | Formats and sends the messages |
| `history.py` | Remembers what was sent, including the story behind each link |

## AI models

Writers are tried in this order. All of them are free.

1. **Gemma 4 26B** through the Gemini API
2. **Gemini Flash-Lite**, using Google's `gemini-flash-lite-latest` alias, which follows new releases
3. **Gemma 4 26B** through OpenRouter
4. **No AI:** headlines and excerpts straight from the sources

If a model is retired or overloaded, the next one takes over. The last line of each digest says which one wrote it.

## Accuracy

- Only sources listed in `sources.toml` are used. There is no open web search.
- Links and source names come from the feed, never from the model.
- If a summary contains a number that is not in the article text, the source's own words are used instead.
- Articles with almost no text are quoted, not summarized.
- The same story is sent once, even when another outlet uses a different headline or link.

These checks catch invented links and figures. They cannot catch every mistake, so open the source before relying on a story.

## Setup

Add these under **Settings → Secrets and variables → Actions**:

| Secret | Required | Where to get it |
| --- | --- | --- |
| `TG_TOKEN` | Yes | [@BotFather](https://t.me/BotFather) in Telegram |
| `TG_CHAT_ID` | Yes | Message your bot, then read `message.chat.id` from `https://api.telegram.org/bot<TOKEN>/getUpdates` |
| `GEMINI_API_KEY` | Recommended | [aistudio.google.com/apikey](https://aistudio.google.com/apikey), in a project without billing |
| `OPENROUTER_API_KEY` | Optional | [openrouter.ai/keys](https://openrouter.ai/keys) |

Then run **Actions → daily-ai-digest → Run workflow**. A manual run always sends. Tick **dry_run** to print the digest in the log instead.

## Customize

| To change | Edit |
| --- | --- |
| Sources | `sources.toml` |
| Your interests | `profile.md` |
| Language | `DIGEST_LANG` in `.github/workflows/digest.yml` |
| Number of stories, earliest hour | `MAX_ITEMS` and `EARLIEST_HOUR` in `src/news_digest/main.py` |

## Schedule

GitHub often starts scheduled jobs hours late. The workflow is therefore scheduled five times a day. The first run after 06:00 in Zagreb sends the digest, and the rest do nothing. The exact arrival time is not guaranteed.

If a day is missed, the next digest looks back up to 72 hours.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
python -m news_digest --dry-run
```

The dry run reads the real feeds and prints the digest without sending it. Without API keys it shows source excerpts.

## Troubleshooting

| Log message | Meaning |
| --- | --- |
| `Not due at …` | Already sent today, or it is before 06:00 |
| `Feed failed: …` | One source is down; the others are still used |
| `… failed: HTTP 429` | A free limit was reached; the next writer takes over |
| `… failed: HTTP 404` | That model was retired; the next writer takes over |
| `Telegram returned HTTP 400` | Wrong `TG_CHAT_ID`, or you have not messaged the bot yet |
| `Telegram returned HTTP 401` | Wrong `TG_TOKEN` |

This repository is public, so `profile.md`, `sent.json` and the workflow logs are visible to everyone. Keep keys in Actions secrets only.

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 Krešimir Iličić.
