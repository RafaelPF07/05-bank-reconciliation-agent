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

## D-008: Payee names are compared word by word, not as whole strings (2026-12-22)
Status: accepted
Context: On seed 7 (stress set, 24 months), whole-string rapidfuzz scorers gave unrelated companies up to 0.57 to 0.85, overlapping the true pairs. They also cannot see that "KBM" is Kestrel Builders Merchants.
Decision: `name_similarity` is the weighted share of the contact's words found in the bank text (equal, truncated, squeezed or typo), the first word counting double, with a 0.85 floor when a short word is a full abbreviation. `rapidfuzz.fuzz.ratio` is still used per word, for typos.
Alternatives: `partial_ratio`, `token_set_ratio`, `WRatio` on the normalised text. Table: `uv run python scripts/evaluate.py features`.
Consequences: AUC is 1.0 on seed 7, but the abbreviation rules were written after reading `synth/vocab.py`, so that figure is optimistic for real payees. "First word is distinctive" fails for names like "The Paint Shop". Re-measure on pilot data.

## D-009: Reference similarity is a short list of allowed damage, not an edit distance (2026-12-22)
Status: accepted
Context: Consecutive invoices from one supplier differ by one digit. An edit distance calls CES1070 and CES1071 86% similar, which is evidence for the wrong bill.
Decision: exact after normalisation 1.0, letters missing 0.9, last digit missing 0.7, anything else 0. The invoice total in its own currency ("EUR 1764.00") counts as an exact reference. A line that quotes a different invoice of the same supplier sets `ref_conflict`, which blocks auto-matching.
Alternatives: `fuzz.ratio` on references.
Consequences: Damage we did not list scores 0 and the line leans on name and amount.

## D-010: Confidence is evidence times rivalry (2026-12-22)
Status: accepted
Context: The first version added points for the margin over the best rival. On the stress set, two identical open bills then scored about 0.95 each.
Decision: P = sigmoid(evidence points) x factor. The factor is 1 with a clear lead or a unique subset, and 0.5 for a tie. The points are hand-set on seed 7.
Alternatives: logistic or isotonic regression. Not used: with almost no wrong candidates to learn from, a fit would be driven by the generator's quirks.
Consequences: Confidence comes out close to either 0.5 or 1.0. The middle of the scale is almost empty, so it is untested there.

## D-011: Only confident matches close a line and a bill (2026-12-22)
Status: accepted
Context: Real bug on the stress set. An unsure stage 2 guess (0.41) used up the right bill. Stage 3 then saw only its twin, called it unique, and auto-matched two instalments to the wrong bill.
Decision: The pipeline removes only stage 1 and 2 matches at or above the auto threshold. Unsure pairs stay open, and stage 3 treats them as rivals (`flag_conflicts(..., rivals=unsure)`).
Alternatives: Raise `min_score` (hides the guess from the reviewer too).
Consequences: One line can have several proposals in the queue. Approving one retires the others (see D-016).

## D-012: Batches use one reading per contact; retention stays open after the cash is paid (2026-12-22)
Status: accepted
Context: A retention release pays the retention of bills whose cash was matched months earlier. The original pipeline had already removed them, and `max_items = 6` could not cover ten bills.
Decision: A bill matched on its cash-after-retention amount is offered to stage 3 again with only the retention outstanding. A batch is all usual cash amounts or all retentions, never a mix. Besides the subset search, a sliding window tries every run of consecutive bills, of any length.
Alternatives: Raise `max_items` (node counts and accidental solutions both explode). Allow a mix (twice the options per bill, so nearly any total is reachable).
Consequences: A payment that mixes this month's work with an old retention, a payment net of a credit note, or a release of half the retention is not found. It shows as unexplained.

## D-013: Threshold 0.97; everything frozen before looking at held-out seeds (2026-12-22)
Status: accepted
Context: `choose_auto_threshold` on seed 7 (24 months, clean + stress, 898 candidates, 32 wrong) returns 0.498 for 99% precision. No wrong candidate scored above 0.55, and only one candidate of any kind fell between 0.55 and 0.97. The sweep therefore cannot tell 0.55 from 0.97. Reproduce: `uv run python scripts/evaluate.py sweep`.
Decision: Keep `auto_threshold = 0.97` and `review_threshold = 0.40`. On seed 7 the higher value costs one candidate, and a wrong auto-match costs far more than a review. Weights, tolerances and limits are those in the commit that adds this entry.
Held-out seeds, named before any was run: 11, 23 and 42 for the headline, plus 100 to 119 pooled for a tighter error bound. All at 6 months, clean and stress. The end-to-end test also uses seed 11 at 8 months. If any matching code changes after these are seen, that must be recorded here and fresh seeds used.
Consequences: The threshold is a judgement, not a measured optimum. It has to be chosen again on labelled pilot data.

