"""Stage 3: one-to-many and many-to-one matching. CORE.

Batch payment: one bank line of £4,812.40 pays several bills from the same supplier.
Partial payments: several bank lines together pay one invoice.
Retention release: one bank line pays the retention part of several old bills.

This is a constrained assignment problem whose inner step is SUBSET-SUM: given target T
and amounts a_1..a_n, find a subset summing to T (within a tolerance). Exact subset-sum is
NP-hard (NP-complete as a decision problem; the classic dynamic programme is
pseudo-polynomial, O(n*T), and T is in pence, so for T = 1,000,000 that is too slow per
line). So we use BOUNDED search:
  - restrict to items from one contact (or with high name_sim), same direction, in date range
  - cap the subset size (max_items, e.g. 6) and the number of nodes explored (max_nodes)
  - sort amounts descending and prune when the running sum exceeds T + tolerance
  - prune when the remaining amounts cannot reach T
  - return ALL subsets found up to a small limit: two different valid subsets means the
    answer is ambiguous and must go to a human, not be auto-matched
A run of consecutive bills of any length ("everything up to June") is tried as well, because a
retention release can cover far more than max_items bills.

Every candidate gets a feature "unique": 1.0 only if the search finished and found nothing else
that explains the same line or uses the same item. Anything less must go to a person.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence, Set
from dataclasses import dataclass, replace
from datetime import date, timedelta

from fernrec.match.expected import (
    balance_in_doubt,
    expected_amounts,
    expected_cash_pence,
    only_retention_left,
    retention_pence,
)
from fernrec.match.fuzzy import (
    NEAR_PENCE,
    FuzzyConfig,
    date_fit,
    name_similarity,
    quotes_another_reference,
    reference_similarity,
)
from fernrec.match.normalise import bank_text, item_references
from fernrec.models import BankLine, Candidate, LedgerItem, LedgerKind, Link, Stage

log = logging.getLogger(__name__)

MIN_NAME_SIM = 0.6  # a group is only searched if the payee name points at its contact
STRONG_REF_SIM = 0.9
PRE_DAYS = 7  # bills are rarely paid before they are issued ...
DEPOSIT_PRE_DAYS = 60  # ... but a house deposit arrives weeks before the sale invoice
POST_DAYS = 60
RETENTION_MAX_DAYS = 3 * 365  # building work plus a 12-month defects period


@dataclass(frozen=True)
class SubsetSearchLimits:
    max_items: int = 6
    max_nodes: int = 200_000
    max_solutions: int = 3  # stop after this many; >1 means ambiguous
    tolerance_pence: int = 0


@dataclass(frozen=True)
class SubsetSearch:
    """Result of one search. budget_hit means more solutions may exist than were found."""

    solutions: list[tuple[int, ...]]
    nodes: int
    budget_hit: bool


def search_subsets(target_pence: int, amounts: Sequence[int],
                   limits: SubsetSearchLimits | None = None) -> SubsetSearch:
    """Depth-first subset-sum that also reports the nodes it used and whether it gave up.

    Amounts are tried largest first. At each node, with `need` still to find:
      - an amount above need + tolerance is skipped (running sum too big)
      - the branch ends if the largest amounts still allowed, at most max_items of them,
        cannot reach need - tolerance (running sum can never be big enough)
    """
    limits = limits or SubsetSearchLimits()
    tol = limits.tolerance_pence
    order = sorted((i for i, a in enumerate(amounts) if a > 0), key=lambda i: (-amounts[i], i))
    values = [amounts[i] for i in order]
    prefix = [0]  # prefix[k] = sum of the k largest, so a block's sum is one subtraction
    for v in values:
        prefix.append(prefix[-1] + v)

    solutions: list[tuple[int, ...]] = []
    nodes = 0
    budget_hit = False

    def visit(start: int, need: int, chosen: tuple[int, ...]) -> None:
        nonlocal nodes, budget_hit
        if nodes >= limits.max_nodes:
            budget_hit = True
            return
        nodes += 1
        if chosen and abs(need) <= tol:
            solutions.append(tuple(sorted(order[k] for k in chosen)))
        slots = limits.max_items - len(chosen)
        for k in range(start, len(values)):
            if budget_hit or len(solutions) >= limits.max_solutions:
                return
            reachable = prefix[min(k + slots, len(values))] - prefix[k]
            if slots <= 0 or reachable < need - tol:
                return  # later k only makes the reachable sum smaller
            if values[k] <= need + tol:
                visit(k + 1, need - values[k], (*chosen, k))

    if target_pence > 0:
        visit(0, target_pence, ())
    return SubsetSearch(sorted(solutions, key=lambda s: (len(s), s)), nodes, budget_hit)


def find_subsets(target_pence: int, amounts: Sequence[int],
                 limits: SubsetSearchLimits | None = None) -> list[tuple[int, ...]]:
    """Index tuples into `amounts` whose sum is within tolerance of target_pence.

    Indices ascend inside each tuple; tuples are ordered by size, then indices. Returns []
    when max_nodes is hit, even if something was found: a solution from an unfinished search
    cannot be called unique. Use search_subsets to tell "none exist" from "gave up".
    """
    result = search_subsets(target_pence, amounts, limits)
    return [] if result.budget_hit else result.solutions


def _runs_summing_to(target_pence: int, amounts: Sequence[int]) -> list[tuple[int, ...]]:
    """Every run of 2+ consecutive amounts that sums to the target, by sliding window, O(n)."""
    runs = []
    start = total = 0
    for end, amount in enumerate(amounts):
        total += amount
        while total > target_pence:
            total -= amounts[start]
            start += 1
        if total == target_pence and end > start:
            runs.append(tuple(range(start, end + 1)))
    return runs


def _group_candidates(line: BankLine, items: list[LedgerItem], amounts: list[int], *,
                      retention: bool, limits: SubsetSearchLimits) -> list[Candidate]:
    """Candidates for one bank line over one contact's items, with one fixed amount per item."""
    target = abs(line.amount_pence)
    search = search_subsets(target, amounts, limits)
    if search.budget_hit:
        log.warning("bank line %s: subset search stopped at %d nodes over %d items",
                    line.id, search.nodes, len(items))
    # Runs first, then subsets, without repeats.
    solutions = list(dict.fromkeys(_runs_summing_to(target, amounts) + search.solutions))
    unique = len(solutions) == 1 and not search.budget_hit
    if retention and unique:
        # A release pays everything up to some date. With 27 bills there are over 300,000 sets
        # of up to six, so a scattered set that hits the total is probably an accident.
        first, last = solutions[0][0], solutions[0][-1]
        unique = last - first + 1 == len(solutions[0])
    if not retention:  # one bill paid in full is stage 2's job, but it still counts as a rival
        solutions = [s for s in solutions if len(s) > 1]
    solutions = solutions[:limits.max_solutions]

    text = bank_text(line)
    known_refs = {ref for i in items for ref in item_references(i)}
    out = []
    for solution in solutions:
        chosen = [items[k] for k in solution]
        name_sim = name_similarity(text, chosen[0].contact_name)
        features = {
            "name_sim": name_sim,
            "amount_fit": 1.0,
            "date_fit": 1.0 if retention else min(date_fit(line.date, i) for i in chosen),
            "unique": float(unique),
            "ref_conflict": float(all(quotes_another_reference(text, i, known_refs) for i in chosen)),
            "retention": float(retention),
        }
        what = "retention on" if retention else "batch of"
        note = "" if unique else "; other combinations are possible, please check"
        out.append(Candidate((line.id,), tuple(i.id for i in chosen), Stage.ASSIGNMENT, features,
                             name_sim * (1.0 if unique else 0.5),
                             f"{what} {len(chosen)} {chosen[0].contact_name} item(s) sums exactly: "
                             f"{', '.join(i.number for i in chosen)}{note}"))
    return out


