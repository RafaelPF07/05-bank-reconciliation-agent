"""The robustness study is only as good as its damage: the truth set must stay right."""

from __future__ import annotations

import pytest

from fernrec.models import LedgerKind
from fernrec.synth import SynthConfig, generate
from fernrec.synth.corrupt import CORRUPTIONS, corrupt
from fernrec.synth.stress import generate_hard

EVERY = [[k] for k in (*CORRUPTIONS, "new_supplier_names")] + [list(CORRUPTIONS)]


@pytest.mark.parametrize("kinds", EVERY, ids=lambda k: "+".join(k)[:30])
def test_damage_is_real_repeatable_and_keeps_the_truth_consistent(kinds: list[str]) -> None:
    for ds in (generate(SynthConfig(seed=7)), generate_hard(7)):
        bad = corrupt(ds, kinds, 0.3)
        assert bad == corrupt(ds, kinds, 0.3)
        assert (bad.bank_lines, bad.ledger_items) != (ds.bank_lines, ds.ledger_items)
        bank, ledger = {b.id for b in bad.bank_lines}, {i.id for i in bad.ledger_items}
        assert len(bank) == len(bad.bank_lines) and len(ledger) == len(bad.ledger_items)
        linked = {b for b, _ in bad.truth.links}
        assert linked <= bank and {lid for _, lid in bad.truth.links} <= ledger
        assert linked.isdisjoint(bad.truth.expected_unmatched)
        assert linked | set(bad.truth.expected_unmatched) == bank == set(bad.truth.scenario)
        assert all(i.gross_pence == i.net_pence + i.vat_pence > 0 for i in bad.ledger_items)
        assert all(0 <= i.outstanding_pence <= i.gross_pence for i in bad.ledger_items)


@pytest.mark.parametrize("kind", CORRUPTIONS)
def test_rate_zero_changes_nothing(kind: str) -> None:
    ds = generate(SynthConfig(seed=7))
    assert corrupt(ds, [kind], 0.0) == ds


def test_splits_and_merges_move_no_money() -> None:
    ds = generate(SynthConfig(seed=7))
    for kind in ("split_payment", "merged_payment"):
        bad = corrupt(ds, [kind], 1.0)
        assert sum(b.amount_pence for b in bad.bank_lines) == sum(b.amount_pence for b in ds.bank_lines)
        assert len(bad.bank_lines) != len(ds.bank_lines)


def test_only_the_original_of_a_repeated_bill_is_ever_the_answer() -> None:
    ds = generate(SynthConfig(seed=7))
    bills = sum(i.kind == LedgerKind.BILL for i in ds.ledger_items)
    for kind in ("bill_keyed_twice", "repeat_bill"):
        bad = corrupt(ds, [kind], 1.0)
        assert len(bad.ledger_items) == len(ds.ledger_items) + bills and bad.truth == ds.truth
    gone = corrupt(ds, ["missing_but_repeated"], 1.0)
    assert not {lid for _, lid in gone.truth.links} & {i.id for i in gone.ledger_items if i.kind == LedgerKind.BILL}