## D-014: Denominators (2026-12-22)
Status: accepted
Decision: Auto-match rate = lines with an auto link / lines with a true match. Precision = correct auto links / auto links. Line accuracy = lines whose auto link set is exactly right / lines with an auto link, and a wrongly matched fee line counts as wrong. The queue counts proposals, not lines. Matchable lines with neither an auto-match nor a proposal are counted in the notes. Time saved is None until a review has been timed.
Alternatives: Line accuracy over all matchable lines (mixes coverage with correctness; the auto-match rate already reports coverage).

## D-015: A stress set, because the clean set is too easy (2026-12-22)
Status: accepted
Context: The first working version scored 100% precision on seed 7. The clean generator has no missing bills, no same-supplier twins and no typos, so it cannot show a matcher failing in those ways.
Decision: `synth/stress.py` removes 10% of bills from the ledger, adds an unpaid twin to 15%, puts typos in 15% of payee names, and weakens references. It found the bugs in D-010 and D-011. Both sets are always reported.
Consequences: The damage rates are guesses, not measurements of real books.

## D-016: Two matching rules changed after the first held-out run; fresh seeds from here (2026-12-22)
Status: accepted. Supersedes the freeze and the held-out seeds in D-013.
Context: First run at commit 25d5cc6. Clean seeds 11, 23, 42: 419/419 links right, 316 of 350 matchable lines auto-matched. Clean seeds 100 to 119: 2,887/2,887. Stress seeds 11, 23, 42: 317/317. Stress seeds 100 to 119: 2,153/2,157, so four wrong. Claude looked at those four:
- three retention releases were matched to a run of bills containing an unpaid twin in place of the paid original;
- one line whose real bill was missing went to a 115-day-old bill for the same round amount.
Decision: (1) Retention can only be released on a bill whose cash part is matched. Other bills are tried only as a fallback and always reviewed. (2) `date_fit` is worth 4 log-odds points instead of 1 (base moved from -11 to -14, so an on-time payment scores the same). Both were checked on seed 7 only. The threshold stays 0.97.
Fresh held-out seeds, named before any was run: 201, 202, 203 for the headline and 300 to 319 pooled, 6 months, clean and stress.
Consequences: Seeds 11, 23, 42 and 100 to 119 are no longer held out for this version. They may still be reported, labelled as seen. Changing the rules again needs new seeds again.

## D-017: Correction to D-016, and two more guards before the fresh seeds (2026-12-22)
Status: accepted
Context: Commit d4e2650 contains only half of D-016 (the date weight): the retention edit had failed to apply, and Claude committed without a passing test run. With it applied, seed 7 stress at 24 months showed a new error: four of about 27 retained bills, scattered over 14 months, summed to an unrelated line by accident.
Decision: (1) The retention rule of D-016 is applied. (2) A retention release is unique only if it is one unbroken run of bills by issue date; a scattered set is reviewed. (3) `ref_conflict` for a group now also fires when the line quotes an invoice number, in that supplier's style, that is not in the ledger.
The fresh seeds named in D-016 (201 to 203, 300 to 319) still had not been run when this was committed.
Consequences: The same accident can happen to an ordinary batch. In the cash window there are far fewer open bills, but the risk is not zero and grows with the number of open bills per supplier.

## D-018: Review, rerun and chase rules changed after running the full loop (2026-12-22)
Status: accepted
Context: Running ingest, match, review, chase and report on synthetic files showed gaps that unit tests had not.
Decision:
- Approving a proposal closes the other undecided proposals for the same bank line. They become `no_match`, not `rejected`, so they do not count as human disagreement.
- `fernrec match` replaces undecided proposals from earlier runs. Approved lines and items are left out, and a rejected pairing is not proposed again.
- The review page lists every line that nothing explains.
- Chase drafts ask for the amount due without retention, and skip invoices where only retention is outstanding.
- Time saved needs at least 10 timed reviews.
Consequences: If a bill's cash payment is approved by hand, a rerun leaves the whole bill out, so its later retention release will show as unexplained. That is safe, but it costs a manual match.

