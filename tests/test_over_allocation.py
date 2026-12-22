"""No bill may be given more money than it can take, by a person or by the pipeline."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date

import pytest
from fastapi.testclient import TestClient

from fernrec.match.pipeline import run
from fernrec.models import BankLine, Candidate, LedgerItem, LedgerKind, Link, Proposal, ProposalStatus, Stage
from fernrec.review.app import create_app
from fernrec.store import Store
from fernrec.synth import SynthConfig, SynthDataset, generate
from fernrec.synth.stress import generate_hard

AUTO, REVIEW, APPROVED = ProposalStatus.AUTO_MATCHED, ProposalStatus.NEEDS_REVIEW, ProposalStatus.APPROVED


def bill(id_: str = "L1", net: int = 1_000_000, vat: int = 0, cis_bp: int | None = None, materials: int = 0,
         retention_bp: int = 0, due: int | None = None, currency: str = "GBP") -> LedgerItem:
    return LedgerItem(id_, LedgerKind.BILL, "Harrow Timber Supplies Ltd", "HT-00123", date(2026, 5, 1),
                      date(2026, 5, 31), net, vat, net + vat, cis_rate_bp=cis_bp, cis_materials_pence=materials,
                      retention_rate_bp=retention_bp, amount_due_pence=due, currency=currency,
                      foreign_gross_minor=None if currency == "GBP" else net)


class Desk:
    """A store and its review page. Each proposal pays given amounts to given bills."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.client = TestClient(create_app(store), follow_redirects=False)
        self.n = 0

    def propose(self, *allocations: tuple[str, int], status: ProposalStatus = REVIEW, lines: int = 1) -> str:
        """One bank line paying each allocation, or `lines` bank lines each paying all of them."""
        self.n += 1
        links = [Link(f"B{self.n}-{k}", item, pence) for k in range(lines) for item, pence in allocations]
        c = Candidate(tuple(f"B{self.n}-{k}" for k in range(lines)), tuple(i for i, _ in allocations), Stage.FUZZY)
        self.store.save_proposal(Proposal(f"p{self.n}", c, 0.5, status, links=links), "r")
        return f"p{self.n}"

    def approve(self, *allocations: tuple[str, int], lines: int = 1) -> int:
        return self.client.post(f"/proposals/{self.propose(*allocations, lines=lines)}/approve").status_code


@pytest.fixture
def desk(open_store: Callable[..., Store]) -> Desk:
    return Desk(open_store())


# ---- must be refused ------------------------------------------------------------------------

def test_two_full_payments_of_one_bill(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill()])
    assert desk.approve(("L1", 1_000_000)) == 303
    second = desk.propose(("L1", 1_000_000))
    r = desk.client.post(f"/proposals/{second}/approve")
    assert r.status_code == 409 and "HT-00123" in r.json()["detail"] and "£10,000.00" in r.json()["detail"]
    kept = desk.store.proposal(second)
    assert kept is not None and kept.status == REVIEW  # still there to be rejected
    assert len(desk.store.decisions()) == 1
    assert desk.client.post(f"/proposals/{second}/reject").status_code == 303


def test_auto_matched_payment_counts_too(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill()])
    desk.propose(("L1", 1_000_000), status=AUTO)
    assert desk.approve(("L1", 1_000_000)) == 409


def test_undecided_and_rejected_proposals_do_not_count(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill()])
    desk.propose(("L1", 1_000_000))
    desk.propose(("L1", 1_000_000), status=ProposalStatus.REJECTED)
    desk.propose(("L1", 1_000_000), status=ProposalStatus.NO_MATCH)
    assert desk.approve(("L1", 1_000_000)) == 303


def test_batch_with_one_paid_bill_is_refused_whole(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill("L1"), bill("L2")])
    assert desk.approve(("L1", 1_000_000)) == 303
    assert desk.approve(("L1", 1_000_000), ("L2", 1_000_000)) == 409
    assert desk.approve(("L2", 1_000_000)) == 303  # nothing was half recorded


def test_single_payment_above_the_bill(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill(), bill("L2", due=300_000)])
    assert desk.approve(("L1", 1_000_500)) == 409
    assert desk.approve(("L2", 300_500)) == 409  # part-paid before: only the balance is open


def test_bill_that_is_not_in_the_ledger(desk: Desk) -> None:
    assert desk.approve(("L9", 1)) == 409


# ---- must stay possible ---------------------------------------------------------------------

def test_instalments_up_to_the_bill(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill()])
    assert [desk.approve(("L1", p)) for p in (400_000, 350_000, 250_000)] == [303, 303, 303]
    assert desk.approve(("L1", 100)) == 409


def test_instalments_in_one_proposal(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill(), bill("L2")])
    assert desk.approve(("L1", 500_000), lines=2) == 303
    assert desk.approve(("L2", 500_100), lines=2) == 409  # both links count


