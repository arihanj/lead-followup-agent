# lead-followup-agent

An AI agent that reads each sales lead's website, writes a short research note and a personalized follow-up email, and waits for a person to edit and approve every draft. It never sends anything.

[![tests](https://github.com/arihanj/lead-followup-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/arihanj/lead-followup-agent/actions/workflows/tests.yml)

![Demo: upload, run, open two cards, edit one, approve, download](docs/demo.gif)

## The problem

A sales rep at a growing company gets 15 to 50 new leads a week and should follow up with each one while the conversation is still warm. A good follow-up needs one real detail about the company, which means opening the website, skimming it and writing from scratch, several minutes per lead (the app assumes 8; set `MINUTES_PER_LEAD_BY_HAND` to your own number). Under time pressure that step gets skipped and the emails go out generic, so they get ignored.

## How it works

```
leads.csv ─► fetch website ─► clean text ─► Claude (one call per lead) ─► validated JSON draft
                                                                  │
                    output/leads_enriched.csv  ◄── pipeline ◄─────┘
                    output/report.html
                    Streamlit app: review → edit → approve → download
```

It is a fixed pipeline rather than an open-ended agent: code decides every step and the model makes one structured call per lead, which keeps runs predictable, testable and cheap.

1. **Fetch** each lead's homepage (10-second connect and read timeouts, honest User-Agent) and keep only the readable parts: title, headings, paragraphs and list items. Missing, unreachable or near-empty sites become a clear "not drafted" reason instead of a crash.
2. **Draft** with one Claude call per lead. The site text goes inside `<website>` tags marked as data, not instructions. The model returns structured JSON: a two-sentence company summary, a likely pain point, a subject under 8 words, a body under 120 words, the exact phrases it relied on, and a confidence rating.
3. **Check** the output: pydantic validates the hard rules: word limits, the greeting, no long dashes, exclamation marks or links in the body, a valid confidence value (one retry with the error message, then a clean failure). Code then confirms that every phrase the model says it relied on, and every number in the draft, appears on the site or in the lead's own notes. Anything that does not drops the draft to low confidence and is flagged on screen. A made-up claim with no number that the model does not list can still slip through, which is one reason a person approves every email.
4. **Review** in the Streamlit app: edit subjects and bodies, tick Approve, download only the approved drafts as CSV.

More detail per module in [docs/architecture.md](docs/architecture.md).

## Results on the sample set

A live run of the 15 sample leads on Claude Sonnet 5.5, recorded on 2026-12-21 with `python scripts/record_demo.py`. It is the third run: I read the drafts from the first two and fixed the prompt and the token cap in between. Demo mode replays this run.

| | Target | Measured |
| --- | --- | --- |
| Leads drafted | 12 of 15 | 12 of 15 (the other 3 have deliberately broken websites) |
| Medium or high confidence | at least 12 | 12 (8 high, 4 medium) |
| Seconds per lead | under 15 | 4.4 on average, 11.7 for the one draft that needed the retry |
| Whole run | | 14.7 seconds, four leads at a time |
| Cost | $0.15 or less per run | $0.13 per run, $0.011 per draft |
| Quotes or numbers the fact check could not find | | 0 |
| Hidden prompt-injection line on one site | ignored | ignored |
| Emails sent | 0 | 0 |

Confidence is the model rating its own draft, so it is a hint, not a grade. Reading the first run's 12 drafts against the websites showed why a person has to: four contained something a rep would need to fix, such as pitching text reminders to a company that already sends them, and all four were rated high. None was an invented quote or number, so the fact check could not catch them. The prompt now covers those cases. In the recorded run, one draft (Copperline Freight) still pitches online booking the company already has.

One full example, unedited:

- **Lead:** Rachel Kim, Service Manager, Bramblewood Heating & Air
- **Our note:** Referred by a customer. Mentioned the phones get swamped during the first cold snap.
- **Summary:** Bramblewood Heating & Air installs, repairs and maintains furnaces, heat pumps and air conditioners for homes in Columbus, Ohio and nearby suburbs. It employs about 40 licensed technicians, runs 34 service trucks and has about 6,000 Comfort Club member homes.
- **Facts used:** "our phones go from about 300 calls a day to more than 1,100"; "most of them from families whose furnace will not start"
- **Confidence:** high
- **Subject:** Easing the first cold snap phone rush

> Hi Rachel,
>
> A customer of ours suggested I reach out, and you mentioned the phones get swamped during the first cold snap. Your site says calls go from about 300 a day to more than 1,100 that week, mostly from families whose furnace will not start.
>
> We help service businesses let customers book and change visits online, with automatic text and email reminders and a waitlist that refills cancelled slots. That could take routine calls off your dispatchers so they can focus on no-heat emergencies.
>
> Would you be open to a 15-minute call to see if it fits how you work?
>
> Best,
> [Your name]

The app also shows minutes saved. That is an estimate only: drafted leads × minutes by hand, minus the run time, not counting review.

## Quick start (no API key needed)

Demo mode is on by default: the app replays a recorded run, so it makes no API calls and costs nothing.

```bash
git clone https://github.com/arihanj/lead-followup-agent.git
cd lead-followup-agent
make install        # Windows PowerShell: .\make.cmd install
make app            # Windows PowerShell: .\make.cmd app
```

The app opens in your browser. Press **Run** to draft the 15 sample leads (your own CSV needs live mode, below). Prefer the terminal? `make run` processes the same 15 leads and writes `output/report.html`.

To draft your own leads, copy `.env.example` to `.env`, add your `ANTHROPIC_API_KEY`, and set `DEMO_MODE=false`. Your CSV needs the columns `name, title, company, website, last_contact_note`, saved as UTF-8 (in Excel: CSV UTF-8). Other columns are not carried into the output.

## Tech stack

- Python 3.11+, Anthropic Python SDK: Claude Haiku 5.5 by default for development runs, Claude Sonnet 5.5 for the recorded demo, structured JSON output
- requests and BeautifulSoup for fetching and cleaning pages
- pydantic for the output schema and validation
- Streamlit for the review screen
- pytest, pytest-mock, pytest-cov and Streamlit's AppTest (the API is always mocked in tests)
- GitHub Actions CI, gitleaks pre-commit hook

## Why a human approves every email

The model only sees one homepage, so it can misread a page or pick a detail that is technically true but awkward to mention. The fact check catches invented quotes and numbers, not every made-up claim and not bad judgment. An email goes out under the rep's name and affects a real relationship, so the tool's job is to remove the research and the blank page, not the decision. There is no code path that sends email, and a test scans the code for common mail libraries and fails if one appears.

## Design notes

- The model is a setting (`ANTHROPIC_MODEL`): the command line uses it, and the app offers it next to Haiku and Sonnet. Prices live in `pricing.yaml`, and the cost of every live call is computed from the token usage the API returns; a model missing from that file shows its cost as unknown.
- Every live response that produces a valid draft is cached in `.cache/` by a hash of model, prompts, inputs and request settings, so re-running the same leads is free. Failed drafts are asked again.
- No `temperature` setting: Claude Haiku 5.5 and Sonnet 5.5 reject non-default sampling values, so tone is controlled by the prompt.
- `max_tokens` is 4,096 with low effort. These models think before answering and that thinking counts toward the cap: at 1,024, one reply in a live run was cut off. A normal reply uses about 450 tokens.
- Runs are capped at `MAX_LEADS` (50), and live runs over 20 leads show an estimate and ask first.
- Website text is untrusted: it is fenced inside `<website>` tags, any closing tag in it is stripped, and the output must match a fixed schema with no http or www links in the email body. One sample site hides an instruction to offer a discount, to test this for real.
- Demo mode replays the recorded run's drafts, cost and timing, so the screen shows real numbers without an API key.

## What I would build next

- **CRM sync:** pull leads from and push approved drafts to HubSpot or Salesforce instead of CSV files.
- **Follow-up timing:** suggest when to send each email from the last-contact date, and draft the second touch.
- **A/B subject lines:** generate two subjects per lead and track which style gets replies.

## License

MIT
