# fernrec

A bank reconciliation assistant for a small UK property developer. It matches bank statement lines to invoices, bills and tax liabilities, auto-matches only what it is very sure of, and queues the rest for a person to approve or reject.

It is designed for a UK property development business. It has **not been run on the pilot business's data yet**: every number below comes from a synthetic dataset of a fictional developer. This repository contains no real data.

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

![Review queue on synthetic data](docs/img/review_queue.jpg)

## Results

| Dataset | Lines | Auto-match rate | Precision (links) | Line accuracy | Review queue | Time per month |
|---|---|---|---|---|---|---|
| Synthetic, seeds 201 to 203 | 394 | 92.6% (336/363) | 100% (426/426) | 100% (336/336) | 27 | n/a |
| Synthetic stress set, seeds 201 to 203 | 419 | 78.6% (286/364) | 100% (324/324) | 100% (286/286) | 68 | n/a |
| Synthetic, seeds 300 to 319 | 2,602 | 92.8% (2,207/2,379) | 100% (2,891/2,891) | 100% (2,207/2,207) | 154 | n/a |
| Synthetic stress set, seeds 300 to 319 | 2,875 | 80.0% (1,977/2,470) | 100% (2,245/2,245) | 100% (1,977/1,977) | 479 | n/a |
| Synthetic, seeds 500 to 529, 12 months | 7,744 | 91.8% (6,513/7,091) | 100% (9,125/9,125) | 100% (6,513/6,513) | 517 | n/a |
| Synthetic stress set, seeds 500 to 529, 12 months | 8,230 | 80.8% (5,596/6,927) | 99.97% (6,065/6,067) | 99.98% (5,596/5,597) | 1,201 | n/a |
| Synthetic, seed 11 (seen before the final rules) | 132 | 90.8% (109/120) | 100% (141/141) | 100% (109/109) | 10 | n/a |
| **The pilot business, [quarter]: PENDING, not run** | [ ] | [ ]% | [ ]% | [ ]% | [ ] | [A] h to [B] h |

Each seed is six months of data unless the row says 12 (add `--months 12`). Reproduce a row with, for example:

```powershell
uv run python scripts/evaluate.py table --seeds 201 202 203          # add --hard for the stress set
```

**How to read these numbers**

- Auto-match rate = lines with an auto link / lines with a true match. Fees and transfers have no true match, so they are left out of the rate, but a wrongly matched fee would count against precision. None was.
- Line accuracy = lines whose set of links is exactly right / lines with an auto link.
- The review queue counts proposals. One line can have several.
- **100% here does not mean 100% on real books.** The same generator made the tuning data and the test data, and the rules were written with knowledge of it. The error rates here hold for this generator only and say nothing about shapes it does not produce.
- **The one wrong line** in seeds 500 to 529: a payment whose bill was missing from the ledger, matched to two other bills of that supplier that happened to add up to it. No rule was changed after seeing it.
- **Wrong ledger balances cause wrong matches.** The rows above have no AmountDue in the ledger. In a test with random, often wrong, balances on 5%, 15% and 40% of bills, stress-set link precision fell to 99.6%, 99.1% and 98.0% (seeds 500 to 529; D-020).
- The stress set adds bills missing from the ledger, identical unpaid twin bills, typos and weak references. Its damage rates are guesses.
- **The first held-out run was not clean.** On stress seeds 100 to 119 it made 4 wrong auto-matches in 2,157 links (99.8%). Those showed two bad rules, which were fixed, and the table uses fresh seeds that were named in advance. History: D-013, D-016 and D-017 in `docs/DECISIONS.md`.
- Tuning used seed 7 only.

What goes to review: completions, most stage payments and deposits (over the £25,000 cap, or linked to a completion that is), ties between identical bills, and ambiguous batches. What is not found: batches and releases with a bill missing from the ledger, payments that mix cash and retention, and payments net of a credit note.

Most confidence scores are either about 0.5 (a tie) or above 0.9. Only 3 of 5,452 fall between 0.6 and 0.8, so calibration is untested in the middle: [reliability diagram](docs/img/reliability.png), [score histogram](docs/img/score_histogram.png).

## Quick start (synthetic data, Windows PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
uv run fernrec eval --seed 201
uv run fernrec eval --seed 201 --stress
```

The full loop with the review page:

```powershell
uv run fernrec synth --seed 7 --stress
uv run fernrec ingest --bank data/synthetic/bank.csv --ledger data/synthetic/ledger.csv
uv run fernrec match
uv run fernrec review                                        # http://127.0.0.1:8765, Ctrl+C to stop
uv run fernrec chase --today 2026-12-31 --out data/processed/drafts
uv run fernrec report --truth data/synthetic/truth.csv
```

Checks: `uv run pytest`, `uv run ruff check .`, `uv run mypy`.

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

The problem comes from accounting work at a UK property developer. The scaffold was generated in October 2026. The matching core, the metrics and these results were written by Claude (Claude Code) on 2026-12-22, at Rafael's request (D-005). `docs/STUDY_NOTES.md` is Rafael's guide to re-implementing the core.

## Status

- Done on synthetic data: matching core, metrics, review loop, chase drafts, report.
- Pending: the pilot on the pilot business's data, a real Xero Demo Company connection (the client is tested only against fake responses), and the comparison with the LLM stage switched on. Steps: `docs/PILOT_CHECKLIST.md`.
