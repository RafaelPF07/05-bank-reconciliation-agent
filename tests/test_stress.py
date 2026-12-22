from __future__ import annotations

from fernrec.synth.stress import StressConfig, generate_hard, perturb


def test_stress_set_is_deterministic_and_consistent() -> None:
    ds = generate_hard(7)
    assert ds == generate_hard(7)
    bank, ledger = {b.id for b in ds.bank_lines}, {i.id for i in ds.ledger_items}
    assert all(b in bank and lid in ledger for b, lid in ds.truth.links)
    linked = {b for b, _ in ds.truth.links}
    assert linked.isdisjoint(ds.truth.expected_unmatched)
    assert linked | set(ds.truth.expected_unmatched) == bank
    assert "bill_not_in_ledger" in ds.truth.expected_unmatched.values()


def test_twins_are_never_true_matches() -> None:
    ds = generate_hard(7)
    twins = {i.id for i in ds.ledger_items if i.id[0] in "KM"}
    assert twins and not twins & {lid for _, lid in ds.truth.links}


def test_zero_damage_changes_nothing() -> None:
    ds = generate_hard(7)
    assert perturb(ds, StressConfig(0, 0, 0)) == ds
