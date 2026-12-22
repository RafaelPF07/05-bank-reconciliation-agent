---
description: Review Rafael's core code without rewriting it
argument-hint: [path to a core module, e.g. src/fernrec/match/fuzzy.py]
---
Review `$ARGUMENTS` (or, if empty, every core module changed since the last commit: `git diff --name-only HEAD`).

Rules:
- Do NOT rewrite the code or paste a corrected version. Point at line numbers and say what is wrong and why.
- Check against the domain primer in CLAUDE.md: money in integer pence, signs and direction, CIS never on VAT or materials, retention on net, day-first dates, ambiguity sent to review rather than guessed.
- Check complexity: anything O(n x m) over all bank lines and ledger items, or unbounded subset search.
- Check that every decision that affects precision has a test. Name the missing tests.
- Run `uv run pytest -q` and `uv run ruff check .` and report results.

Output: a numbered list ordered by severity (bug, wrong domain rule, missing test, style). End with the single most useful next change. Be blunt.
