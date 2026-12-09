# AI Daily Digest

A free morning briefing of AI news. Each day at 06:15 UTC a GitHub Actions workflow runs `digest.py`. When the local time in Europe/Zagreb is between 07:00 and 09:59, and nothing has been sent yet that calendar day, Groq searches the web with its built-in browser search, and the script reads the RSS feeds in `feeds.txt`. Gemini 3.8 Flash writes five items from the search notes and five items from the feeds, using `profile.md`. Gemini is not given Google Search, so that summary stays on the free tier. If Gemini fails, Groq writes the digest from the same material without searching again. Sent links are stored in `sent.json`.

Manual runs (`workflow_dispatch`) always send, including outside the morning window and even if a digest already went out today.

## How it works

```mermaid
flowchart TD
  cron["Cron 06:15 UTC<br/>or Run workflow"] --> script["digest.py"]
  script --> gate{"Zagreb hour 7-9<br/>and not sent today?"}
  gate -->|no, and not manual| skip["Exit 0, status line only"]
  gate -->|yes, or manual| memory["Read sent.json"]
  memory --> gather["Groq browser search, plus feeds.txt"]
  gather -->|nothing found| warn["Short Telegram warning, exit 1"]
  gather --> gemini["Gemini writes 5 web items and 5 feed items"]
  gemini -->|JSON items| filter["Keep each URL in its own source"]
  gemini -->|error or empty| groq["Groq writes that group from the same notes"]
  groq -->|JSON items| filter
  groq -->|error or empty| warn
  filter -->|nothing new| warn
  filter --> telegram["Telegram sendMessage, HTML"]
  telegram --> save["Update sent.json, prune links older than 30 days"]
  save --> commit["Commit and push sent.json"]
```

The workflow checks out the repo, installs `requirements.txt` on Python 3.12, runs the script, then commits `sent.json` when it changed. That commit uses the name `digest-bot`. Before the push it runs `git pull --rebase` so a parallel edit does not reject the memory update. A concurrency group named `digest` stops two runs from pushing at once (`cancel-in-progress` is false, so a scheduled run is not cancelled by another).

Logs from the script are short status lines such as `feeds: 12 items, 0 feeds failed` and `gemini: 5 items`. They do not include headlines, feed text, model output, tokens, or chat ids.

## Features

- Five items, each with a headline, a short factual summary, an optional “why it matters” line from `profile.md`, and a source link.
- Groq searches the live web (`browser_search` on `openai/gpt-oss-20b`). Gemini writes five items from those notes. `groq/compound` was shut down on 21 September 2026.
- RSS and Atom feeds in `feeds.txt` supply a separate five items from the last 30 hours. The Telegram message has both groups, ten items when both sources have enough stories.
- Each group is summarized by Gemini 3.8 Flash, then by Groq if Gemini fails, then by the OpenRouter free router (`openrouter/free`) if Groq fails. None of those summary calls use web search.
- Language, Gemini model, and Groq model are environment variables.
- Duplicate URLs are dropped using `sent.json`. Entries older than 30 days are removed on each successful send.
- Telegram HTML messages are split under the 4096-character limit.
- If both models fail, or every item was already sent, Telegram gets a one-line warning and the job exits non-zero.
- `--dry-run` prints a sample message locally and does not call the network.

## Cost

| Piece | What it uses | What you pay |
| --- | --- | --- |
| Runner | GitHub Actions on `ubuntu-latest` | Public repositories: Actions minutes are free. Each run is a few minutes. |
| Web search | Groq `openai/gpt-oss-20b` with `browser_search` | Free tier is enough for one search a day. |
| Feeds | RSS and Atom URLs in `feeds.txt` | Free. A failed feed is skipped. |
| Summary | Gemini `gemini-3.8-flash`, no search tool | Text input and output are free of charge. `gemini-3.8-flash` has no announced shutdown date. |
| Fallback writer | Groq without a second search, then OpenRouter `openrouter/free` | Used only when the previous summary call fails. OpenRouter’s free router picks a free model. It does not search the web. |
| Delivery | Telegram Bot API | Free. |
| Memory | `sent.json` in this repository | Free. |

