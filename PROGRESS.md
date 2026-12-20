# Progress

One line per phase. A new Claude Code session reads this first and resumes from the first unfinished phase.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Partial | 2026-12-21 | git and Python 3.14 OK. GitHub CLI and `make` not installed yet: install in the morning with the user (needs admin prompt and browser login). |
| 1. Scope and plan | Done (awaiting user review) | 2026-12-21 | PLAN.md written. |
| 2. GitHub repo setup | In progress | 2026-12-21 | Local repo first; GitHub repo, issues and secret scanning wait for `gh` login. |
| 3. Environment and skeleton | Not started | | |
| 4. Sample data | Not started | | |
| 5. Website fetcher | Not started | | |
| 6. AI drafting core | Not started | | |
| 7. Pipeline and outputs | Not started | | |
| 8. Streamlit interface | Not started | | |
| 9. Tests, CI and safety | Not started | | |
| 10. README, demo, publishing | Not started | | |

## Waiting on the user (morning list)

1. Install GitHub CLI (`winget install --id GitHub.cli`) and log in (`gh auth login --web --git-protocol https`).
2. Confirm the commit name and email set for this repo (git config user.name / user.email).
3. Create an Anthropic API key with a $10 monthly limit and paste it into `.env`.
4. Turn on Secret scanning and Push protection in the GitHub repo settings.
5. Record the demo GIF, approve going public, social preview, pin, resume line.