def test_cash_then_retention_release(desk: Desk) -> None:
    """The worked example: 800,000 cash, later 50,000 retention. HMRC gets the other 150,000."""
    desk.store.upsert_ledger_items([bill(cis_bp=2000, materials=250_000, retention_bp=500)])
    assert desk.approve(("L1", 800_000)) == 303
    assert desk.approve(("L1", 50_000)) == 303
    assert desk.approve(("L1", 50_000)) == 409  # a second release: the gross is not reached, the cash is


def test_release_after_an_automatic_cash_match(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill(cis_bp=2000, materials=250_000, retention_bp=500)])
    desk.propose(("L1", 800_000), status=AUTO)
    assert desk.approve(("L1", 800_000)) == 409
    assert desk.approve(("L1", 50_000)) == 303


def test_cis_net_payment_with_vat(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill(vat=200_000, cis_bp=2000, materials=250_000)])
    assert desk.approve(("L1", 1_050_000)) == 303
    assert desk.approve(("L1", 150_000)) == 409  # the deduction goes to HMRC, not to the supplier


def test_deduction_forgotten(desk: Desk) -> None:
    """Paying a CIS bill in full is a mistake people make. The bank line is still that bill's."""
    desk.store.upsert_ledger_items([bill(cis_bp=2000, materials=250_000, retention_bp=500)])
    assert desk.approve(("L1", 1_000_000)) == 303
    assert desk.approve(("L1", 50_000)) == 409


def test_foreign_bill_may_cost_more_in_pounds(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill("L1", currency="EUR"), bill("L2", currency="EUR")])
    assert desk.approve(("L1", 1_050_000)) == 303  # 5% exchange-rate movement
    assert desk.approve(("L1", 1_000_000)) == 409
    assert desk.approve(("L2", 1_050_100)) == 409


def test_penny_rounding(desk: Desk) -> None:
    desk.store.upsert_ledger_items([bill("L1"), bill("L2")])
    assert desk.approve(("L1", 1_000_002)) == 303
    assert desk.approve(("L2", 1_000_003)) == 409


# ---- the pipeline's own matches -------------------------------------------------------------

def _assert_nothing_over_allocated(proposals: list[Proposal], bank: list[BankLine], ledger: list[LedgerItem]) -> None:
    """Written from the domain rules, not with the function under test."""
    paid: dict[str, list[int]] = defaultdict(list)
    used: dict[str, int] = defaultdict(int)
    for p in proposals:
        if p.status in (AUTO, APPROVED):
            per_bill: dict[str, int] = defaultdict(int)
            for link in p.links:
                per_bill[link.ledger_id] += link.amount_pence
                used[link.bank_id] += link.amount_pence
            for lid, pence in per_bill.items():
                paid[lid].append(pence)
    items = {i.id: i for i in ledger}
    for lid, payments in paid.items():
        i = items[lid]
        after_cis = i.gross_pence - round((i.net_pence - i.cis_materials_pence) * (i.cis_rate_bp or 0) / 10_000)
        most = min(i.outstanding_pence, i.gross_pence if len(payments) == 1 else after_cis + 1)  # +1: float rounding
        slack = 2 if i.currency == "GBP" else most * 0.05
        assert sum(payments) <= most + slack, (lid, payments, most)
    amounts = {b.id: abs(b.amount_pence) for b in bank}
    assert all(used[b] == amounts[b] for b in used), "a bank line is used twice or only in part"


def _datasets() -> list[SynthDataset]:
    return [generate(SynthConfig(seed=s, months=12)) for s in (7, 11, 201, 301)] + \
           [generate_hard(s, 12) for s in (7, 11, 201, 301, 302, 303)]


def test_pipeline_and_a_careless_reviewer_never_over_allocate(open_store: Callable[..., Store]) -> None:
    refused = 0
    for data in _datasets():
        result = run(data.bank_lines, data.ledger_items)
        _assert_nothing_over_allocated(result.proposals, data.bank_lines, data.ledger_items)
        store = open_store()
        store.upsert_bank_lines(data.bank_lines)
        store.upsert_ledger_items(data.ledger_items)
        for p in result.proposals:
            store.save_proposal(p, "r")
        client = TestClient(create_app(store), follow_redirects=False)
        for p in store.proposals(REVIEW):  # approve everything the page allows
            refused += client.post(f"/proposals/{p.id}/approve").status_code == 409
        _assert_nothing_over_allocated(store.proposals(), data.bank_lines, data.ledger_items)
    assert refused > 0  # otherwise the reviewer half of this test proves nothing


@pytest.mark.xfail(strict=True, reason="known gap, D-020: reopening for retention ignores a lower AmountDue")
def test_pipeline_respects_a_part_paid_balance() -> None:
    """9,500.00 is owed, but 9,500.00 cash and a 500.00 release are both auto-matched."""
    items = [bill(retention_bp=500, due=950_000)]
    lines = [BankLine("B1", "A", date(2026, 5, 20), -950_000, "HARROW TIMBER HT-00123"),
             BankLine("B2", "A", date(2026, 9, 20), -50_000, "HARROW TIMBER RETENTION")]
    _assert_nothing_over_allocated(run(lines, items).proposals, lines, items)
