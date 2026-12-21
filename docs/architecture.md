# Architecture

```
leads.csv ─► fetch website ─► clean text ─► Claude (one call per lead) ─► validated JSON draft
                                                                  │
                    output/leads_enriched.csv  ◄── pipeline ◄─────┘
                    output/report.html
                    Streamlit app: review → edit → approve → download
```

## Modules

**`agent/config.py`** reads settings from the environment and `.env`: API key, model, demo mode, lead cap and minutes per lead by hand. Settings are read fresh on each call so tests and the app can change them; `.env` itself is loaded once at start-up, so restart the app after editing it. The placeholder key from `.env.example` counts as no key. The API key field is hidden from `repr`, so it never shows up in logs or tracebacks.

**`agent/fetch.py`** turns a URL into clean text. `fetch_site(url)` returns `FetchResult(text, title, ok, error, ms)`. It uses 10-second connect and read timeouts and an honest User-Agent, drops scripts, styles, navigation, headers and footers, and keeps the title, h1 to h3, paragraphs and list items in page order, capped at 4,000 characters. Empty URLs, timeouts, unreachable hosts, non-200 responses, non-HTML content and pages under 30 words come back as a readable error, not an exception.

**`agent/prompts.py`** holds the system prompt, the user prompt template and the JSON schema for structured output. The system prompt sets the role (a careful sales development rep), allows only facts from the website or the lead's own notes, and fixes the format: one specific detail, one 15-minute ask, under 120 words, no hype words, no em dashes. The user prompt wraps the site text in `<website>` tags labelled as untrusted data, and strips any `</website>` the page itself contains so it cannot break out.

**`agent/draft.py`** is the core. `draft_for_lead(lead, fetch_result)` makes one Messages API call with structured JSON output, then validates it with a pydantic model that enforces the hard rules (subject under 8 words; body under 120 words, starting "Hi", with no links; facts of 3 or more words; no long dashes or exclamation marks; confidence in low/medium/high). On a validation error it retries once with the error appended to the conversation; a second failure returns a row with `error` set. It then checks every item in `facts_used` against the site text and the lead's own notes: case, punctuation, plurals and word order are forgiven, but every word must be on the page, so a changed name fails, and a number counts only in the passage it is quoted from. Every number written in the summary, pain point, subject or body must also appear on the site or in the lead's row (any "15" is allowed for the call ask; numbers written as words are not checked). Anything that cannot be found drops confidence to low and is listed in `unverified_facts`. A made-up claim with no number that the model leaves out of `facts_used` is not caught; that is left to the person approving. Only replies that lead to a valid draft are cached, so a failure is never replayed. Refusals and API errors also become error rows, so one bad lead never stops a run.

**`agent/cache.py`** stores responses as JSON files keyed by a hash of model + system prompt + messages. Live responses go to `.cache/` (git-ignored), so repeat runs cost nothing. Demo responses go to `demo_cache/` (committed) under a key without the model, recorded once from a live run by `scripts/record_demo.py`. The recording run also saves its summary there, so demo mode shows the real run's timing instead of the second it takes to replay. In demo mode the app replays these and never creates an API client.

**`agent/cost.py`** prices a call from `response.usage` and `pricing.yaml`, and gives a rough estimate before large live runs.

**`agent/pipeline.py`** runs a whole CSV: it checks the columns, the lead cap and the API key before anything is fetched, then processes four leads at a time in a thread pool, keeping input order and calling a progress callback as each finishes. It writes `output/leads_enriched.csv` and a self-contained `output/report.html` in which every value is HTML-escaped, and returns a summary: leads, drafted, failed, confidence split, average seconds per lead, total cost and an estimate of minutes saved (leads drafted × minutes by hand, minus run time, not counting review). `python -m agent.pipeline <csv>` is the command-line entry point.

**`agent/sample_server.py`** serves `sample_sites/` on 127.0.0.1:8765 in a background thread, so the sample run works offline and never depends on a real website. The pipeline starts it automatically when the CSV points there.

**`app.py`** is the Streamlit review screen. Sidebar: upload a CSV (the sample is used when there is none), pick the model (fixed in demo mode, which replays one recording), see demo or live mode, run. Main area: four metric tiles, one expander per lead with an editable subject and body, the facts used and an Approve box. A download button exports only the approved drafts, with your edits. Edits survive reruns through `session_state`, and widget keys change on each new run so old edits never leak into new drafts.

## Safety

- The API key lives only in `.env`, which is git-ignored. gitleaks runs before every commit.
- Website text is treated as data, and output must match a fixed schema.
- There is no code path that sends email, and `tests/test_safety.py` fails if a common mail library or call appears in the code.
- Tests never call the API and ignore your `.env`. CI runs in demo mode with no key.