## Setup

1. **Groq key.** Open [console.groq.com/keys](https://console.groq.com/keys) and create an API key. This is the web search.
2. **Gemini key.** Open [aistudio.google.com/apikey](https://aistudio.google.com/apikey), create an API key, and copy it. The free tier covers the summary.
3. **OpenRouter key (optional).** Open [openrouter.ai/keys](https://openrouter.ai/keys) and create a key. This is the last summary attempt, after Gemini and Groq. The workflow calls the model `openrouter/free`.
4. **Telegram bot.** In Telegram, open `@BotFather` and create a bot (or open an existing one). Go to `/mybots`, choose the bot, then **API Token**, and copy the token. Do not revoke a token that another project still uses.
5. **Chat id.** Send any message to your bot from the chat that should receive the digest (a private chat with the bot is the usual choice). Then call `getUpdates` (replace the placeholder; do not commit the real token):

   ```bash
   curl -s "https://api.telegram.org/bot${TG_TOKEN}/getUpdates"
   ```

   In the JSON, read `message.chat.id`. That number is `TG_CHAT_ID`. If the result is empty, send the bot another message and call `getUpdates` again. A group id is often negative.

6. **Repository secrets.** In this repo open **Settings → Secrets and variables → Actions → New repository secret** and add:

   | Name | Required | Value |
   | --- | --- | --- |
   | `GROQ_API_KEY` | yes | Groq key from step 1 |
   | `GEMINI_API_KEY` | yes | Gemini key from step 2 |
   | `OPENROUTER_API_KEY` | no | Key from [openrouter.ai/keys](https://openrouter.ai/keys). Used only after Gemini and Groq both fail to summarize. |
   | `TG_TOKEN` | yes | Bot token from step 4 |
   | `TG_CHAT_ID` | yes | Chat id from step 5 |

7. **Write permission.** Open **Settings → Actions → General → Workflow permissions**, select **Read and write permissions**, and save. The memory step cannot push `sent.json` without that.
8. **First send.** Open **Actions → daily-ai-digest → Run workflow**. A manual run always sends. The job log should show a model status line and `Sent OK`, and a `digest-bot` commit should appear on `sent.json`.

## Schedule and daylight saving

GitHub cron is UTC and often starts several minutes late. One schedule, `15 6 * * *`, is 06:15 UTC. That hour falls inside the script’s send window in both seasons: local hour 7, 8, or 9, and `last_sent_date` is not today.

| | 06:15 UTC |
| --- | --- |
| Winter (CET, UTC+1) | 07:15, **sends** |
| Summer (CEST, UTC+2) | 08:15, **sends** |

In summer the message arrives about an hour later than in winter. Expect it a few minutes after that local time. A manual run does not look at the clock or at `last_sent_date`.

## Configuration

Set these in `.github/workflows/digest.yml` (the `env:` block on the “Run digest” step), or export them in a shell for a local run.

| Variable | Default in the workflow | Role |
| --- | --- | --- |
| `DIGEST_LANG` | `English` | Language of headlines and summaries. |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Search model. Ids starting with `openai/gpt-oss` get `browser_search`. The fallback rewrite does not search again. |
| `GEMINI_MODEL` | `gemini-3.8-flash` | First summary model. |
| `OPENROUTER_MODEL` | `openrouter/free` | Last summary model. `openrouter/free` routes to whatever free model is available. Do not append `:online`; that web plugin is billed. |
| `profile.md` | committed example | Who you are and what to prefer or ignore. The prompt pastes this file. Edit it and push; no secret belongs in it. |
| `feeds.txt` | committed AI feeds | One HTTP URL per line. `#` starts a comment. Edit the list and push. |

`GITHUB_EVENT_NAME` is set by Actions. When it equals `workflow_dispatch`, the time and “already sent today” checks are skipped.

## Deduping

`sent.json` looks like this:

```json
{
  "last_sent_date": null,
  "links": {}
}
```

After a send, `last_sent_date` is the Zagreb calendar date (`YYYY-MM-DD`) and `links` maps each source URL to the date it was sent. The next prompt is told about the most recent 60 URLs. On save, links dated more than 30 days before today (Zagreb) are removed. Same story on two different URLs can still both appear; the prompt asks the model to skip stories it already covered.

## Local dry run

```bash
python3 -m pip install -r requirements.txt
python3 digest.py --dry-run
```

That prints one sample HTML message and does not read keys, feeds, or call Groq, Gemini, or Telegram. A real local send needs `GROQ_API_KEY`, `GEMINI_API_KEY`, `TG_TOKEN`, and `TG_CHAT_ID`, and it will update `sent.json` in the working tree. Do not commit a file that you filled during a private test if you do not want those URLs in the public history; the scheduled job is the intended writer.

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `telegram failed` with HTTP 400 | Wrong chat id, or the bot has never seen that chat | Send the bot a message, then read `chat.id` from `getUpdates` and update `TG_CHAT_ID`. |
| HTTP 401 from Telegram | Token does not match the bot | Copy the token again from BotFather → `/mybots` → API Token, and update `TG_TOKEN`. |
| `feed failed` | That URL returned an error or was not valid XML | The other feeds are still used. Replace the URL in `feeds.txt`. |
| `feeds: 0 items` | Every feed failed, or every item was already sent or older than 30 hours | Check the feed URLs. A manual run the same day tries again. |
| `gemini busy: HTTP 503` then `gemini failed: HTTP 503` | The model is overloaded | The script retries three times. Run the workflow again a few minutes later if it still fails. |
| `groq busy: HTTP 429` | Free-tier rate limit, often right after the search call | The script waits and retries. A later run usually clears it. |
| `groq search failed` | Key, model id, or browser search rejected | Confirm `GROQ_API_KEY`. Leave `GROQ_MODEL` at `openai/gpt-oss-20b`. The RSS items are still summarized if any were fetched. |
| `gemini failed` | Key, quota, or model id | Confirm `GEMINI_API_KEY`. Set `GEMINI_MODEL` if the id is rejected. Groq then writes the digest from the notes it already collected. |
| `git push` fails with 403 | Workflow token is read-only | Settings → Actions → General → Workflow permissions → Read and write. |
| Nothing arrived in the morning | Cron skipped, or the run started after 10:00 Zagreb | Check the Actions tab. The window is `7 <= hour <= 9`. Widen that check in `should_run` only if runs regularly land later. |
| Same headline twice | Two URLs for one story | Expected edge case. Old URLs are already listed in the prompt. |
| Workflow no longer scheduled | GitHub disables scheduled workflows after long inactivity | The daily `sent.json` commit counts as activity. If it was disabled, turn the workflow back on under Actions. |
| Warning message, job red | Both models failed, or every URL was already in `sent.json` | Read the status lines (`gemini failed`, `groq failed`, `no new items`). Fix the key or wait for a later news day. A manual run the same day will try again. |

## Security

This repository is public. Actions logs, run history, `profile.md`, and `sent.json` are visible to anyone. Secrets are not.

- Put keys only in Actions secrets. Nothing in the tree should contain a token, a chat id, or a bot username.
- The script prints status and a short exception type plus a trimmed reason. URLs and bearer values are stripped from that reason. It does not print digest text, raw API bodies, or Telegram error payloads (those can echo request details).
- The workflow does not use `pull_request_target`, so a fork’s pull request cannot receive these secrets.
- The bot is used only for `sendMessage`. If a token leaks, revoke it in BotFather, create a new one, and update `TG_TOKEN` everywhere that bot is configured.

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 Krešimir Iličić.