def _releasable(item: LedgerItem) -> int:
    """The retention that can still be paid: never more than is owed on the item."""
    return min(retention_pence(item), item.outstanding_pence)


def batch_payment_candidates(line: BankLine, open_items: list[LedgerItem],
                             limits: SubsetSearchLimits | None = None) -> list[Candidate]:
    """One bank line -> several ledger items (stage=ASSIGNMENT).

    Two readings are tried per contact, never mixed: every item pays its usual cash amount
    (a merchant's monthly statement), or every item pays only its retention (a release).
    Mixing them would double the choices per item and make almost any total reachable.
    """
    limits = limits or SubsetSearchLimits()
    text = bank_text(line)
    by_contact: dict[str, list[LedgerItem]] = defaultdict(list)
    for item in open_items:
        if item.direction == line.direction and name_similarity(text, item.contact_name) >= MIN_NAME_SIM:
            by_contact[item.contact_name].append(item)

    out: list[Candidate] = []
    for contact in sorted(by_contact):
        items = sorted(by_contact[contact], key=lambda i: (i.issue_date, i.id))
        pre, post = timedelta(days=PRE_DAYS), timedelta(days=POST_DAYS)
        cash_items, cash_amounts = [], []
        for i in items:
            options = expected_amounts(i)
            if options and options[0][0] != "retention_only" and not only_retention_left(i) \
                    and i.issue_date - pre <= line.date <= i.due_date + post:
                cash_items.append(i)
                cash_amounts.append(options[0][1])
        out += _group_candidates(line, cash_items, cash_amounts, retention=False, limits=limits)

        held = [i for i in items if _releasable(i) > 0
                and i.issue_date <= line.date <= i.issue_date + timedelta(days=RETENTION_MAX_DAYS)]
        # Retention is only held on a bill whose cash part has been paid. If the paid bills do
        # not explain the line, the others are tried too (their payment may be in another export
        # or still in the review queue), and so are bills that owe less than their retention, but
        # that answer is never unique.
        settled = [i for i in held if only_retention_left(i) and not balance_in_doubt(i)]
        releases = _group_candidates(line, settled, [_releasable(i) for i in settled],
                                     retention=True, limits=limits)
        if not releases and len(settled) < len(held):
            guesses = _group_candidates(line, held, [_releasable(i) for i in held], retention=True, limits=limits)
            doubtful = {i.id for i in held if balance_in_doubt(i)}
            releases = [replace(c, features={**c.features, "unique": 0.0}, score=c.features["name_sim"] * 0.5,
                                explanation=c.explanation + ("; less than the full retention is owed, please check"
                                                             if doubtful & set(c.ledger_ids) else
                                                             "; includes bills with no payment found yet"))
                        for c in guesses]
        out += releases
    return out


