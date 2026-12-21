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
| 6. AI drafting core | Done | 2026-12-21 | PR #14; live runs done. Prompt rules 8 to 11 and the 4,096 cap came from reading the live drafts. |
| 7. Pipeline and outputs | Done | 2026-12-21 | PR #15 |
| 8. Streamlit interface | Done | 2026-12-21 | PR #16 |
| 9. Tests, CI and safety | Done | 2026-12-21 | PR #17; coverage gate at 80% |
| 10. README, demo, publishing | In progress | 2026-12-21 | README with real results, docs, recorded demo. Still open: everything below. |

## Left to do

1. Owner grades the 12 recorded drafts (send as is, light edit, rewrite) and adds the count to the README results.
2. Record `docs/demo.gif`.
3. Before going public: settle the commit email on the merge commits, full-history secret scan with the gitleaks binary
   (`gitleaks git --redact --log-opts="--all" .`; the pre-commit hook only scans staged changes), fresh-clone check in
   demo mode, CI green.
4. Go public only after the owner says yes. Then turn on Secret scanning and Push protection, add the social preview, pin it.

Editing the prompt, the sample sites or the page cleaner invalidates the recording: run `scripts/record_demo.py` again.
