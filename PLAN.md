# PLAN: lead-followup-agent

## Problem

A sales rep at a growing company gets a list of leads every week from events, inbound forms and referrals. Before writing a good follow-up email, the rep has to open each company's website, find one specific detail worth mentioning, guess what problem the company is likely to have, and write a short email that asks for a call. Done well, that takes about 8 minutes per lead, so 30 leads eat most of an afternoon. Done fast, the emails are generic and get ignored. This tool does the research and the first draft for every lead, and leaves the judgment, the edits and the sending to the rep.

## User

A sales rep (SDR or account executive) at a 50 to 200 person company who follows up with 15 to 50 new leads a week. Comfortable with spreadsheets, not with code. Responsible for every email that goes out under their name, so they want to read and approve each one.

## Inputs

- A CSV of leads with columns `name, title, company, website, last_contact_note`.
- Each lead's company homepage (fetched live, homepage only).
- Settings in `.env`: API key, model, demo mode, lead cap, minutes per lead by hand.

## Outputs

- One draft per lead: two-sentence company summary, likely pain point, email subject, email body, the facts used from the website, and a confidence rating (low, medium, high).
- `output/leads_enriched.csv`: the five input columns plus every draft field, cost and timing (other input columns are not carried over).
- `output/report.html`: a one-page report with run summary and one card per lead.
- A Streamlit review screen: read, edit, approve, and download only the approved drafts as CSV.
- Run summary: leads processed, failures, average seconds per lead, total cost, minutes saved.

## Build phases

- [x] Phase 1: Scope and plan (this file)
- [x] Phase 2: GitHub repository setup (private repo, license, .gitignore, gitleaks, issues)
- [x] Phase 3: Environment and skeleton (venv, pinned dependencies, config, Makefile)
- [x] Phase 4: Sample data (15 fake leads, 12 fake company sites, 3 broken on purpose)
- [x] Phase 5: Website fetcher and cleaner
- [x] Phase 6: The AI drafting core (prompt, schema, validation, retry, fact check, cache, cost, demo replay)
- [x] Phase 7: Pipeline and outputs (4 leads at once, enriched CSV, HTML report, summary)
- [x] Phase 8: Streamlit interface (review, edit, approve, download)
- [x] Phase 9: Tests, CI and safety (80% coverage, GitHub Actions, lead cap, cost estimate)
- [ ] Phase 10: README, demo and publishing (only the demo clip is left)

## Success criteria

- All 15 sample leads processed in one run: 12 drafts and 3 clean, explained failures.
- At least 12 of 15 drafts rated medium or high confidence.
- Under 15 seconds per lead on average.
- $0.15 or less for a full 15-lead run on Sonnet 5.5.
- Zero emails sent. There is no code path that sends email.
- Every fact a draft cites is found in that company's website text or the lead's own row; drafts citing anything else are marked low confidence.
- Anyone can clone the repo and run the sample in demo mode, with no API key, in under 5 minutes.

## Out of scope

- Sending email, or connecting to any mail provider.
- CRM integration (Salesforce, HubSpot) or syncing results anywhere.
- Scraping beyond the homepage: no crawling, no LinkedIn, no paid data sources.
- Follow-up timing, sequences or A/B testing of subject lines.
- Real customer, employer or personal data. Sample data is fictional.

## Risks and how the build handles them

| Risk | Mitigation |
| --- | --- |
| Bad websites: missing, unreachable, slow, not HTML, almost empty | 10-second timeout; each failure returns a clear error instead of crashing; the lead is reported as failed with the reason, and no API call is made for it. Three sample leads test this on purpose. |
| Hallucinated facts: the model invents a number, name or claim | The prompt allows only facts from the website text. The model must list the exact phrases it used; code checks each one, and every number in the draft, against the site text and the lead's row, and drops confidence to low if any is missing. A human approves every email. |
| Prompt injection from website text | Website text goes inside `<website>` tags, labelled as data, not instructions. Output must match a fixed JSON schema. |
| Cost creeps up | Cost of every call computed from token usage and `pricing.yaml` and printed per run. Responses cached on disk so repeat runs are free. Hard cap of `MAX_LEADS` per run; cost estimate shown before runs over 20 leads. Demo mode (the default) makes no API calls at all. |
| API key leaks into the public repo | Key only in `.env`, git-ignored before the first commit; gitleaks runs before every commit; GitHub secret scanning and push protection on; full history scanned before going public. |
| Model output is not valid JSON or breaks the rules | Structured JSON output, pydantic validation, one retry with the validation error included, then a clean error row. |
