"""Core tests: deterministic, fuzzy and assignment stages, scored against synthetic ground truth."""

from __future__ import annotations

from datetime import date

import pytest

from fernrec.match import assignment, deterministic, fuzzy
from fernrec.models import BankLine
from fernrec.synth import SynthDataset

pytestmark = [pytest.mark.core, pytest.mark.xfail(reason="core: not implemented yet", strict=False)]


def _pairs(cands: list) -> set[tuple[str, str]]:
    return {(b, lid) for c in cands for b in c.bank_ids for lid in c.ledger_ids}


# ---- stage 1 ---------------------------------------------------------------------------
def test_deterministic_is_never_wrong(ds: SynthDataset) -> None:
    res = deterministic.match_deterministic(ds.bank_lines, ds.ledger_items)
    got = _pairs(res.candidates)
    assert got, "stage 1 matched nothing"
    assert got <= ds.truth.links, f"false matches: {sorted(got - ds.truth.links)[:5]}"


def test_deterministic_skips_decoys(ds: SynthDataset) -> None:
    """Decoy pairs share an amount and have generic refs: stage 1 must leave them alone."""
    res = deterministic.match_deterministic(ds.bank_lines, ds.ledger_items)
    decoy_lines = {b for b, s in ds.truth.scenario.items() if s == "decoy"}
    assert not decoy_lines & {b for c in res.candidates for b in c.bank_ids}


def test_deterministic_leftovers_partition(ds: SynthDataset) -> None:
    res = deterministic.match_deterministic(ds.bank_lines, ds.ledger_items)
    used = {b for c in res.candidates for b in c.bank_ids}
    assert used | {b.id for b in res.unmatched_bank} == {b.id for b in ds.bank_lines}
    assert not used & {b.id for b in res.unmatched_bank}


# ---- stage 2 ---------------------------------------------------------------------------
def test_name_similarity_truncated_names() -> None:
    assert fuzzy.name_similarity("MERIDIAN GROUNDWO MGW-00123", "Meridian Groundworks Ltd") > 0.8
    assert fuzzy.name_similarity("MERIDIAN GROUNDWO", "Halden Timber Supplies Ltd") < 0.4


def test_scores_in_unit_interval(ds: SynthDataset) -> None:
    cfg = fuzzy.FuzzyConfig()
    for line in ds.bank_lines[:30]:
        for item in ds.ledger_items[:30]:
            c = fuzzy.score_pair(line, item, cfg)
            assert 0.0 <= c.score <= 1.0
            assert all(0.0 <= v <= 1.0 for v in c.features.values())


def test_wrong_direction_amount_fit_zero(ds: SynthDataset) -> None:
    item = next(i for i in ds.ledger_items if i.direction.value == "out")
    line = BankLine("X", "A", item.due_date, +item.gross_pence, "REFUND")
    assert fuzzy.amount_fit(line.amount_pence, item, fuzzy.FuzzyConfig()) == 0.0


def test_blocking_keeps_true_pairs(ds: SynthDataset) -> None:
    """Blocking recall: of the one-to-one true pairs, how many survive candidate generation."""
    cands = fuzzy.candidate_pairs(ds.bank_lines, ds.ledger_items, fuzzy.FuzzyConfig(top_k=10, min_score=0.0))
    one_to_one = {(b, lid) for b, lid in ds.truth.links
                  if ds.truth.scenario[b] in ("exact", "noisy_ref", "cis", "cis_retention", "direct_debit")}
    kept = one_to_one & _pairs(cands)
    assert len(kept) / len(one_to_one) >= 0.99


def test_one_to_one_uses_each_side_once(ds: SynthDataset) -> None:
    chosen = fuzzy.one_to_one(fuzzy.candidate_pairs(ds.bank_lines, ds.ledger_items, fuzzy.FuzzyConfig()))
    bank = [b for c in chosen for b in c.bank_ids]
    led = [x for c in chosen for x in c.ledger_ids]
    assert len(bank) == len(set(bank)) and len(led) == len(set(led))


# ---- stage 3 ---------------------------------------------------------------------------
def test_find_subsets_basic() -> None:
    assert assignment.find_subsets(600, [100, 200, 300, 1000]) == [(0, 1, 2)]


def test_find_subsets_reports_ambiguity() -> None:
    sols = assignment.find_subsets(500, [100, 400, 200, 300])
    assert len(sols) >= 2  # {100,400} and {200,300}


def test_find_subsets_tolerance() -> None:
    lim = assignment.SubsetSearchLimits(tolerance_pence=2)
    assert assignment.find_subsets(601, [100, 200, 300], lim) == [(0, 1, 2)]


def test_find_subsets_respects_node_budget() -> None:
    lim = assignment.SubsetSearchLimits(max_items=30, max_nodes=1_000)
    amounts = [3 * k + 1 for k in range(40)]
    assert assignment.find_subsets(10**9, amounts, lim) == []  # must return, not hang


def test_find_subsets_respects_max_items() -> None:
    lim = assignment.SubsetSearchLimits(max_items=2)
    assert assignment.find_subsets(600, [100, 200, 300], lim) == []


def test_batch_payments_found(ds: SynthDataset) -> None:
    ledger = ds.ledger_items
    hits = 0
    batch_lines = [b for b in ds.bank_lines if ds.truth.scenario[b.id] == "batch"]
    for line in batch_lines:
        true = {lid for b, lid in ds.truth.links if b == line.id}
        cands = assignment.batch_payment_candidates(line, ledger)
        hits += any(set(c.ledger_ids) == true for c in cands)
    assert hits == len(batch_lines)


def test_partial_payments_found(ds: SynthDataset) -> None:
    by_item: dict[str, set[str]] = {}
    for b, lid in ds.truth.links:
        if ds.truth.scenario[b] == "partial":
            by_item.setdefault(lid, set()).add(b)
    items = {i.id: i for i in ds.ledger_items}
    for lid, bids in by_item.items():
        if len(bids) < 2:
            continue
        cands = assignment.partial_payment_candidates(items[lid], ds.bank_lines)
        assert any(set(c.bank_ids) == bids for c in cands), lid


def test_date_fit_shape(ds: SynthDataset) -> None:
    item = ds.ledger_items[0]
    inside = fuzzy.date_fit(item.due_date, item)
    far = fuzzy.date_fit(date(item.due_date.year + 1, 1, 1), item)
    assert inside == 1.0 and far < 0.2
