"""Stage 3: one-to-many and many-to-one matching. CORE (Rafael writes).

Batch payment: one bank line of £4,812.40 pays several bills from the same supplier.
Partial payments: several bank lines together pay one invoice.
Retention release: one bank line pays the retention part of several old bills.

This is a constrained assignment problem whose inner step is SUBSET-SUM: given target T
and amounts a_1..a_n, find a subset summing to T (within a tolerance). Exact subset-sum is
NP-hard (it is NP-complete as a decision problem; the classic dynamic programme is
pseudo-polynomial, O(n*T), and T is in pence, so for T = 1,000,000 that is too slow per
line). So we use BOUNDED search:
  - restrict to items from one contact (or with high name_sim), same direction, in date range
  - cap the subset size (max_items, e.g. 6) and the number of nodes explored (max_nodes)
  - sort amounts descending and prune when the running sum exceeds T + tolerance
  - prune when the remaining amounts cannot reach T
  - return ALL subsets found up to a small limit: two different valid subsets means the
    answer is ambiguous and must go to a human, not be auto-matched
Meet-in-the-middle (split in two halves, sort sums, two-pointer) is a good stretch.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from fernrec.models import BankLine, Candidate, LedgerItem


@dataclass(frozen=True)
class SubsetSearchLimits:
    max_items: int = 6
    max_nodes: int = 200_000
    max_solutions: int = 3  # stop after this many; >1 means ambiguous
    tolerance_pence: int = 0


def find_subsets(target_pence: int, amounts: Sequence[int],
                 limits: SubsetSearchLimits | None = None) -> list[tuple[int, ...]]:
    """Index tuples into `amounts` whose sum is within tolerance of target_pence.

    amounts are positive. Return indices in ascending order inside each tuple, and a
    deterministic order of tuples. Must return [] (not hang) when max_nodes is hit.
    """
    raise NotImplementedError("Rafael: bounded depth-first subset-sum with pruning")


def batch_payment_candidates(line: BankLine, open_items: list[LedgerItem],
                             limits: SubsetSearchLimits | None = None) -> list[Candidate]:
    """One bank line -> several ledger items (stage=ASSIGNMENT).

    Choose which amount to use per item (gross, cash after CIS, retention only) via
    expected_amounts. Group by contact first: a batch nearly always comes from one payee.
    """
    raise NotImplementedError("Rafael: subset-sum over one contact's open items")


def partial_payment_candidates(item: LedgerItem, open_lines: list[BankLine],
                               limits: SubsetSearchLimits | None = None) -> list[Candidate]:
    """Several bank lines -> one ledger item (stage=ASSIGNMENT). Same search, other side."""
    raise NotImplementedError("Rafael: subset-sum over bank lines for one item")