## D-019: A paid Xero bill is imported as fully open (2026-12-22)
Status: accepted, not yet checked against a real Xero response
Context: Xero reports AmountDue 0 on a paid bill. Under D-007 that means "no payment is plausible", so past months would match nothing.
Decision: `invoice_to_ledger_item` stores no outstanding balance when AmountDue is 0. A part-paid bill keeps its balance.
Consequences: A part-paid bill whose first instalment is in the bank file will not match that instalment on amount. For a historical test, leave the AmountDue column of the ledger CSV empty.

## D-020: An approval cannot pay a bill more than it can take (2026-12-22)
Status: accepted, extended the same day
Context: The review page refused to use a bank line twice, but accepted two full payments of one bill.
Decision: Approving returns 409 if the money already matched to a bill (auto or approved) plus this proposal exceeds `assignment.capacity_pence`:
- the outstanding balance for a single payment, so a CIS bill paid in full by mistake can still be approved;
- gross minus the CIS deduction once anything else is matched, because the deduction goes to HMRC;
- plus 2p on GBP bills, or 5% on foreign bills (the stage 2 tolerance).
The proposal stays in the queue, so it can be rejected. A lock stops two quick clicks from both passing. No matching rule or threshold changed.
Measured: on seeds 7, 11, 23, 42, 100 to 119, 201 to 203 and 300 to 319, clean and stress, the new check refused 9 wrong proposals and no right one.
Consequences:
- An overpayment of more than 2p on a GBP bill can only be rejected in the page, and must be handled in the accounts.
- A CIS bill paid without deduction in several instalments is refused after gross minus CIS.

Update, same day: the pipeline had the same fault, now fixed.
Problem: £10,000 bill, 5% retention, £9,500 due. A £9,500 payment and a £500 release were both auto-matched, because the bill reopened for its full retention whatever its balance.
Decision (the one matching rule changed since D-017; thresholds unchanged):
- A bill reopens for min(retention, balance - cash), and not at all if that is zero or less.
- If less than the full retention is owed, some of it seems to be settled already. Such a bill is never auto-matched, by any stage. It is offered for review.
- `overpaid_items` is a last guard: if automatic matches together exceed a bill's capacity, all of them go to review. It never fired in the 180 sets below. A test puts the old fault back to prove that it works.
Measured:
- With no AmountDue, nothing moved. All proposals on 49 seed and length combinations, clean and stress, are identical before and after, including confidence and links.
- With AmountDue filled on some bills by the test helper `_with_balances` (seeds 500 to 529, 12 months, clean and stress, 5%, 15% and 40% of bills): 0 over-allocations in 180 sets.
- In those sets 173 of 37,500 auto links were wrong, all on the stress set: 25/5,913, 48/5,569 and 100/4,964. The code before this fix made the same 173. When the paid bill's balance is wrong, its usual amount is ruled out, and an identical unpaid twin then looks like the only match.
- With no balances, the same seeds gave 9,125/9,125 links right (clean) and 6,065/6,067 (stress). The two wrong links are one accidental batch of two bills, the risk named in D-017. No rule was changed because of it. Seeds 500 to 529 are now seen.
Consequences: AmountDue is trusted when it is present, so a wrong balance is worse than none. Leave it empty in the ledger CSV.

## D-021: Robustness study, fixed before it is run (2026-12-22)
Status: accepted
Context: The generator and the matcher have the same author and share assumptions, so near-perfect precision is partly built in:
- `_mangle` damages references in five ways and `reference_similarity` accepts those same ways.
- The abbreviation rules were written after reading the generator's list of bank aliases (D-008), and every supplier there has a different first word.
- Payments equal the expected cash to the penny. Fees are always separate lines.
- Batches are one supplier's whole month and hold at most 5 bills; the search allows 6. Releases are always an unbroken run of bills, which is the rule that makes them unique (D-017).
- Payments fall well inside the matcher's date windows. Nothing is paid twice, and in the clean set every bill gets paid.
Decision: `synth/corrupt.py` breaks these assumptions one at a time, in fifteen ways. `scripts/robustness.py` measures the result.
Fixed now, before any result exists on these seeds:
- Matcher: exactly as in commit 6711361. No rule, weight or threshold changes because of seeds 900 to 919.
- Seeds 900 to 919, 12 months, clean and stress sets. The stress set is the main result.
- Rates: each kind alone on 5%, 15% and 30% of the rows it can apply to; all fifteen together at 1%, 2% and 5% each; every supplier renamed.
- Measures: auto-match rate; wrong lines / auto-matched lines, where a line is wrong unless its set of links is exactly right; how often the right answer is in the queue. Intervals resample whole seeds.
- A match to the second copy of a bill that was entered twice counts as wrong.
- Every condition is reported, good or bad.
- If a fault in the code is found and fixed, the fixed version is measured against the old one on seeds 930 to 949, which stay unused until then.
Caveat: missing bills, twins and weak references were already in the stress set at fixed rates (D-015), and wrong balances in D-020. The other kinds are new. All rates are guesses, so this shows which faults hurt, not how often the pilot business's books would have them.

