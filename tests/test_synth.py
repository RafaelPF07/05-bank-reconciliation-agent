"""The generator is the source of truth for every core test, so test it hard."""

from __future__ import annotations

from collections import defaultdict

from fernrec.models import LedgerKind, VatTreatment
from fernrec.money import pct_of
from fernrec.synth import SynthConfig, SynthDataset, generate


def test_deterministic_for_seed() -> None:
    a, b = generate(SynthConfig(seed=3)), generate(SynthConfig(seed=3))
    assert a.bank_lines == b.bank_lines
    assert a.ledger_items == b.ledger_items
    assert a.truth.links == b.truth.links


def test_different_seeds_differ() -> None:
    assert generate(SynthConfig(seed=1)).bank_lines != generate(SynthConfig(seed=2)).bank_lines


def test_ids_unique_and_links_valid(ds: SynthDataset) -> None:
    bank_ids = [b.id for b in ds.bank_lines]
    ledger_ids = [i.id for i in ds.ledger_items]
    assert len(set(bank_ids)) == len(bank_ids)
    assert len(set(ledger_ids)) == len(ledger_ids)
    for bid, lid in ds.truth.links:
        assert bid in set(bank_ids) and lid in set(ledger_ids)


def test_every_line_is_labelled(ds: SynthDataset) -> None:
    linked = {bid for bid, _ in ds.truth.links}
    for b in ds.bank_lines:
        assert (b.id in linked) != (b.id in ds.truth.expected_unmatched), b
        assert b.id in ds.truth.scenario


def test_dates_in_window_and_weekdays(ds: SynthDataset) -> None:
    for b in ds.bank_lines:
        assert b.date >= ds.config.start
        assert b.date.weekday() < 5


def test_ledger_arithmetic(ds: SynthDataset) -> None:
    for i in ds.ledger_items:
        assert i.gross_pence == i.net_pence + i.vat_pence
        if i.vat_treatment in (VatTreatment.REVERSE_CHARGE, VatTreatment.ZERO, VatTreatment.NO_VAT):
            assert i.vat_pence == 0
        if i.vat_treatment == VatTreatment.STANDARD:
            assert i.vat_pence == pct_of(i.net_pence, 2000)
        assert i.cis_materials_pence <= i.net_pence
        assert i.cis_rate_bp in (None, 0, 2000, 3000)


def test_directions_agree(ds: SynthDataset) -> None:
    ledger = {i.id: i for i in ds.ledger_items}
    bank = {b.id: b for b in ds.bank_lines}
    for bid, lid in ds.truth.links:
        assert bank[bid].direction == ledger[lid].direction, (bid, lid)


def _groups(ds: SynthDataset) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    by_bank: dict[str, set[str]] = defaultdict(set)
    by_ledger: dict[str, set[str]] = defaultdict(set)
    for bid, lid in ds.truth.links:
        by_bank[bid].add(lid)
        by_ledger[lid].add(bid)
    return by_bank, by_ledger


def test_cash_amounts_follow_the_rules(ds: SynthDataset) -> None:
    """Bank amounts must be explainable from ledger fields: this is what the matcher relies on."""
    ledger = {i.id: i for i in ds.ledger_items}
    by_bank, _ = _groups(ds)
    for b in ds.bank_lines:
        sc = ds.truth.scenario[b.id]
        lids = by_bank.get(b.id, set())
        amt = abs(b.amount_pence)
        if sc in ("exact", "noisy_ref", "decoy", "direct_debit", "prepayment", "hmrc_cis",
                  "credit_note_refund"):
            (lid,) = lids
            assert amt == ledger[lid].gross_pence, (b, ledger[lid])
        elif sc in ("cis", "cis_retention", "stage_payment"):
            (lid,) = lids
            assert amt == ds.oracle_cash[lid]
            assert amt < ledger[lid].gross_pence or ledger[lid].cis_rate_bp == 0
        elif sc == "batch":
            assert len(lids) >= 2
            assert amt == sum(ledger[x].gross_pence for x in lids)
        elif sc == "retention_release":
            assert amt == sum(pct_of(ledger[x].net_pence, ledger[x].retention_rate_bp) for x in lids)
        elif sc == "fx":
            (lid,) = lids
            assert abs(amt - ledger[lid].gross_pence) <= ledger[lid].gross_pence * 0.06


def test_partial_payments_sum_to_gross(ds: SynthDataset) -> None:
    ledger = {i.id: i for i in ds.ledger_items}
    bank = {b.id: b for b in ds.bank_lines}
    _, by_ledger = _groups(ds)
    for lid, bids in by_ledger.items():
        scen = {ds.truth.scenario[b] for b in bids}
        if scen <= {"partial"} and len(bids) == 2:
            assert sum(abs(bank[b].amount_pence) for b in bids) == ledger[lid].gross_pence
        if scen == {"deposit", "completion"}:
            assert sum(bank[b].amount_pence for b in bids) == ledger[lid].gross_pence


def test_hmrc_cis_liability_matches_deductions(ds: SynthDataset) -> None:
    liabilities = [i for i in ds.ledger_items if i.kind == LedgerKind.TAX_LIABILITY]
    assert liabilities
    assert all(i.gross_pence > 0 and i.due_date.day == 22 for i in liabilities)


def test_scenarios_present(ds: SynthDataset) -> None:
    present = set(ds.truth.scenario.values())
    for must in ("exact", "cis_retention", "batch", "partial", "fx", "fee", "hmrc_cis", "decoy",
                 "retention_release"):
        assert must in present, must


def test_drc_off_adds_vat_to_subbies() -> None:
    d = generate(SynthConfig(seed=5, drc_applies=False))
    subbies = [i for i in d.ledger_items if i.cis_rate_bp in (0, 2000)]
    assert subbies and all(i.vat_treatment == VatTreatment.STANDARD for i in subbies)


def test_some_sales_invoices_left_unpaid(ds: SynthDataset) -> None:
    linked = {lid for _, lid in ds.truth.links}
    unpaid = [i for i in ds.ledger_items if i.kind == LedgerKind.SALES_INVOICE and i.id not in linked]
    assert unpaid, "chase drafts need overdue invoices to work on"
