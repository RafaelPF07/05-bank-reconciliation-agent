"""Evaluation metrics. CORE (Rafael writes the functions; the Metrics dataclass is given).

Definitions (pair level: a "link" is one (bank_id, ledger_id) pair):
  auto links    A = links in proposals with status AUTO_MATCHED
  true links    T = ground-truth links
  precision     |A & T| / |A|           (of what we auto-matched, how much was right)
  recall        |A & T| / |T|           (of all true links, how many we auto-matched)
  auto-match rate (line level) = bank lines with at least one auto link / bank lines that
                  have a true match (exclude expected_unmatched lines from the denominator)
  line accuracy  a bank line is correct only if its auto link SET equals its true link set
                  (a batch payment with 4 of 5 bills right is wrong)
  human agreement = approved / (approved + rejected) for reviewed proposals
  time saved    = auto-matched lines x manual_seconds_per_line
                  - reviewed lines x review_seconds (measured, from Decision.seconds_spent)
State the time-saved assumptions next to the number, every time.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fernrec.models import Decision, GroundTruth, Proposal


@dataclass
class Metrics:
    n_bank_lines: int
    n_matchable_lines: int
    auto_match_rate: float
    auto_precision: float
    auto_recall: float
    line_accuracy: float
    review_queue_size: int
    human_agreement: float | None
    minutes_saved: float | None
    per_scenario: dict[str, dict[str, float]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def precision_recall(predicted: set[tuple[str, str]], truth: set[tuple[str, str]]) -> tuple[float, float]:
    """Return (precision, recall). Define the empty cases explicitly: precision of an empty
    prediction set is 1.0 by convention here (nothing claimed, nothing wrong); say so in the
    report so nobody is fooled by it."""
    raise NotImplementedError("Rafael: set arithmetic on link pairs")


def compute_metrics(proposals: list[Proposal], truth: GroundTruth, decisions: list[Decision],
                    n_bank_lines: int, manual_seconds_per_line: float = 90.0) -> Metrics:
    """Fill a Metrics object. Also break precision/recall down by truth.scenario so you can
    say "batch payments are where we lose recall" with a number."""
    raise NotImplementedError("Rafael: compute every field of Metrics from the definitions above")