## D-022: What the first robustness run showed, two faults fixed, fresh seeds (2026-12-22)
Status: accepted. The seeds below were named, and this text committed, before they were run.
Two faults broke rules already written down. Thresholds and weights did not change.
1. Instalments had no `ref_conflict` check (batches always had one). Two payments quoting bills that are not in the ledger added up to a third bill and were auto-matched at 0.991. Found by reading the code and shown with a hand-made example (commit 3f01c7b).
2. D-009 says a conflict blocks auto-matching. It did not if the quoted reference also looked like a damaged form of this bill's number, for example 0.984 with the last digit missing. A conflict now cancels the damaged-reference points. Found by looking at the wrong lines of the first run.
What had been seen, and when:
- Seeds 900 to 919: run in full with the matcher of 6711361, as D-021 promised. Results: `docs/ROBUSTNESS.md`. An earlier attempt was stopped part-way, so some clean-set totals (nearly all "0 wrong") had been seen when fix 1 was committed. Fix 2 comes directly from these seeds. They are seen.
- Seeds 930 to 949: run before and after fix 1. Wrong lines over all conditions went from 2,250 to 2,201. They are seen too, because fix 2 came later.
- Seeds 960 to 979, 12 months, same conditions as D-021: not run yet. They give the headline for the final matcher, with the old matcher (6711361) run beside it. No matching change follows, whatever they show.

Results (added after the run):
- Seeds 960 to 979, all 100 conditions together: wrong lines 2,150 before both fixes and 2,050 after; auto-matched lines 362,047 and 361,743. The fixes remove about one wrong line in twenty. They do not touch the main cause.
- The earlier seed tables (11, 201 to 203, 300 to 319, 500 to 529) keep the same auto-match counts and links. Only the queue moved: 154 to 149 and 517 to 494 (clean), 479 to 475 and 1,201 to 1,182 (stress).
- D-009 is now true as written. D-013's sweep now gives 896 candidates and 30 wrong, with the same answer.
- The main cause of wrong matches is a missing or ruled-out bill with a same-amount bill beside it (`docs/ROBUSTNESS.md`).

## D-023: What to do about identical bills when one is ruled out (2026-12-22)
Status: OPEN. This is Rafael's decision. Nothing has been changed.
Context: Two bills from one supplier for the same amount tie, and a person decides. But if one of them is missing, or its AmountDue is wrong, the other looks like the only match and is auto-matched. The options do two different jobs: B and C deal with wrong balances, D with missing bills too.
Measured on the stress set, seeds 960 to 979, 15% of bills hit (`scripts/robustness.py options`). Auto-match rate, and wrong / auto-matched lines:

| Option | No damage | Wrong AmountDue | Bill never entered | Never entered, twin was |
|---|---|---|---|---|
| A. Keep as it is | 79.8%, 0 / 3,667 | 72.2%, 29 / 3,315 | 78.1%, 68 / 3,237 | 78.7%, 175 / 3,353 |
| B. Ignore AmountDue | 79.8%, 0 / 3,667 | 79.8%, 0 / 3,667 | same as A | same as A |
| C. Review if a same-amount bill is ruled out only by its balance | 79.8%, 0 / 3,667 | 70.9%, 0 / 3,255 | same as A | same as A |
| D. Auto-match one line to one bill only with some reference | 49.8%, 0 / 2,288 | 44.2%, 8 / 2,030 | 48.2%, 40 / 1,994 | 49.0%, 95 / 2,051 |

For and against:
- A: nothing to build. Safe only if AmountDue is left empty and the ledger is complete.
- B: looks best here, but the test flatters it, because every balance in it is wrong. With true balances it would give up the part-paid protection of D-020.
- C: uses good balances and distrusts them only where it matters. Costs about 1 point of automation when 15% of balances are wrong, and nothing when they are empty.
- D: the only one that helps with missing bills, and it removes less than half of those errors. It costs 30 points of automation.
Questions for Rafael: will the pilot ledger have AmountDue filled in? How often is a pilot bill missing when it is paid? How many pilot payments quote an invoice number?