def _instalment_window(item: LedgerItem) -> tuple[date, date]:
    pre = DEPOSIT_PRE_DAYS if item.kind == LedgerKind.SALES_INVOICE else PRE_DAYS
    return item.issue_date - timedelta(days=pre), item.due_date + timedelta(days=POST_DAYS)


def partial_payment_candidates(item: LedgerItem, open_lines: list[BankLine], limits: SubsetSearchLimits | None = None,
                               contact_refs: Set[str] = frozenset()) -> list[Candidate]:
    """Several bank lines -> one ledger item (stage=ASSIGNMENT). Same search, other side.

    If no set of lines adds up, a line that quotes this item's reference but pays less than
    is due is offered alone as a part payment (the other half may be outside the export).
    That is always a question for a person: the amount proves nothing.

    contact_refs are the contact's references in the ledger. Lines that quote another invoice
    may still add up to this one by accident, so one such line is a ref_conflict.
    """
    limits = limits or SubsetSearchLimits()
    options = expected_amounts(item)
    if not options or options[0][0] == "retention_only" or only_retention_left(item):
        return []
    target = options[0][1]
    first, last = _instalment_window(item)
    lines = [b for b in sorted(open_lines, key=lambda b: (b.date, b.id))
             if b.direction == item.direction and first <= b.date <= last and abs(b.amount_pence) < target
             and name_similarity(bank_text(b), item.contact_name) >= MIN_NAME_SIM]
    search = search_subsets(target, [abs(b.amount_pence) for b in lines], limits)
    unique = float(len(search.solutions) == 1 and not search.budget_hit)

    def features(chosen: list[BankLine], **extra: float) -> dict[str, float]:
        texts = [bank_text(b) for b in chosen]
        return {"name_sim": min(name_similarity(t, item.contact_name) for t in texts),
                "ref_sim": min(reference_similarity(t, item) for t in texts), **extra}

    out = []
    for solution in search.solutions:
        chosen = [lines[k] for k in solution]
        conflict = any(quotes_another_reference(bank_text(b), item, contact_refs) for b in chosen)
        f = features(chosen, amount_fit=1.0, unique=unique, ref_conflict=float(conflict))
        note = "" if unique else "; other combinations are possible, please check"
        out.append(Candidate(tuple(b.id for b in chosen), (item.id,), Stage.ASSIGNMENT, f,
                             f["name_sim"] * (1.0 if unique else 0.5),
                             f"{len(chosen)} payments add up to {item.contact_name} {item.number}{note}"))
    if out:
        return out
    return [Candidate((b.id,), (item.id,), Stage.ASSIGNMENT,
                      features([b], amount_fit=0.0, unique=0.0, part_payment=1.0), 0.5,
                      f"quotes {item.contact_name} {item.number} but pays only part of what is due")
            for b in lines if reference_similarity(bank_text(b), item) >= STRONG_REF_SIM]


