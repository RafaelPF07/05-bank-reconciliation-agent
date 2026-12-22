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
