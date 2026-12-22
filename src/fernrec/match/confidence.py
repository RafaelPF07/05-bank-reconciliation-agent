"""Confidence model and threshold policy. CORE.

Two separate questions:
1. confidence(candidate) -> P(this candidate is correct). A probability, not a score.
   This is a hand-written scorecard: evidence adds up in log-odds, and a sigmoid turns
   the total into a probability. The weights were set on seed 7, not fitted by a solver.
   The reliability diagram (docs/img/) shows where it is honest: of the candidates called
   0.9, about 90% should be right.
2. decide(confidence, candidate, policy) -> AUTO_MATCHED / NEEDS_REVIEW / NO_MATCH.
   This is a business rule, not a model. The cost of a wrong auto-match (money posted to
   the wrong supplier, a chase email to someone who paid) is much higher than the cost of
   one more line in the review queue, so the auto threshold is set for precision.

Pick auto_threshold from a precision target: on a held-out seed, choose the lowest
threshold where auto-match precision >= target_precision. Report the auto-match rate that
threshold gives you. That pair of numbers is the CV bullet.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fernrec.models import Candidate, ProposalStatus, Stage


@dataclass(frozen=True)
class ThresholdPolicy:
    auto_threshold: float = 0.97
    review_threshold: float = 0.40  # below this: NO_MATCH (or send to LLM if enabled)
    max_auto_amount_pence: int = 2_500_000  # above £25,000 always needs a human
    never_auto_stages: tuple[str, ...] = ("llm",)  # LLM proposals are never auto-matched
    target_precision: float = 0.99


# Points in log-odds. +2.2 points takes 50% to 90%; another +2.4 takes 90% to 99%.
FUZZY_BASE = -14.0
FUZZY_POINTS = {"name_sim": 6.0, "ref_sim": 3.0, "amount_fit": 10.0, "date_fit": 4.0}
GROUP_BASE = 2.5
GROUP_POINTS = {"name_sim": 3.0, "date_fit": 0.5, "ref_sim": 0.5}
REF_CONFLICT_POINTS = -4.0
FULL_MARGIN = 0.2  # a lead this big over the best rival counts as decisive
DETERMINISTIC_CONFIDENCE = 0.995
PART_PAYMENT_CONFIDENCE = 0.5
BALANCE_IN_DOUBT_FACTOR = 0.5  # is the balance wrong, or the match? Like a tie, it is a coin toss
LLM_CONFIDENCE_CAP = 0.9  # self-reported, not calibrated


def _sigmoid(log_odds: float) -> float:
    return 1 / (1 + math.exp(-log_odds))


def confidence(candidate: Candidate) -> float:
    """Return P(correct) in [0, 1] for a candidate.

    Two factors: P(this is the right kind of match) from the evidence, times P(it beats its
    rivals). With no close rival the second factor is 1. With an equally good rival it is
    0.5, however good both look, because picking one is a coin toss.

    Deterministic matches get 0.995 and not 1.0: no error was seen on seed 7, but n clean
    results only bound the error rate at about 3/n (the "rule of three").
    """
    f = candidate.features
    if candidate.stage == Stage.DETERMINISTIC:
        return DETERMINISTIC_CONFIDENCE
    if candidate.stage == Stage.HUMAN:
        return 1.0
    if candidate.stage == Stage.LLM:
        return min(max(f.get("llm_confidence", candidate.score), 0.0), LLM_CONFIDENCE_CAP)
    if f.get("part_payment"):
        return PART_PAYMENT_CONFIDENCE

    conflict = REF_CONFLICT_POINTS * f.get("ref_conflict", 0.0)
    if candidate.stage == Stage.ASSIGNMENT:
        points = sum(p * f.get(name, 0.0) for name, p in GROUP_POINTS.items())
        return _sigmoid(GROUP_BASE + points + conflict) * (1.0 if f.get("unique") else 0.5)
    points = sum(p * f.get(name, 0.0) for name, p in FUZZY_POINTS.items())
    if conflict:  # a reference that is exactly another invoice is no evidence for this one
        points -= FUZZY_POINTS["ref_sim"] * f.get("ref_sim", 0.0)
    lead = min(f.get("margin", 1.0) / FULL_MARGIN, 1.0)
    doubt = BALANCE_IN_DOUBT_FACTOR if f.get("balance_in_doubt") else 1.0
    return _sigmoid(FUZZY_BASE + points + conflict) * (0.5 + 0.5 * lead) * doubt


def decide(conf: float, candidate: Candidate, amount_pence: int,
           policy: ThresholdPolicy | None = None) -> ProposalStatus:
    """Apply the policy. Order matters: hard rules (stage, amount cap) before thresholds."""
    policy = policy or ThresholdPolicy()
    if candidate.stage.value in policy.never_auto_stages:
        return ProposalStatus.NEEDS_REVIEW
    if conf < policy.review_threshold:
        return ProposalStatus.NO_MATCH
    if conf >= policy.auto_threshold and amount_pence <= policy.max_auto_amount_pence:
        return ProposalStatus.AUTO_MATCHED
    return ProposalStatus.NEEDS_REVIEW


def choose_auto_threshold(confidences: list[float], correct: list[bool],
                          target_precision: float) -> float:
    """Lowest threshold t such that precision of {conf >= t} >= target_precision.

    Return 1.01 (auto-match nothing) if no threshold achieves the target. One sort and one
    sweep, O(n log n). Equal confidences stand or fall together, because no threshold can
    separate them, so precision is only read at the end of each group of ties.
    """
    ranked = sorted(zip(confidences, correct, strict=True), key=lambda pair: -pair[0])
    best = 1.01
    right = 0
    for n, (conf, ok) in enumerate(ranked, start=1):
        right += ok
        last_of_ties = n == len(ranked) or ranked[n][0] < conf
        if last_of_ties and right / n >= target_precision:
            best = conf
    return best
