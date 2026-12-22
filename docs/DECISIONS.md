# Decision log

One entry per decision that changes behaviour or a metric. Newest at the bottom. Template:

```
## D-NNN: title (date)
Status: accepted | superseded by D-NNN
Context: what forced the decision
Decision: what we chose
Alternatives: what we did not choose and why
Consequences: what this makes easier or harder; how to revisit
```

## D-001: Money is integer pence (2026-10-22)
Status: accepted
Context: Exact amount matching is stage 1. Float sums fail equality for some lines, and VAT and CIS need defined rounding.
Decision: All money is `int` pence. Parsing goes through `Decimal` in `money.parse_pence`. Percentages are integer basis points and go through `money.pct_of`, rounding half up away from zero.
Alternatives: `Decimal` throughout (slower, heavier to store in SQLite, easy to mix with floats by accident). Floats with tolerance (hides real one-penny differences, which are signal in VAT and CIS rounding).
Consequences: SQLite stores INTEGER. The rounding rule for CIS is unverified against HMRC or the pilot business's software; revisit in M7 and record the answer here.

## D-002: Synthetic data with ground truth is the development set; real data stays in data/private (2026-10-22)
Status: accepted
Context: The project is for a real business, but financial data about identifiable people must not leak into git, chats or the CV repo. Tests also need known answers.
Decision: A seeded generator produces fictional counterparties and transactions with a ground-truth link set and a scenario tag per bank line. Real data is used only in the M7 pilot, only on Rafael's PC, and only aggregates leave `data/private/`. Guards: `.gitignore`, a pre-commit content scan, Claude Code deny rules.
Alternatives: Anonymising real data (re-identification risk, still effort to scrub). Using public datasets (none cover CIS or retentions).
Consequences: Synthetic results are an upper bound on realism. The README reports synthetic and real results separately. The generator's oracle must not be shown while writing `expected.py`.

## D-003: Read-only Xero, drafts-only emails, LLM never auto-matches (2026-10-22)
Status: accepted
Context: Xero's API does not let integrations reconcile statement lines, so write-back is not possible for the main job anyway. A wrong chase email to a paying customer costs a relationship. Model-reported confidence is not calibrated.
Decision: Request only `.read` granular scopes. The chase module has no send code and a test enforces no mail or HTTP imports. Stage 4 proposals are always `NEEDS_REVIEW`, and returned ledger ids must be a subset of those offered.
Alternatives: Writing payments back to Xero (needs write scopes and a stronger case; listed as a stretch). Letting high-confidence LLM answers auto-match (no calibration evidence).
Consequences: A person applies approved matches in Xero's UI. Revisit after measuring human agreement with LLM proposals.

## D-004: Subset-sum with bounded depth-first search (2026-10-22)
Status: accepted
Context: Batch payments and instalments need subset search. It is NP-complete in general; the dynamic programme is pseudo-polynomial in a target measured in pence.
Decision: Depth-first search with pruning, restricted to one contact's open items, with `max_items`, `max_nodes` and `max_solutions` limits. More than one solution, or a hit budget, means human review.
Alternatives: Pence-level DP (memory and time too large), meet-in-the-middle (kept as a stretch), ILP solver (extra dependency for small instances).
Consequences: Recall can drop on very large batches. Per-scenario metrics show it.

## D-005: Claude wrote the core modules, with study notes (2026-12-22)
Status: accepted
Context: CLAUDE.md section 3 says Rafael writes the core so they can explain it line by line. On 2026-12-22 Rafael was asked who should write it and chose "Write it all, plus study notes".
Decision: Claude (Claude Code) implemented `match/normalise.py`, `expected.py`, `deterministic.py`, `fuzzy.py`, `assignment.py`, `confidence.py` and `eval/metrics.py`, plus their extra tests. `docs/STUDY_NOTES.md` explains each function and lists the ones to re-implement from memory.
Alternatives: Rafael writes the core (the original plan; slower, but they would already know it).
Consequences: The repo works, but the authorship is Claude's until Rafael has re-implemented the parts they claim. The README says so. An interviewer who asks "did you write this?" should get the true answer.

## D-006: Materials above net clamps the CIS base to zero and warns (2026-12-22)
Status: accepted
Context: `net - materials` is negative if a bill was keyed wrongly.
Decision: Treat the base as 0, log a warning with the ledger id (no amounts or names), and carry on. The bill then expects its full gross, so a normal payment will not match it exactly and reaches a person.
Alternatives: Raise (one bad bill stops the whole month's run). Let it go negative (cash larger than the invoice, which is nonsense).
Consequences: The warning is the only sign of the bad bill. Revisit if real data has many.

## D-007: Nothing above the outstanding balance is a plausible payment (2026-12-22)
Status: accepted
Context: `amount_due_pence` was in the model but no rule used it. A subcontractor bill whose cash has been paid is still open for its retention.
Decision: `expected_amounts` drops every option above `outstanding_pence`, and adds the outstanding balance itself as an option. A bill with only retention left therefore offers exactly one amount.
Alternatives: A separate "retention still held" flag (a second way of saying the same thing).
Consequences: If a real Xero export already nets CIS off AmountDue, the outstanding balance equals the cash after CIS and still matches. Check this against one Demo Company bill.
