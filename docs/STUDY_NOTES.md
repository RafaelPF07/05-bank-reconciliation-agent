# Study notes: the matching core

Claude wrote the core on 2026-12-22 (D-005). These notes are for learning it well enough to explain it and to rewrite it. Do not claim to have written a function until you have done its exercise in section 9.

All figures are **synthetic**. Amounts are in pence unless they have a pound sign.

Suggested order: section 1, then one module a day with its exercise, then the interview questions.

## 1. The example everything rests on

A subcontractor invoices £10,000 net: £7,500 labour and £2,500 materials. CIS 20%, retention 5%, reverse charge applies.

```
net                                        1,000,000
VAT             0 (reverse charge)                 0
gross           net + VAT                  1,000,000
CIS deduction   20% x (1,000,000 - 250,000)  150,000    labour only
retention       5% x 1,000,000                50,000
cash            gross - CIS - retention      800,000    bank shows -800000
```

Three bank lines come from this one invoice:

1. The payment: £8,000.
2. The £1,500, inside the next monthly payment to HMRC.
3. The £500 retention, months later, often in one payment with other bills' retentions.

If the supplier charges VAT instead (the pilot business is an end user): VAT is 200,000 and gross 1,200,000. CIS is still 150,000, because it is never taken on VAT. Retention is 50,000, so cash is 1,000,000.

Payment entries for that second case: Dr Trade creditors 12,000; Cr Bank 10,000; Cr CIS liability 1,500; Cr Retentions payable 500. They balance.

**The point for matching:** £8,000 appears nowhere on the invoice. A matcher that looks for the invoice total misses every payment like this.

## 2. `normalise.py`: make both sides comparable

### `normalise_name`
- **Does:** upper case, no accents or punctuation, "AND" becomes "&", drops company suffixes (LTD) and bank noise words (CLIENT, DD).
- **Example:** `Halden Timber and Supplies Limited` gives `HALDEN TIMBER & SUPPLIES`. `Client Co Ltd` stays `CLIENT CO LTD`, because dropping every word would leave nothing.
- **Why whole words:** removing the letters "CO" anywhere would damage "CORRAN".
- **Follow-up:** *What does this get wrong?* A trading name that differs from the legal name. No text rule can find that; it needs an alias learned from approved matches.

### `normalise_reference`
- **Does:** removes INV/INVOICE/REF, separators, and leading zeros of the final number.
- **Example:** `INV-0012` and `0012` both give `12`. `MGW-00123` gives `MGW123`.
- **Follow-up:** *Isn't "12" dangerous?* Yes. Two suppliers can both have invoice 12. So a reference is never enough alone: stage 1 also needs the exact amount and the date.

### `extract_reference_tokens`
- **Does:** finds words containing a digit. It also joins a short word and a following number, for numbers such as "FT 5211".
- **Example:** `FT 5211 CORRAN CES4471` gives `FT5211`, `5211` and `CES4471`.
- **Why sets:** the question is "do these share a reference?", which is a set intersection.

`bank_text` joins the text fields of a bank line. `item_references` does the same job for a ledger item.

## 3. `expected.py`: what should the bank show?

### `cis_deduction_pence`, `retention_pence`, `expected_cash_pence`
- **Do:** the sums in section 1. Percentages go through `pct_of`, which rounds half up in integers.
- **Why integers:** `0.1 + 0.2 != 0.3` in floating point. Stage 1 compares amounts with `==`, so one float would silently lose matches.
- **Edge case:** materials above net is bad data. The base becomes 0 and a warning is logged, so one bad bill cannot stop the run (D-006).
- **Follow-up:** *How do you know it is right?* It was written from the tax rules, then compared with the generator's separate calculation on all 155 items of seed 7. Two versions agreeing is stronger than one, but both follow the same written rules. HMRC's rounding rule is still unchecked.

### `expected_amounts`
- **Does:** lists every plausible payment, most likely first, and nothing above what is still owed.
- **Example (section 1):** 800,000 usual cash; 850,000 no retention held; 1,000,000 deduction forgotten; 50,000 retention release.
- **Why the limit:** once the cash is paid, only 50,000 is outstanding, so the list becomes just the release.
- **Follow-up:** *Why not list more options?* Each extra amount is another chance of an accidental match.

## 4. `deterministic.py`: stage 1