def retention_still_held(settled: list[Candidate], bank: dict[str, BankLine],
                         ledger: dict[str, LedgerItem]) -> list[LedgerItem]:
    """Copies of one-to-one matched items that are still open for their retention.

    Paying the cash part does not close a bill with retention: the outstanding balance drops
    to the retention, and a later release line pays that. Without this step stage 3 would
    never see those bills, because stage 1 or 2 has already used them.

    A bill reopens for min(retention, balance before the payment - cash), and not at all if
    that is zero or less. If it is less than the retention, balance_in_doubt is true for the
    copy and its release goes to review.
    """
    out = []
    for c in settled:
        item = ledger[c.ledger_ids[0]]
        cash = expected_cash_pence(item)
        held = min(retention_pence(item), item.outstanding_pence - cash)
        if held > 0 and abs(bank[c.bank_ids[0]].amount_pence) == cash:
            out.append(replace(item, amount_due_pence=held))
    return out


def flag_conflicts(candidates: list[Candidate], rivals: Sequence[Candidate] = ()) -> list[Candidate]:
    """Set unique = 0 on stage 3 candidates that compete for the same line or the same money.

    Each candidate was unique in its own search, but the pipeline runs one search per line and
    one per item. Two batches claiming one bill, or one line claimed by both a batch and an
    instalment set, would count the money twice. A bill's cash and its retention are separate
    money, so they do not compete. Part payments never auto-match, so they are ignored.
    `rivals` are unsure stage 2 pairs: they contest what they touch but are not returned.
    """
    claims: dict[tuple[str, str], list[int]] = defaultdict(list)
    for n, c in enumerate([*candidates, *rivals]):
        if c.features.get("part_payment"):
            continue
        basis = "retention" if c.features.get("retention") else "cash"
        for bid in c.bank_ids:
            claims["line", bid].append(n)
        for lid in c.ledger_ids:
            claims[basis, lid].append(n)
    contested = {n for users in claims.values() if len(users) > 1 for n in users}
    return [replace(c, features={**c.features, "unique": 0.0}) if n in contested else c
            for n, c in enumerate(candidates)]


def allocate_pence(line_amount_pence: int, items: Sequence[LedgerItem]) -> list[int]:
    """How much of one bank line goes to each of several items: the retentions if those add up
    to the line, otherwise the usual cash amounts. Items must carry the balance they had when
    the line was matched (the reopened copies for a release)."""
    held = [_releasable(i) for i in items]
    if sum(held) == abs(line_amount_pence):
        return held
    return [expected_amounts(i)[0][1] if expected_amounts(i) else 0 for i in items]


def capacity_pence(item: LedgerItem, already_pence: int = 0) -> int:
    """The most that bank lines may pay towards one item in total. Used to check approvals
    and, through overpaid_items, automatic matches.

    Everything except the CIS deduction, which goes to HMRC: cash plus retention. A single
    payment with nothing before it may reach the full balance, because people do forget the
    deduction. Never more than the outstanding balance, plus two pence for VAT rounding or, on
    a foreign bill, the same exchange-rate tolerance as stage 2.
    """
    most = item.outstanding_pence
    if already_pence > 0:
        most = min(most, expected_cash_pence(item, include_retention=False))
    slack = NEAR_PENCE if item.currency == "GBP" else int(most * FuzzyConfig().fx_tolerance)
    return most + slack


def overpaid_items(payments: Sequence[Sequence[Link]], ledger: dict[str, LedgerItem]) -> set[str]:
    """Ids of items that a set of matches would pay more than they can take, one inner sequence
    of links per match. The stages should never cause this. It is the last guard before money
    is allocated without a person."""
    paid: dict[str, list[int]] = defaultdict(list)
    for links in payments:
        per_item: dict[str, int] = defaultdict(int)
        for link in links:
            per_item[link.ledger_id] += link.amount_pence
        for lid, pence in per_item.items():
            paid[lid].append(pence)
    return {lid for lid, parts in paid.items() if sum(parts) > capacity_pence(ledger[lid], sum(parts[1:]))}
