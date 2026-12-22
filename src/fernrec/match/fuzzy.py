"""Stage 2: fuzzy scoring of (bank line, ledger item) pairs. CORE (Rafael writes).

Features (each in 0..1):
  name_sim    payee name similarity (rapidfuzz on normalised names)
  ref_sim     best reference similarity between description tokens and item number/reference
  amount_fit  1.0 if exact match to an expected amount, decaying with relative error
              (FX lines are off by a few percent; CIS lines by exactly the deduction)
  date_fit    1.0 inside [issue, due + 30], decaying outside
Combine into one score. Start with a weighted sum you can explain; later the confidence
model turns that score into a probability.

rapidfuzz scorers return 0..100: divide by 100. token_set_ratio handles reordered and
extra words; partial_ratio handles truncation ("MERIDIAN GROUNDWO"). Try both and look at
the score distributions on true vs false pairs before choosing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from fernrec.models import BankLine, Candidate, LedgerItem


@dataclass(frozen=True)
class FuzzyConfig:
    weights: dict[str, float] = field(default_factory=lambda: {
        "name_sim": 0.35, "ref_sim": 0.25, "amount_fit": 0.30, "date_fit": 0.10})
    fx_tolerance: float = 0.05  # relative amount error allowed for non-GBP items
    top_k: int = 5  # candidates kept per bank line
    min_score: float = 0.4  # below this a pair is not a candidate at all


def name_similarity(bank_text: str, contact_name: str) -> float:
    """0..1 similarity between a bank description and a ledger contact name."""
    raise NotImplementedError("Rafael: normalise both, then rapidfuzz; return 0..1")


def reference_similarity(bank_text: str, item: LedgerItem) -> float:
    """0..1: best match between reference tokens in the bank text and item.number/reference."""
    raise NotImplementedError("Rafael: compare extract_reference_tokens() with the item's refs")


def amount_fit(bank_amount_pence: int, item: LedgerItem, cfg: FuzzyConfig) -> float:
    """0..1: how well abs(bank amount) fits any of expected_amounts(item).

    Must be 0 if the direction is wrong. Think about the shape of the decay: is a 1p
    difference as bad as a £1,000 one? (Relative vs absolute error.)
    """
    raise NotImplementedError("Rafael: compare against expected_amounts, decay with error")


def date_fit(bank_date: date, item: LedgerItem) -> float:
    """0..1: plausibility of paying this item on this date."""
    raise NotImplementedError("Rafael: 1 inside the expected window, decaying outside")


def score_pair(line: BankLine, item: LedgerItem, cfg: FuzzyConfig) -> Candidate:
    """Build a Candidate(stage=FUZZY) with features filled and score = weighted sum."""
    raise NotImplementedError("Rafael: compute the four features and combine")


def candidate_pairs(bank: list[BankLine], ledger: list[LedgerItem], cfg: FuzzyConfig) -> list[Candidate]:
    """Top-k fuzzy candidates per bank line, using blocking to avoid scoring all n x m pairs.

    Blocking idea: only score items with the same direction and whose date window overlaps
    the line, or whose contact name shares a token with the description. Measure how many
    true pairs blocking drops (blocking recall) on the synthetic set; it must be ~100%.
    """
    raise NotImplementedError("Rafael: blocking + score_pair + keep top_k per line")


def one_to_one(candidates: list[Candidate]) -> list[Candidate]:
    """Pick a set of candidates where each bank line and each ledger item is used once.

    Start greedy (highest score first, skip conflicts) and explain why greedy can be
    suboptimal. Stretch: optimal assignment with the Hungarian algorithm
    (scipy.optimize.linear_sum_assignment) and compare on the synthetic set.
    """
    raise NotImplementedError("Rafael: greedy assignment without reusing lines or items")
