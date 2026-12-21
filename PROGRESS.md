# Progress

One line per phase. A new Claude Code session reads this first and resumes from the first unfinished phase.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Done | 2026-12-21 | git, Python 3.14, gh 2.108 (logged in). `make` is not installed on Windows: use `.\make.cmd <target>`. |
| 1. Scope and plan | Done | 2026-12-21 | PLAN.md |
| 2. GitHub repo setup | Done | 2026-12-21 | License, .gitignore, gitleaks hook, topics |
| 3. Environment and skeleton | Done | 2026-12-21 | Pinned dependencies, settings, Makefile and `make.cmd` |
| 4. Sample data | Done | 2026-12-21 | 12 sites + 3 broken leads |
| 5. Website fetcher | Done | 2026-12-21 | 12 OK, 3 clean errors |
| 6. AI drafting core | Done | 2026-12-21 | Five live runs. Prompt rules 8 to 11 and the 4,096 cap came from checking the live drafts. |
| 7. Pipeline and outputs | Done | 2026-12-21 | Enriched CSV, HTML report, run summary |
| 8. Streamlit interface | Done | 2026-12-21 | Review, edit, approve, download |
| 9. Tests, CI and safety | Done | 2026-12-21 | GitHub Actions; coverage gate at 80% |
| 10. README, demo, publishing | In progress | 2026-12-21 | README with real results, docs and recorded demo done. Only the demo clip is left. |

## Left to do

1. Record a short demo clip (`docs/demo.gif`) and put it at the top of the README.
2. Owner grades the 12 recorded drafts (send as is, light edit, rewrite) and adds the count to the README results.

Editing the prompt, the sample sites or the page cleaner invalidates the recording: run `scripts/record_demo.py` again.
