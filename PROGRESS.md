# Progress

One line per phase. A new Claude Code session reads this first and resumes from the first unfinished phase.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Done | 2026-12-21 | git, Python 3.14, gh 2.108 (logged in). `make` is not installed on Windows: use `.\make.cmd <target>`. |
| 1. Scope and plan | Done | 2026-12-21 | PLAN.md, issue #1 |
| 2. GitHub repo setup | Done | 2026-12-21 | Private repo, topics, label, issues #1 to #10 |
| 3. Environment and skeleton | Done | 2026-12-21 | PR #11 |
| 4. Sample data | Done | 2026-12-21 | PR #12; 12 sites + 3 broken leads |
| 5. Website fetcher | Done | 2026-12-21 | PR #13; 12 OK, 3 clean errors |
| 6. AI drafting core | Code done, live call pending | 2026-12-21 | PR #14. No live API call has been made yet: `scripts/record_demo.py` is the first one. |
| 7. Pipeline and outputs | Done | 2026-12-21 | PR #15 |
| 8. Streamlit interface | Done | 2026-12-21 | PR #16 |
| 9. Tests, CI and safety | Done | 2026-12-21 | PR #17; coverage gate at 80% |
| 10. README, demo, publishing | In progress | 2026-12-21 | README and docs written, three reviews done and fixed. Still open: everything below. |

## Left to do

1. First live run: with a key in `.env`, run `.venv\Scripts\python scripts\record_demo.py`. It records the demo replay
   and prints the real numbers and the prompt-injection result. Until then demo mode drafts nothing.
2. Fill in the README results section from that run, with one full example, and hand-grade the 12 drafts.
3. Commit `demo_cache/`. `test_recorded_demo_still_replays` then guards it in CI.
4. Record `docs/demo.gif`.
5. Before going public: full-history secret scan with the gitleaks binary (`gitleaks git --redact --log-opts="--all" .`;
   the pre-commit hook only scans staged changes), fresh-clone check in demo mode, CI green.
6. Go public only after the owner says yes. Then turn on Secret scanning and Push protection, add the social preview, pin it.
