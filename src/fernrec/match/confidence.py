"""Confidence model and threshold policy. CORE (Rafael writes).

Two separate questions:
1. confidence(candidate) -> P(this candidate is correct). A probability, not a score.
   Start with a hand-written mapping from stage + features. Then fit it: logistic
   regression on features, or isotonic regression on the raw score, trained on labelled
   synthetic pairs and checked on a different seed. Plot a reliability diagram: of the
   candidates you call 0.9, about 90% should be right.
2. decide(confidence, candidate, policy) -> AUTO_MATCHED / NEEDS_REVIEW / NO_MATCH.
   This is a business rule, not a model. The cost of a wrong auto-match (money posted to
   the wrong supplier, a chase email to someone who paid) is much higher than the cost of
   one more line in the review queue, so the auto threshold is set for precision.

Pick auto_threshold from a precision target: on a held-out seed, choose the lowest
threshold where auto-match precision >= target_precision. Report the auto-match rate that
threshold gives you. That pair of numbers is the CV bullet.
"""

from __future__ import annotations

from dataclasses import dataclass

from fernrec.models import Candidate, ProposalStatus


@dataclass(frozen=True)
class ThresholdPolicy:
    auto_threshold: float = 0.97
    review_threshold: float = 0.40  # below this: NO_MATCH (or send to LLM if enabled)
    max_auto_amount_pence: int = 2_500_000  # above £25,000 always needs a human
    never_auto_stages: tuple[str, ...] = ("llm",)  # LLM proposals are never auto-matched
    target_precision: float = 0.99


def confidence(candidate: Candidate) -> float:
    """Return P(correct) in [0, 1] for a candidate. Deterministic-stage candidates may be
    close to 1.0 but should not be exactly 1.0 unless you can prove it."""
    raise NotImplementedError("Rafael: map stage + features to a calibrated probability")


def decide(conf: float, candidate: Candidate, amount_pence: int,
           policy: ThresholdPolicy | None = None) -> ProposalStatus:
    """Apply the policy. Order matters: hard rules (stage, amount cap) before thresholds."""
    raise NotImplementedError("Rafael: hard rules first, then thresholds")


def choose_auto_threshold(confidences: list[float], correct: list[bool],
                          target_precision: float) -> float:
    """Lowest threshold t such that precision of {conf >= t} >= target_precision.

    Return 1.01 (auto-match nothing) if no threshold achieves the target. Sort once, sweep
    once: O(n log n).
    """
    raise NotImplementedError("Rafael: sweep thresholds on a labelled set")
