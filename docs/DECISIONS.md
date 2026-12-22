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