### `match_deterministic`
- **Does:** matches when direction, exact amount, date window and reference all agree, **and** the pair is unique on both sides.
- **How:** a dictionary from (direction, amount) to items. Each line is one lookup, so the stage is about O(lines + items). Nested loops would be O(lines x items).
- **Example:** two lines of -800,000 both quote MGW-00123. The invoice has two claims, so neither is matched. One of them may be a duplicate payment, and a person should see that.
- **Measured, seed 7:** 67 of 134 lines, 0 wrong. Of the 6 decoy lines it matched none: they carry no usable reference, and the amount alone is not unique.
- **Follow-up:** *Why require a reference if the amount is exact?* Two bills for the same amount in the same week are common. Stage 2 can still match without a reference if nothing competes.

## 5. `fuzzy.py`: stage 2

### `name_similarity`
- **Does:** for each word of the ledger name, finds the best word in the bank text, then averages. The first word counts double.
- **Word scores:** equal 1.0, cut off 0.95, squeezed ("BLDRS") 0.8, typo at least 80% alike gets its ratio, otherwise 0.
- **Example:** `MERIDIAN GROUNDWO` against Meridian Groundworks: (2 x 1.0 + 1 x 0.95) / 3 = 0.983.
- **Example:** `HALDEN SUPPLIES` against Corran Supplies: (2 x 0 + 1 x 1.0) / 3 = 0.333.
- **Example:** `KBM` for Kestrel Builders Merchants gets 0.85, by the initials rule.
- **Why not a library scorer?** On seed 7, whole-string scorers gave unrelated names about 0.3 on average and up to 0.85, because company names share letters and words. The AUC (chance that a true pair scores above a false one) was 1.000 for this function and 0.917 for the best rapidfuzz scorer. That comparison is flattering: the abbreviation rules were written after reading the generator's name list.
- **Follow-up:** *Where does it fail?* "The Paint Shop": the doubled first word is "THE".

### `reference_similarity`
- **Example, item MGW-00123:** `MGW-00123` 1.0; `00123` (letters lost) 0.9; `MGW-0012` (last digit cut) 0.7; `MGW-00124` 0.
- **Why no edit distance:** 123 and 124 look nearly the same but are different invoices. Similar references are evidence *against*, not for.

### `quotes_another_reference`
- **Does:** true if the text names a different invoice of this supplier. `MGW-00124` against MGW-00123 is true. It costs 4 log-odds points, which prevents an auto-match.
- **Why it exists:** a line quoting an invoice nobody had entered was scoring 0.962 on name and amount.

### `amount_fit`
- **Example, usual cash 800,000:** exact 1.0. 850,000 gives 0.7 (exact, but an unusual amount). 800,001 gives 0.4. 804,000 (0.5% out) gives 0.2. 808,000 (1% out) gives 0. Money in gives 0.
- **Foreign currency:** 3% out on an EUR bill gives 0.7, because the rate moved between invoice and payment. That tolerance applies only when the currency is not GBP, or £950 would match £1,000.

### `date_fit`
- **Does:** 1.0 from issue date to 30 days after due, then a straight line down to 0 at 30 days early or 90 days late.
- **Example, issued 1 May, due 31 May:** 16 April gives 0.5. 30 July (60 days late) gives 0.5. 1 September gives 0.

### `score_pair`
- **Does:** weighted sum, name 0.35, reference 0.25, amount 0.30, date 0.10.
- **Example:** `MERIDIAN GROUNDWO`, -800,000, on time, no reference: 0.35 x 0.983 + 0 + 0.30 + 0.10 = 0.744.
- **Follow-up:** *Is 0.744 a probability?* No. It only ranks candidates. `confidence` makes the probability.

### `candidate_pairs`
- **Does:** *blocking*. It skips pairs with the wrong direction, an impossible amount, or an impossible date with no reference. It scores the rest and measures each one's margin over its best rival.
- **Measured, seed 7, 24 months:** kept 536 of 302,348 pairs and lost 1 of 416 true one-to-one pairs (recall 99.76%). Stress set: lost 1 of 377 (99.73%).
- **Why the margin is taken before the top-5 cut:** a rival that was cut would make the winner look safer than it is.
- **Follow-up:** *Why does blocking recall matter so much?* A true pair lost here can never come back in this stage.

