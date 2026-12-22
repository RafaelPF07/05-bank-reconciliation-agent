"""Core tests: confidence policy, metrics, and the end-to-end CV numbers."""

from __future__ import annotations

import pytest

from fernrec.eval.metrics import compute_metrics, precision_recall
from fernrec.match import confidence
from fernrec.match.pipeline import run
from fernrec.models import Candidate, GroundTruth, Link, Proposal, ProposalStatus, Stage
from fernrec.synth import SynthDataset

pytestmark = pytest.mark.core


def _cand(stage: Stage, **features: float) -> Candidate:
    return Candidate(("B1",), ("L1",), stage, dict(features), score=sum(features.values()) / max(len(features), 1))


def test_confidence_in_unit_interval() -> None:
    for st in Stage:
        c = confidence.confidence(_cand(st, name_sim=0.9, ref_sim=1.0, amount_fit=1.0, date_fit=1.0))
        assert 0.0 <= c <= 1.0


def test_confidence_monotone_in_evidence() -> None:
    weak = confidence.confidence(_cand(Stage.FUZZY, name_sim=0.5, ref_sim=0.0, amount_fit=0.8, date_fit=0.5))
    strong = confidence.confidence(_cand(Stage.FUZZY, name_sim=0.95, ref_sim=1.0, amount_fit=1.0, date_fit=1.0))
    assert strong > weak


def test_policy_hard_rules() -> None:
    pol = confidence.ThresholdPolicy()
    llm = _cand(Stage.LLM, llm_confidence=0.99)
    assert confidence.decide(0.99, llm, 100, pol) == ProposalStatus.NEEDS_REVIEW
    det = _cand(Stage.DETERMINISTIC)
    assert confidence.decide(0.999, det, pol.max_auto_amount_pence + 1, pol) == ProposalStatus.NEEDS_REVIEW
    assert confidence.decide(0.999, det, 100, pol) == ProposalStatus.AUTO_MATCHED
    assert confidence.decide(0.1, det, 100, pol) == ProposalStatus.NO_MATCH


def test_choose_auto_threshold() -> None:
    confs = [0.99, 0.95, 0.9, 0.8, 0.7]
    correct = [True, True, True, False, True]
    assert confidence.choose_auto_threshold(confs, correct, 1.0) == 0.9
    assert confidence.choose_auto_threshold(confs, [False] * 5, 0.9) > 1.0


def test_precision_recall_small() -> None:
    p, r = precision_recall({("B1", "L1"), ("B2", "L9")}, {("B1", "L1"), ("B2", "L2"), ("B3", "L3")})
    assert p == 0.5 and r == pytest.approx(1 / 3)
    assert precision_recall(set(), {("B1", "L1")}) == (1.0, 0.0)


def test_compute_metrics_hand_example() -> None:
    truth = GroundTruth(links={("B1", "L1"), ("B2", "L2"), ("B2", "L3")}, expected_unmatched={"B3": "bank_fee"},
                        scenario={"B1": "exact", "B2": "batch", "B3": "fee"})
    props = [
        Proposal("p1", Candidate(("B1",), ("L1",), Stage.DETERMINISTIC), 0.99, ProposalStatus.AUTO_MATCHED,
                 links=[Link("B1", "L1", 1)]),
        Proposal("p2", Candidate(("B2",), ("L2",), Stage.FUZZY), 0.98, ProposalStatus.AUTO_MATCHED,
                 links=[Link("B2", "L2", 1)]),
    ]
    m = compute_metrics(props, truth, [], n_bank_lines=3, manual_seconds_per_line=60)
    assert m.n_matchable_lines == 2
    assert m.auto_precision == 1.0
    assert m.auto_recall == pytest.approx(2 / 3)
    assert m.auto_match_rate == 1.0
    assert m.line_accuracy == 0.5  # B2 is missing L3, so the line is wrong


@pytest.mark.xfail(reason="held-out seed: not run until the threshold is frozen", run=False)
def test_end_to_end_cv_numbers(ds: SynthDataset, ds_holdout: SynthDataset) -> None:
    """The CV bullet: on a held-out seed, auto-match precision >= 99% at >= 60% auto-match rate."""
    for d in (ds, ds_holdout):
        res = run(d.bank_lines, d.ledger_items)
        m = compute_metrics(res.proposals, d.truth, [], len(d.bank_lines))
        assert m.auto_precision >= 0.99, m
        assert m.auto_match_rate >= 0.60, m
