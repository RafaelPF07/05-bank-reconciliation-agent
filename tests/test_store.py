from __future__ import annotations

from collections.abc import Callable

import pytest

from fernrec.models import Candidate, Decision, Link, Proposal, ProposalStatus, Stage
from fernrec.store import Store
from fernrec.synth import SynthDataset


@pytest.fixture
def store(ds: SynthDataset, open_store: Callable[..., Store]) -> Store:
    s = open_store()
    s.upsert_bank_lines(ds.bank_lines)
    s.upsert_ledger_items(ds.ledger_items)
    return s


def _proposal(pid: str, status: ProposalStatus = ProposalStatus.NEEDS_REVIEW) -> Proposal:
    c = Candidate(("B00002",), ("L00001", "L00002"), Stage.ASSIGNMENT, {"name_sim": 0.9}, 0.8, "batch")
    return Proposal(pid, c, 0.82, status, "two bills", [Link("B00002", "L00001", 100), Link("B00002", "L00002", 50)])


def test_roundtrip_bank_and_ledger(store: Store, ds: SynthDataset) -> None:
    assert store.bank_lines() == sorted(ds.bank_lines, key=lambda b: (b.date, b.id))
    assert {i.id: i for i in store.ledger_items()} == {i.id: i for i in ds.ledger_items}


def test_upsert_is_idempotent(store: Store, ds: SynthDataset) -> None:
    store.upsert_bank_lines(ds.bank_lines)
    assert len(store.bank_lines()) == len(ds.bank_lines)


def test_proposal_roundtrip(store: Store) -> None:
    p = _proposal("r1-00000")
    store.save_proposal(p, "r1")
    got = store.proposal("r1-00000")
    assert got is not None
    assert got.candidate.ledger_ids == ("L00001", "L00002")
    assert got.candidate.features == {"name_sim": 0.9}
    assert got.links == p.links
    assert [x.id for x in store.proposals(ProposalStatus.NEEDS_REVIEW)] == ["r1-00000"]


def test_decision_updates_status(store: Store) -> None:
    store.save_proposal(_proposal("r1-00001"), "r1")
    store.record_decision(Decision("r1-00001", True, "rafael", "2026-12-20T10:00:00+00:00", seconds_spent=12.5))
    got = store.proposal("r1-00001")
    assert got is not None and got.status == ProposalStatus.APPROVED
    assert store.decisions()[0].seconds_spent == 12.5


def test_decision_unknown_proposal(store: Store) -> None:
    with pytest.raises(KeyError):
        store.record_decision(Decision("nope", False, "r", "t"))


def test_chase_drafts(store: Store) -> None:
    store.save_chase_draft("L00001", "polite", "Subj", "Body")
    assert store.chase_drafts()[0]["subject"] == "Subj"