### `one_to_one`
- **Does:** greedy. Take the best score, remove that line and item, repeat.
- **Where greedy loses:** B1-L1 0.90, B1-L2 0.80, B2-L1 0.80. Greedy takes B1-L1 and B2 gets nothing: total 0.90. The best assignment is B1-L2 plus B2-L1: 1.60.
- **Follow-up:** *Why not the Hungarian algorithm (O(n^3))?* Where they differ, the scores are close, so the margin is small and the pair goes to review anyway. That is an argument, not a measurement: the two have not been compared on data.

## 6. `assignment.py`: stage 3

### `search_subsets` and `find_subsets`
- **Problem:** which bills add up to this payment? That is subset-sum, NP-complete as a decision problem.
- **Does:** depth-first search, largest first, with two cuts. Skip an amount bigger than what is still needed. Stop when the largest amounts left cannot reach the target.
- **Example:** target 1,000 from [900, 800, 500, 200]. After 900, 100 is needed and nothing fits. After 800, 200 is needed: found. After 500, at most 200 is left: stop. 4 nodes.
- **Example of ambiguity:** target 50,000 from [10,000, 40,000, 20,000, 30,000] has two answers. Both are returned and a person chooses.
- **Budget:** at most 6 items, 200,000 nodes, 3 solutions. If the budget runs out, `find_subsets` returns nothing and `search_subsets` says so. An answer from an unfinished search cannot be called unique.
- **Measured, 40 open bills, random penny amounts, 20 trials each:** median 1,034 nodes for 2 bills, 16,671 for 4, 29,763 for 6. Worst 70,443. The budget was never hit.
- **Weakness in the same test:** with 4 bills only 5 of 20 answers were unique, and with 6 bills 2 of 20. In whole pounds it is worse. Many bills give many accidental sums, so large batches mostly go to review.
- **Follow-up:** *Why not dynamic programming?* It is O(n x target), and the target is in pence: 40 bills x 1,000,000 is 40 million steps per bank line. *A better exact method?* Meet in the middle: list the sums of each half and look for pairs, about 2^(n/2).

### `_runs_summing_to`
- **Does:** sliding window over bills in date order. Finds consecutive runs of any length in O(n).
- **Example:** target 90,000 in [50,000, 30,000, 60,000, 20,000] gives bills 2 and 3.
- **Why:** a retention release may cover ten bills, and the search stops at six. "Everything up to June" is a run.

### `batch_payment_candidates`
- **Does:** one line, many bills, one supplier at a time. Two readings: all usual cash, or all retentions. Never a mix.
- **Why no mix:** two options per bill turns 2^n subsets into 3^n, and almost any total becomes reachable. The price: a payment covering this month's work plus an old retention is not found.
- **Rule:** retention can only be released on a bill whose cash has been paid. This came from a real error (D-016).

### `partial_payment_candidates`
- **Does:** the same search the other way round: which lines add up to this bill?
- **Example:** bill 100,000 with payments of 40,000 and 60,000: both are matched. With only the 40,000 and a quoted reference, it is offered as a part payment for review.
- **Guard:** if any of the lines quotes a different invoice, `ref_conflict` sends the set to review. Example: payments quoting HT-201 (30,000) and HT-202 (70,000) add up to HT-555 by accident. They were auto-matched at 0.991 until D-022.

### `retention_still_held`
- **Does:** after the £8,000 is matched, puts the bill back with £500 outstanding, so a later release can find it.
- **Balance rule:** it reopens for min(retention, balance - cash). Example without CIS: retention 50,000, cash 950,000. Balance 1,000,000 reopens for 50,000. Balance 970,000 reopens for 20,000, which is less than the retention, so the release goes to review. Balance 950,000 does not reopen.
- **Follow-up:** *Why review and not auto-match the 20,000?* `balance_in_doubt`: either part was released earlier or the balance is wrong, and the data cannot say which.

### `flag_conflicts`
- **Does:** each search only knows its own answer is unique. This checks across searches: if two candidates claim one line or one bill, none of them is unique.

### `allocate_pence`
- **Does:** splits the payment between bills: the retentions if those add up to the line, else the usual cash.

