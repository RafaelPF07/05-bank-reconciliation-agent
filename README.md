# fernrec

Matches a small UK property developer's bank statement to its invoices and bills. It auto-matches only what it is sure of and queues the rest for a person.

It is built for construction accounts, where the bank rarely shows the invoice total: a £10,000 subcontractor invoice can arrive as an £8,000 payment, after £1,500 of CIS tax and £500 of retention.

**What was found, on synthetic data:**

- On a stress test (20 fictional years of books, about 3,700 matched lines) it auto-matched 79.8% of lines and got none wrong.
- That was too flattering, because the same author wrote the test data and the matcher. So the books were then damaged in fifteen ways, most of them new to it.
- Bad **payments** (no reference, unknown payee, a bank fee inside, late, split) cost automation but almost no accuracy.
- Bills **missing from the ledger** do real harm. With 15% missing, 2.1% of automatic matches were wrong. If the supplier's next identical bill was there instead, 5.2% were.

![Chart: wrong matches and auto-match rate for fifteen kinds of damage](docs/img/robustness.png)

It has **not been run on real books yet**. It is designed for a UK property development business, and that pilot is pending. This repository contains no real data.

## Try it

One command makes fictional books, matches them, prints the results and opens the review page (Windows PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
uv run fernrec demo                    # then http://127.0.0.1:8765, Ctrl+C to stop
```

![Review queue on synthetic data](docs/img/review_queue.jpg)

The same steps one by one, plus chase drafts:

```powershell
uv run fernrec synth --seed 7 --stress
uv run fernrec ingest --bank data/synthetic/bank.csv --ledger data/synthetic/ledger.csv
uv run fernrec match
uv run fernrec review
uv run fernrec chase --today 2026-12-31 --out data/processed/drafts
uv run fernrec report --truth data/synthetic/truth.csv
```

Checks: `uv run pytest`, `uv run ruff check .`, `uv run mypy`.

## What it does

1. Reads bank statements (CSV, OFX, QIF) and ledger items (CSV, or the Xero API read-only).
2. Stage 1, deterministic: exact amount, date window and reference, unique on both sides.
3. Stage 2, fuzzy: payee name, reference, amount and date scores, plus the lead over the best rival.
4. Stage 3, assignment: batches, instalments and retention releases, as a bounded subset-sum search.
5. Stage 4, LLM (optional, off by default): Claude suggests a match for lines nothing else explains. Never auto-matched.
6. A confidence score and a threshold policy choose auto-match, human review or no match.
7. A local web page shows the queue and the lines nothing explains. Decisions and review times are stored.
8. Drafts chase emails for overdue sales invoices. It has no code that sends anything.
9. Reports auto-match rate, precision and per-scenario results against known answers or a hand-labelled set.

The construction rules live in the expected-amount logic: CIS deductions (20%, 30% or 0% of labour, never on VAT or materials), domestic reverse charge VAT, retentions held and released, stage payments, foreign currency and the monthly HMRC CIS payment.

## Results

### Without added damage

| Dataset | Lines | Auto-match rate | Precision (links) | Line accuracy | Review queue | Time per month |
|---|---|---|---|---|---|---|
| Synthetic, seeds 500 to 529, 12 months | 7,744 | 91.8% (6,513/7,091) | 100% (9,125/9,125) | 100% (6,513/6,513) | 494 | n/a |
| Synthetic stress set, seeds 500 to 529, 12 months | 8,230 | 80.8% (5,596/6,927) | 99.97% (6,065/6,067) | 99.98% (5,596/5,597) | 1,182 | n/a |
| **The pilot business, [quarter]: PENDING, not run** | [ ] | [ ]% | [ ]% | [ ]% | [ ] | [A] h to [B] h |

These seeds had been seen before the last two fixes (D-022), which moved only the queue. Smaller runs are in `docs/LOG.md`. Reproduce with `uv run python scripts/evaluate.py table --seeds $(500..529) --months 12`, adding `--hard` for the stress set.

- Auto-match rate = lines with an auto link / lines with a true match. Fees and transfers have no true match, so they are left out of the rate, but a wrongly matched fee counts against precision.
- Line accuracy = lines whose set of links is exactly right / lines with an auto link.
- The stress set adds missing bills (10%), identical unpaid twins, typos and weak references. Its rates are guesses.

### With damaged books

Stress set, seeds 960 to 979, 15% of rows hit. These seeds were named before the run, and nothing was changed after it.

| Damage | Auto-match rate | Wrong / auto-matched lines |
|---|---|---|
| None | 79.8% | 0 / 3,667 |
| No reference on the payment | 78.6% | 0 / 3,611 |
| Payee is an unknown trading name | 73.9% | 0 / 3,395 |
| Bank fee inside the payment | 67.7% | 0 / 3,109 |
| Bill entered twice | 70.7% | 0 / 3,246 |
| Bill paid twice | 71.0% | 19 / 3,281 (0.6%) |
| Wrong AmountDue | 72.2% | 29 / 3,315 (0.9%) |
| Bill amount keyed wrong | 69.6% | 37 / 3,196 (1.2%) |
| Bill never entered | 78.1% | 68 / 3,237 (2.1%) |
| Never entered, but next month's identical bill was | 78.7% | 175 / 3,353 (5.2%) |
| All fifteen kinds at once, 5% each | 56.1% | 92 / 2,512 (3.7%) |
| Every supplier renamed | 69.0% | 0 / 3,170 |

All 100 conditions, intervals and causes: [`docs/ROBUSTNESS.md`](docs/ROBUSTNESS.md).

**What this means**

- The matcher cannot see that a bill is missing. A person has to check that the ledger is complete, for example against supplier statements, before trusting automatic matches.
- The study also found two faults in the matcher. Both are fixed, and the numbers above are for the fixed version on new seeds. The original version's results are kept in the same document (D-022).
- Better protection against wrong balances and missing bills is possible, but it costs automation. That choice is open (D-023).
- None of this measures real books. The damage rates are guesses, and real errors may be ones nobody thought of.

What goes to review: completions, most stage payments and deposits (over the £25,000 cap, or linked to a completion that is), ties between identical bills, and ambiguous batches. What is not found: batches and releases with a bill missing from the ledger, payments that mix cash and retention, and payments net of a credit note.

Most confidence scores are either about 0.5 (a tie) or above 0.9. Only 3 of 5,452 fall between 0.6 and 0.8, so calibration is untested in the middle: [reliability diagram](docs/img/reliability.png), [score histogram](docs/img/score_histogram.png). Tuning used seed 7 only.

## Architecture

```mermaid
flowchart LR
  B[Bank CSV, OFX, QIF] --> I[ingest]
  L[Ledger CSV] --> I
  X[Xero, read-only] --> I
  I --> DB[(SQLite)]
  DB --> S1[1 deterministic]
  S1 --> S2[2 fuzzy + one-to-one]
  S2 --> S3[3 subset-sum: batches, instalments, retention]
  S3 --> P{confidence + policy}
  P -->|sure and under the cap| A[auto-matched]
  P -->|unsure| Q[review page]
  P -->|unexplained| M[4 LLM, optional]
  M --> Q
  P -->|unexplained| U[listed on review page]
  Q --> D[decisions]
  A --> R[metrics report]
  D --> R
  A --> C[chase drafts, never sent]
  D --> C
```

A confident match closes its line and its bill. An unsure one stays open, so a later stage sees it as a rival. A bill paid net of retention stays open for the retention only.

## Safety design

- **Read-only.** It reads bank files and Xero, and writes only to its own SQLite file and draft text files. A person applies approved matches in Xero.
- **A person decides anything unsure.** Ties, ambiguous batches, amounts over £25,000 and every LLM suggestion go to review.
- **No double payment.** The page refuses an approval that uses a bank line twice or pays a bill more than it can take. Automatic matches are held to the same limit, and a release on a bill that owes less than its full retention goes to review (D-020).
- **Nothing is hidden.** Lines without a proposal are listed on the review page.
- **Drafts only.** A test checks that the chase module imports no mail or HTTP library. An invoice with any live match, even an unreviewed one, is not chased.
- **Real data stays out of git.** It belongs in `data/private/`, which is ignored. A pre-commit hook blocks data files and text that looks like account numbers, IBANs or UTRs.
- **The LLM stage is off by default**, sees at most 8 candidates per line, and may only cite ledger ids it was shown.
- **The review page binds to 127.0.0.1** and has no login. Do not expose it.

## Who wrote what

The problem comes from accounting work at a UK property developer. The scaffold was generated in October 2026. The matching core, the metrics, the robustness study and these results were written by Claude (Claude Code) on 2026-12-22, at Rafael's request (D-005). `docs/STUDY_NOTES.md` is Rafael's guide to re-implementing the core.

## Status

- Done on synthetic data: matching core, metrics, review loop, chase drafts, report.
- Pending: the pilot on the pilot business's data, a real Xero Demo Company connection (the client is tested only against fake responses), and the comparison with the LLM stage switched on. Steps: `docs/PILOT_CHECKLIST.md`.
