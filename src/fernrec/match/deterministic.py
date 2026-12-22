"""Stage 1: deterministic matching. CORE (Rafael writes).

Rule: a bank line and a ledger item match when ALL of
  1. direction agrees (money out <-> bill, money in <-> sales invoice)
  2. abs(bank amount) equals one of expected_amounts(item) exactly
  3. bank date is within [issue_date - pre_days, due_date + post_days]
  4. the normalised reference of the item appears in the bank description tokens
and the pair is unique: no other open item satisfies 1-4 for that line, and no other line
satisfies 1-4 for that item. Ambiguous pairs are NOT matched here; they fall to stage 2.

Precision target for this stage: 100% on the synthetic set. If it is ever wrong, the
rule is wrong, not unlucky.
"""

from __future__ import annotations

from dataclasses import dataclass

from fernrec.models import BankLine, Candidate, LedgerItem


@dataclass(frozen=True)
class DeterministicRules:
    pre_days: int = 7  # payments can precede the invoice date (prepayments, proformas)
    post_days: int = 60  # and follow the due date by weeks
    require_reference: bool = True


@dataclass
class StageResult:
    candidates: list[Candidate]
    unmatched_bank: list[BankLine]
    unmatched_ledger: list[LedgerItem]


def match_deterministic(bank: list[BankLine], ledger: list[LedgerItem],
                        rules: DeterministicRules | None = None) -> StageResult:
    """Return one-to-one Candidates (stage=DETERMINISTIC) plus everything left over.

    Hints: index ledger items by (direction, amount) in a dict so the inner loop is a
    lookup, not a scan. Then filter by date and reference. Count matches per line and per
    item to enforce uniqueness. Complexity should be roughly O(n + m), not O(n x m).
    """
    raise NotImplementedError("Rafael: exact amount + date window + reference, unique pairs only")
