"""Stage 1: deterministic matching. CORE.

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

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta

from fernrec.match.expected import balance_in_doubt, expected_amounts
from fernrec.match.normalise import bank_text, extract_reference_tokens, item_references
from fernrec.models import BankLine, Candidate, Direction, LedgerItem, Stage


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

    Ledger items are indexed by (direction, amount), so each bank line is a dict lookup and
    the whole stage is about O(lines + items), not O(lines x items).
    """
    rules = rules or DeterministicRules()
    pre, post = timedelta(days=rules.pre_days), timedelta(days=rules.post_days)

    index: dict[tuple[Direction, int], list[tuple[LedgerItem, str]]] = defaultdict(list)
    for item in ledger:
        if balance_in_doubt(item):
            continue  # stage 2 offers it to a person
        for label, pence in expected_amounts(item):
            index[item.direction, pence].append((item, label))

    hits: list[tuple[BankLine, LedgerItem, str]] = []
    for line in bank:
        tokens = extract_reference_tokens(bank_text(line))
        for item, label in index.get((line.direction, abs(line.amount_pence)), []):
            in_window = item.issue_date - pre <= line.date <= item.due_date + post
            has_reference = bool(tokens & item_references(item)) or not rules.require_reference
            if in_window and has_reference:
                hits.append((line, item, label))

    # Unique on BOTH sides. One hit for the line is not enough: two lines quoting the same
    # invoice for the same amount (a duplicate payment) is something a person must see.
    per_line = Counter(line.id for line, _, _ in hits)
    per_item = Counter(item.id for _, item, _ in hits)
    candidates = [
        Candidate((line.id,), (item.id,), Stage.DETERMINISTIC, {}, 1.0,
                  f"exact amount ({label.replace('_', ' ')}) and reference {item.number}, date in window, only match")
        for line, item, label in hits if per_line[line.id] == 1 and per_item[item.id] == 1]

    used_bank = {c.bank_ids[0] for c in candidates}
    used_ledger = {c.ledger_ids[0] for c in candidates}
    return StageResult(candidates, [b for b in bank if b.id not in used_bank],
                       [i for i in ledger if i.id not in used_ledger])
