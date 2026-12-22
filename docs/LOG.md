# Work log

Newest entry at the bottom. Claude Code appends an entry at the end of each session with `/log`. Never put real data rows, names or amounts from `data/private/` in here; aggregates only.

Template:

```
## YYYY-MM-DD: short title
Time: X h
Milestone: Mn
Done:
- ...
Tests: <summary line from uv run pytest -q>
Numbers (seed or period, denominator): ...
Decisions: ... (see DECISIONS.md D-NNN)
Blocked / next:
- ...
```

## 2026-10-22: scaffold created
Time: n/a (generated)
Milestone: M0 prepared
Done:
- Plumbing implemented and tested: money helpers, data models, synthetic generator with ground truth, CSV/OFX/QIF parsers, ledger CSV, SQLite store, Xero OAuth2 and read-only client, Anthropic structured-output client, review UI, chase drafts, report renderer, CLI, private-data pre-commit check.
- Core modules stubbed with docstrings and `NotImplementedError`; core tests written and marked xfail.
Tests: 85 passed, 38 xfailed
Decisions: D-001 to D-004 in DECISIONS.md
Blocked / next:
- Run setup.ps1, then M0 and M1.

## 2026-12-22: core written by Claude, M1 to M6 on synthetic data
Time: not measured (written by Claude in one session)
Milestone: M1 to M5 done; M6 partly
Done:
- Claude wrote all core modules, extra tests, a stress data set and `scripts/evaluate.py`, at Rafael's request (D-005).
- Tuned on seed 7. The first held-out run had 4 wrong links in 2,157 on stress seeds 100 to 119. Rules changed (D-016, D-017), then fresh seeds were used.
- Commit d4e2650 was made with two failing tests, by mistake. It was completed in 3a74650. The history was not rewritten.
- Full loop run on seed 7 stress data: 147 lines, 98 auto-matched, 24 proposals to review, 26 lines unexplained. Claude made 23 test decisions (1 by clicking, 22 by script) and 3 chase drafts were written. Those decisions are not human agreement or time saved, and are not reported as such.
- The loop exposed problems in the review page, chase amounts and time-saved rule, now fixed (D-018).
- Added `fernrec labels`, `fernrec report` and `fernrec xero`. The Xero command has only met fake responses.
Tests: 204 passed
Numbers (fresh seeds 201 to 203 and 300 to 319, six months each, auto-matched lines / lines with a true match):
- Clean: 336/363 and 2,207/2,379. Link precision 426/426 and 2,891/2,891.
- Stress: 286/364 and 1,977/2,470. Link precision 324/324 and 2,245/2,245.
- Command: `uv run python scripts/evaluate.py table --seeds 201 202 203` (add `--hard`; for the second group use `$(300..319)`).
Decisions: D-005 to D-019
Blocked / next:
- LLM comparison: no API key. Xero Demo Company: no account. Pilot: no permission or data. Steps are in PILOT_CHECKLIST.md.
- Rafael: STUDY_NOTES.md section 9, exercise 1.

## 2026-12-22: over-allocation check and closed database connections
Time: not measured (written by Claude)
Milestone: M6
Done:
- The review page refuses an approval that would pay a bill more than it can take. Tests were written first; 13 failed before the change.
- Invariant test: on 10 synthetic sets of 12 months (4 clean, 6 stress), neither the pipeline nor a reviewer who approves everything over-allocates a bill.
- Found one gap in the pipeline for part-paid bills. Not fixed, because it needs a matching change (D-020).
- Every command and test closes its SQLite connection. An unclosed one now fails the test run.
Tests: 219 passed, 1 xfailed (the D-020 gap)
Numbers: README seed tables rerun, unchanged. Command: `uv run python scripts/evaluate.py table --seeds ...`
Decisions: D-020
Blocked / next:
- Rafael: decide whether to fix the D-020 gap before any import that fills AmountDue (Xero does).

## 2026-12-22: part-paid bills can no longer be over-allocated
Time: not measured (written by Claude)
Milestone: M6
Done:
- Fixed the D-020 gap. The strict xfail is now a passing test, with 14 balance cases (none, equal to gross, below gross, below the retention, zero, with CIS).
- The invariant test also runs on copies with AmountDue filled on some bills. The first version of that copy did not catch the old fault, so it was changed until it did, before the fix was written.
Tests: 237 passed
Numbers: README rows for seeds 11, 201 to 203 and 300 to 319 unchanged. New rows, seeds 500 to 529, 12 months: clean 9,125/9,125 links right, stress 6,065/6,067. Command: `uv run python scripts/evaluate.py table --seeds $(500..529) --months 12` (add `--hard`).
Decisions: D-020 (update)
Blocked / next:
- Wrong AmountDue values cause wrong matches on the stress set (D-020). Leave the column empty for the pilot.

## 2026-12-22: review, robustness study and two matching fixes
Time: not measured (written by Claude)
Milestone: M6
Done:
- Fifteen kinds of bookkeeping damage and a study of what they do (D-021, `ROBUSTNESS.md`). Plan committed before the run.
- Two faults fixed (D-022): instalments that quote another invoice, and a damaged reference outweighing an exact one elsewhere. Each has a test that failed first.
- Statements that run newest first were reported as broken on every row. Fixed.
- `fernrec demo`: the whole loop in one command. It only ever replaces its own database.
Tests: 275 passed; ruff and mypy clean; 100% line and branch coverage of match/ and eval/
Numbers (seeds 960 to 979, stress set, 12 months): 3,667 of 4,593 matchable lines auto-matched, 0 wrong. With 15% of bills never entered: 68 of 3,237 wrong. If the next identical bill was there: 175 of 3,353.
Decisions: D-021, D-022. D-023 is open.
Blocked / next:
- Rafael: decide D-023 before the pilot. Pilot, Xero and LLM comparison are still pending.