### `capacity_pence`
- **Does:** the most a bill can be paid in total. The review page uses it to refuse an approval; the matching stages do not.
- **Example (section 1):** after 800,000 is matched the limit is 1,000,000 - 150,000 = 850,000, plus 2p. The 50,000 release fits. A second 50,000 does not, although the gross is not reached: the missing 150,000 belongs to HMRC.
- **Why a single payment may reach the gross:** people forget the deduction, and that bank line still belongs to that bill.
- **Follow-up:** *Can the pipeline over-allocate by itself?* It could, on a part-paid bill (D-020). Now `retention_still_held` respects the balance, and `overpaid_items` checks all automatic matches at the end and sends any overpaid bill to review.

## 7. `confidence.py`: how sure, and what to do

### `confidence`
- **Does:** adds points as log-odds, turns the total into a probability with a sigmoid, then multiplies by a rival factor.
- **Example:** the 0.744 pair above. -14 + 6 x 0.983 + 0 + 10 + 4 = 5.9. Sigmoid(5.9) = 0.997. No rival, so 0.997.
- **Same line, two identical bills:** margin 0, so the factor is 0.5 and each gets 0.499. Both look right, but choosing is a coin toss.
- **Conflict:** a line that quotes another invoice loses 4 points, and a damaged reference then counts for nothing. Example: the line quotes HT-1755, which looks like HT-17559 with a digit missing. -14 + 6 + 10 + 4 - 4 = 2, so 0.881 and a person looks. Until D-022 the damaged reference still added 2.1, which gave 0.984 and an automatic match.
- **Why stage 1 gets 0.995, not 1:** zero errors in n cases only shows that the error rate is probably below 3/n (rule of three).
- **Follow-up:** *Where do the points come from?* Set by hand on seed 7. Fitting them would need wrong examples, and there were almost none.

### `decide`
- **Does:** hard rules first. LLM suggestions always go to review. Then thresholds: at least 0.97 and at most £25,000 is auto-matched; at least 0.40 is reviewed; below that, nothing.
- **Follow-up:** *Why a cap as well as a threshold?* The threshold limits how often it is wrong. The cap limits how much one mistake can cost.

### `choose_auto_threshold`
- **Does:** sorts by confidence, moves down, and returns the lowest threshold where precision still meets the target.
- **Example:** 0.99 right, 0.98 right, 0.90 right, 0.90 wrong, 0.60 right. For 99% precision: 0.98. For 80%: 0.60 (4 of 5 right).
- **Why ties move together:** no threshold can separate the two 0.90s.

## 8. `metrics.py`: measuring honestly

- **`precision_recall`:** predicted {a, b, c}, true {a, b, d, e}: precision 2/3, recall 2/4.
- **`compute_metrics`** definitions:
  - Auto-match rate: lines auto-matched / lines that have a true match.
  - Link precision: right auto links / auto links.
  - Line accuracy: lines whose whole set of links is right / lines auto-matched.
- **Example of the difference:** a payment of five bills, four linked correctly and one wrongly. Link precision 4/5 = 80%, line accuracy 0/1 = 0%. The supplier's balance is wrong either way, so line accuracy is what the business feels.
- Time saved is not reported until at least 10 reviews have been timed.

## 9. Exercises

Work on a scratch branch. Replace the function body with `raise NotImplementedError`, write it from memory, run its tests, then compare with the original. The easier half comes first.

| # | Rewrite | Tests (`uv run pytest <file> -k <words>`) |
|---|---|---|
| 1 | `cis_deduction_pence`, `retention_pence`, `expected_cash_pence` | `tests/core/test_core_normalise_expected.py -k "oracle or cis or worked or materials"` |
| 2 | `expected_amounts` | same file, `-k "amounts or plausible or outstanding"` |
| 3 | `normalise_name`, `normalise_reference` | same file, `-k "normalise_name or normalise_reference"` |
| 4 | `match_deterministic` | `tests/core -k "deterministic or stage1"` |
| 5 | `one_to_one` | `tests/core -k "one_to_one or greedy"` |
| 6 | `precision_recall`, `choose_auto_threshold` | `tests/core -k "precision_recall or threshold"` |
| 7 | `amount_fit`, `date_fit` | `tests/core -k "amount_fit or date_fit"` |
| 8 | `find_subsets` (then the pruning) | `tests/core -k "subsets or search or pruning"` |
| 9 | `name_similarity` | `tests/core -k name_similarity` |
| 10 | `confidence`, `decide` | `tests/core -k "confidence or policy or twin"` |

