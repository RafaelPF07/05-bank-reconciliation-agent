# Plan

Mirrors the milestones in CLAUDE.md section 8. Tick boxes as they finish. Run `/log` at the end of each session.

Ticked boxes in M1 to M6 were done by Claude on 2026-12-22 (D-005), on synthetic data only. Boxes that are about Rafael learning, predicting or deciding are left open. Steps for the open items in M6 and M7 are in `docs/PILOT_CHECKLIST.md`.

## M0. Environment (1 h)
- [ ] Install uv if missing; run `setup.ps1`
- [ ] `uv run pytest` shows all plumbing tests passing, core tests xfailed
- [ ] Read CLAUDE.md sections 4 and 5
- [ ] Read `models.py` and `synth/vocab.py`
- [ ] `uv run fernrec synth`; open `data/synthetic/bank.csv` and `truth.csv` in Excel
- [ ] Explain the worked example (section 4) aloud without notes

## M1. Normalisation and expected cash (2-3 h)
- [ ] Write 8 name cases and 6 reference cases on paper from `vocab.py` before coding
- [x] `normalise_name`
- [x] `normalise_reference`
- [x] `extract_reference_tokens`
- [x] `cis_deduction_pence` (decide and record the materials > net edge case in DECISIONS.md)
- [x] `retention_pence`
- [x] `expected_cash_pence`; `test_expected_cash_matches_oracle` passes
- [x] `expected_amounts`
- [x] Remove xfail marker from `tests/core/test_core_normalise_expected.py`

## M2. Deterministic stage (3-4 h)
- [ ] Predict: how many bank lines will stage 1 match on seed 7? Write the guess down
- [x] Index ledger by (direction, amount) for every expected amount
- [x] Date window filter, reference filter
- [x] Uniqueness on both sides
- [x] Zero false matches on seeds 7 and 11
- [ ] Compare the prediction with the result in LOG.md

## M3. Fuzzy scoring and one-to-one (5-6 h)
- [x] `name_similarity` (try `partial_ratio` and `token_set_ratio`)
- [x] `reference_similarity`
- [x] `amount_fit`, `date_fit`
- [x] `score_pair`
- [x] Notebook: score histograms for true vs false pairs (done in `scripts/evaluate.py plots`, not a notebook)
- [x] `candidate_pairs` with blocking; blocking recall >= 99%
- [x] Greedy `one_to_one`
- [x] Find one case where greedy is suboptimal and add it as a test

## M4. Subset-sum assignment (5 h)
- [x] `find_subsets` basic DFS
- [x] Pruning: sort descending, running-sum bound, remaining-sum bound
- [x] `max_items`, `max_nodes`, `max_solutions`, tolerance
- [x] `batch_payment_candidates` grouped by contact
- [x] `partial_payment_candidates`
- [x] All synthetic batch and retention-release lines recovered (clean seed 7; on the stress set many are not, see README)
- [x] Benchmark: 40 open bills, report nodes explored

## M5. Confidence, policy, metrics (5 h)
- [x] Hand-written `confidence` by stage and features
- [x] `decide` with hard rules first
- [x] `choose_auto_threshold`
- [x] `precision_recall`, `compute_metrics` including per-scenario breakdown
- [x] Choose threshold on seed 7; report on seed 11 and one more
- [x] Reliability diagram (`scripts/evaluate.py plots`, not a notebook)
- [x] DECISIONS.md entry for the threshold
- [x] `test_end_to_end_cv_numbers` passes

## M6. Review loop, LLM, Xero Demo Company (6 h)
- [ ] Run a synthetic run through the review UI; record 20 decisions (Claude made 23 test decisions; Rafael still has to do this)
- [ ] Turn on the LLM stage (`ANTHROPIC_API_KEY`, `FERNREC_LLM_ENABLED=true`); compare queue size and human agreement
- [ ] Create a Xero developer account and app; connect to the Demo Company
- [ ] Capture one real Demo Company invoice JSON response (fake data) into `tests/fixtures/` and fix the mapping if needed
- [x] `fernrec chase` on the synthetic run; read the drafts
- [x] End-to-end synthetic run documented in LOG.md

## M7. Real-user pilot at the pilot business (6-8 h)
- [ ] Written permission from the owner (email is enough)
- [ ] Confirm with the accountant: is the pilot business an end user for DRC? CIS rounding rule?
- [ ] Export one quarter of bank lines and ledger to `data/private/`
- [ ] Add a `BankCsvFormat` preset for the pilot business's bank (headers only)
- [ ] Hand-label >= 200 lines; second pass a week later
- [ ] Time a manual reconciliation of 50 lines
- [ ] Run fernrec; review the queue with the person who normally does it
- [ ] Fill the README results table and the CV bullet
- [ ] Delete raw exports once labelled set is built

## Stretch
- [ ] Hungarian vs greedy comparison
- [ ] Meet-in-the-middle subset search
- [ ] Learned, calibrated confidence
- [ ] CIS monthly check against HMRC payment
- [ ] Open Banking pull
