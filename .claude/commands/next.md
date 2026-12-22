---
description: Propose the next 2-hour session from PLAN.md and LOG.md
---
Read `docs/PLAN.md`, the last three entries of `docs/LOG.md`, and run `uv run pytest -q` to see which core tests still xfail.

Then propose ONE session of about 2 hours:
1. The goal in one sentence, tied to a PLAN.md checkbox.
2. Which file(s) Rafael will write (core) and which you will write (plumbing). Respect the core/plumbing split in CLAUDE.md: do not write core code.
3. The concept he needs first, in at most 5 sentences, plus one question for him to predict the answer to before coding.
4. The tests that should go from xfail to pass by the end (names), and the command to check.
5. One trap from the CLAUDE.md pitfalls list that applies to this session.

Keep it under 30 lines. No preamble.
