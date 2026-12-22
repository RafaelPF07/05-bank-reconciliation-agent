# Plan

Mirrors the milestones in CLAUDE.md section 8. Tick boxes as they finish. Run `/log` at the end of each session.

## M0. Environment (1 h)
- [ ] Install uv if missing; run `setup.ps1`
- [ ] `uv run pytest` shows all plumbing tests passing, core tests xfailed
- [ ] Read CLAUDE.md sections 4 and 5
- [ ] Read `models.py` and `synth/vocab.py`
- [ ] `uv run fernrec synth`; open `data/synthetic/bank.csv` and `truth.csv` in Excel
- [ ] Explain the worked example (section 4) aloud without notes

## M1. Normalisation and expected cash (2-3 h)
- [ ] Write 8 name cases and 6 reference cases on paper from `vocab.py` before coding
- [ ] `normalise_name`
- [ ] `normalise_reference`
- [ ] `extract_reference_tokens`
- [ ] `cis_deduction_pence` (decide and record the materials > net edge case in DECISIONS.md)
- [ ] `retention_pence`
- [ ] `expected_cash_pence`; `test_expected_cash_matches_oracle` passes
- [ ] `expected_amounts`
- [ ] Remove xfail marker from `tests/core/test_core_normalise_expected.py`

## M2. Deterministic stage (3-4 h)
- [ ] Predict: how many bank lines will stage 1 match on seed 7? Write the guess down
- [ ] Index ledger by (direction, amount) for every expected amount
- [ ] Date window filter, reference filter
- [ ] Uniqueness on both sides
- [ ] Zero false matches on seeds 7 and 11
- [ ] Compare the prediction with the result in LOG.md

## M3. Fuzzy scoring and one-to-one (5-6 h)
- [ ] `name_similarity` (try `partial_ratio` and `token_set_ratio`)
- [ ] `reference_similarity`
- [ ] `amount_fit`, `date_fit`
- [ ] `score_pair`
- [ ] Notebook: score histograms for true vs false pairs (Claude writes the plotting)
- [ ] `candidate_pairs` with blocking; blocking recall >= 99%
- [ ] Greedy `one_to_one`
- [ ] Find one case where greedy is suboptimal and add it as a test

## M4. Subset-sum assignment (5 h)
- [ ] `find_subsets` basic DFS
- [ ] Pruning: sort descending, running-sum bound, remaining-sum bound
- [ ] `max_items`, `max_nodes`, `max_solutions`, tolerance
- [ ] `batch_payment_candidates` grouped by contact
- [ ] `partial_payment_candidates`
- [ ] All synthetic batch and retention-release lines recovered
- [ ] Benchmark: 40 open bills, report nodes explored

## M5. Confidence, policy, metrics (5 h)
- [ ] Hand-written `confidence` by stage and features
- [ ] `decide` with hard rules first
- [ ] `choose_auto_threshold`
- [ ] `precision_recall`, `compute_metrics` including per-scenario breakdown
- [ ] Choose threshold on seed 7; report on seed 11 and one more
- [ ] Reliability diagram notebook
- [ ] DECISIONS.md entry for the threshold
- [ ] `test_end_to_end_cv_numbers` passes

## M6. Review loop, LLM, Xero Demo Company (6 h)
- [ ] Run a synthetic run through the review UI; record 20 decisions
- [ ] Turn on the LLM stage (`ANTHROPIC_API_KEY`, `FERNREC_LLM_ENABLED=true`); compare queue size and human agreement
- [ ] Create a Xero developer account and app; connect to the Demo Company
- [ ] Capture one real Demo Company invoice JSON response (fake data) into `tests/fixtures/` and fix the mapping if needed
- [ ] `fernrec chase` on the synthetic run; read the drafts
- [ ] End-to-end synthetic run documented in LOG.md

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
