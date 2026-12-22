# fernrec

A bank reconciliation assistant for a small UK property developer. It matches bank statement lines to invoices, bills and tax liabilities, auto-matches only what it is very sure of, and queues the rest for a person to approve or reject.

Built for a UK property development business. This repository contains no real data. Development and tests run on a seeded synthetic dataset of a fictional developer with known ground truth.

## What it does

1. Reads bank statements (CSV, OFX, QIF) and ledger items (CSV exports, or the Xero API read-only).
2. Stage 1, deterministic: exact amount, date window and reference, unique pairs only.
3. Stage 2, fuzzy: payee name similarity (rapidfuzz), reference similarity, amount fit, date fit.
4. Stage 3, assignment: batch payments and partial payments as a bounded subset-sum search.
5. Stage 4, LLM (optional): Claude proposes a match with a reason for lines nothing else explains. Never auto-matched.
6. A calibrated confidence and a threshold policy decide auto-match or human review.
7. A local web UI shows the exceptions queue. Decisions and review times are stored.
8. Drafts chase emails for overdue sales invoices. It never sends anything.
9. Reports auto-match rate, precision against ground truth or a hand-labelled set, and time saved.

Construction specifics are handled in the expected-amount logic: CIS deductions (20% / 30% / 0% of labour, never on VAT), domestic reverse charge VAT, retentions, stage payments, FX, and the monthly HMRC CIS payment.

## Results

Fill these from real runs. Aggregates only.

| Dataset | Lines | Auto-match rate | Precision (links) | Line accuracy | Review queue | Monthly time |
|---|---|---|---|---|---|---|
| Synthetic seed 11 | [ ] | [ ]% | [ ]% | [ ]% | [ ] | n/a |
| The pilot business, [quarter] | [ ] | [ ]% | [ ]% | [ ]% | [ ] | [A] h to [B] h |

Method notes (dataset, denominators, time-saved assumptions): [ ]

## Run it on synthetic data

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
uv run fernrec synth --seed 7
uv run fernrec ingest --bank data/synthetic/bank.csv --ledger data/synthetic/ledger.csv
uv run fernrec match
uv run fernrec review      # http://127.0.0.1:8765
```

Tests: `uv run pytest`. Lint: `uv run ruff check .`.

## Architecture

```
bank files ─► ingest ─┐
Xero / ledger csv ────┼─► SQLite ─► deterministic ─► fuzzy ─► subset-sum ─► confidence + policy
synthetic (seed) ─────┘                                                    │
                                                  LLM (leftovers, review only)
                                                                           ▼
                                      review UI ─► decisions ─► metrics report, chase drafts
```

## Safety design

- Real data lives in `data/private/`, which is gitignored. A pre-commit hook blocks data files and strings that look like account numbers, IBANs or UTRs.
- Read-only against Xero. Chase emails are drafts only; a test asserts the module has no mail or HTTP imports.
- LLM output is never auto-matched and may only cite ledger ids it was shown.
- The review UI binds to localhost.

## Status

Scaffold with plumbing complete and tested (parsers, synthetic generator, SQLite store, Xero and Anthropic clients, review UI, chase drafts). The matching engine and metrics are being written; see `docs/PLAN.md`.