On paper:

1. Redo section 1 with a 30% rate and 3% retention. (Cash: 1,000,000 - 225,000 - 30,000 = 745,000.)
2. Draw the search tree for target 1,000 in [900, 800, 500, 200] and count the nodes.
3. Invent an example where greedy loses, different from the one above.
4. Before running it, predict the auto-match rate for `uv run fernrec eval --seed 400`. Then run it.

Real extensions that would be your own work: compare greedy with Hungarian; meet in the middle; fit the confidence with logistic regression on labelled pilot data.

## 10. Interview questions

Use the synthetic figures only with the word "synthetic".

1. **How does a £10,000 invoice become a bank line?** Section 1, including where the £1,500 and £500 reappear. HMRC is paid by the 22nd.
2. **Why stages and not one model?** Exact rules take the easy half with a clear reason: stage 1 matched 67 of 134 lines on synthetic seed 7 with no errors. Each later stage handles one harder shape and is tested alone. The LLM would only see the leftovers.
3. **Isn't batch matching NP-hard?** The decision problem is NP-complete, but after blocking by supplier and date the instances are small. Pruned search on 40 bills stayed under 72,000 nodes. The real problem is not speed, it is that several answers fit.
4. **How did you choose the threshold?** With a sweep on seed 7. It showed no errors above 0.55 and one candidate between 0.55 and 0.97, so the data could not choose between them. 0.97 is a judgement: it costs almost nothing, and a wrong match costs more than a review. It has to be chosen again on real labels.
5. **Is it calibrated?** Only partly known. On 23 synthetic held-out seeds, candidates near 0.5 were right 50.7% of the time (416), and those at 0.97 or more were right every time (4,968). Between 0.6 and 0.8 there were 3. Brier score 0.019, which is mostly the easy cases.
6. **Is the synthetic data realistic?** Not enough to quote as performance. The generator made both the tuning and the test data. The stress set adds missing bills, twin bills and typos at guessed rates, and the auto-match rate falls from 92.8% to 80.0%. Then the books were damaged in fifteen more ways (`ROBUSTNESS.md`). Bad payments cost automation, not accuracy. Missing bills cost accuracy: 2.1% of auto-matches were wrong with 15% of bills missing, and 5.2% if the supplier's next identical bill was there. It still misses habits nobody thought of.
7. **What if the LLM is wrong?** It cannot auto-match, can only name ids it was shown, and may abstain. It has not been tested with a real model yet.
8. **How did you measure time saved?** Not yet. The plan: time 50 lines by hand, let the page record review seconds, and state the formula.
9. **Precision of what?** Links and lines, section 8.
10. **What does a wrong auto-match cost?** A wrong supplier balance, a wrong CIS return, or a chase email to someone who paid. Hence the cap, the review queue, drafts only, and read-only access.
11. **Why this scorer?** Section 5. rapidfuzz is used per word, for typos only.
12. **What is the domestic reverse charge?** For VAT-registered construction work reported under CIS, the customer accounts for the VAT, unless it has said in writing that it is an end user. The invoice total is then the net, so the expected cash changes.
13. **How is real data kept safe?** Ignored by git, checked by a pre-commit hook, denied to Claude Code, review page on this PC only, aggregates only in reports.
14. **Why not Xero's bank rules?** They suit fixed, recurring payees. This handles CIS cash, retention across bills and measured precision.
15. **Greedy or Hungarian?** Section 5.

**Three to prepare for especially:**

- ***Did you write this?*** Say what is true. For example: "Claude wrote the first version of the core. I then rewrote these functions myself against the tests, and I can go through any of them." Say it only once it is true, and name the functions.
- ***100% precision?*** "On synthetic data, which is the easy case, and not even always there. The first held-out stress run made 4 wrong links in 2,157, which exposed two bad rules. A later one made 2 in 6,067: the bill was missing and two others happened to add up. Then I had the books damaged on purpose, and missing bills pushed errors to 2% to 5%. I would expect more errors on real books, and I would check first that every bill has been entered."
- ***Tell me about a bug.*** Two retained bills were identical, one paid and one not. The release was matched to the unpaid one, because the sum was right. The fix was a fact about the business: you cannot release retention on a bill you have not paid (D-016).
