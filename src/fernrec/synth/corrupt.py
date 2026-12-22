"""Fifteen kinds of bookkeeping damage, one at a time, for the robustness study. PLUMBING.

The generator and the matcher were written by the same author and share assumptions: every payment
is exact, every reference is damaged in a way the matcher expects, every supplier has a distinctive
first word. Each function here breaks one such assumption on a share (`rate`) of the rows it can
apply to, and keeps the truth set right. None of this was used to choose a rule or a threshold
(docs/DECISIONS.md D-021). Same dataset, kind and rate -> same output.

The truth is always what really happened, not what the damaged books suggest: a payment of a bill
that was keyed wrongly still belongs to that bill.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta

from fernrec.models import BankLine, GroundTruth, LedgerItem, LedgerKind
from fernrec.synth.generator import SynthDataset
from fernrec.synth.vocab import COUNTERPARTIES

# Invented. A supplier's bank account often carries the owner's or a trading name.
_OTHER_PAYEES = ("R HOLLINGDEAN", "MRS A TREVANNOR", "OAKSEY TRADING", "BLUEFINCH GROUP", "T AND J ELVASTON")

# Invented, and harder than vocab.py on purpose: shared first words, a leading "The" or initial.
_NEW_NAMES = (
    "Harrowmere Building Supplies Ltd", "Harrowmere Building Services Ltd", "The Lindle Paint Shop Ltd",
    "J Tolvane Groundworks Ltd", "J Tolvane Electrical Ltd", "Quenby Plastering", "Quenby & Daughters Roofing Ltd",
    "Ferrisby Architects LLP", "Ferrisby Surveyors", "Ashcombe Vale Energy Ltd", "Ashcombe Site Hire",
    "Ceramica Dourado Lda", "Ashcombe Vale Housing Association", "Dellow & Partners Solicitors", "Dellow Law LLP")


@dataclass
class _Books:
    """A dataset taken apart so that a corruption can edit it."""

    bank: dict[str, BankLine]
    ledger: dict[str, LedgerItem]
    links: set[tuple[str, str]]
    unmatched: dict[str, str]
    scenario: dict[str, str]
    rng: random.Random

    def items_of(self, bank_id: str) -> list[str]:
        return sorted(lid for b, lid in self.links if b == bank_id)

    def lines(self, rate: float, *, linked: bool = True) -> list[BankLine]:
        """A random share of the bank lines, by default only those that pay something."""
        paying = {b for b, _ in self.links}
        return [b for b in list(self.bank.values()) if (b.id in paying or not linked) and self.rng.random() < rate]

    def bills(self, rate: float) -> list[LedgerItem]:
        return [i for i in list(self.ledger.values()) if i.kind == LedgerKind.BILL and self.rng.random() < rate]

    def drop_bill(self, item: LedgerItem) -> None:
        payers = [b for b, lid in self.links if lid == item.id]
        del self.ledger[item.id]
        self.links = {(b, lid) for b, lid in self.links if lid != item.id}
        for b in payers:
            if not self.items_of(b):
                self.unmatched[b] = "bill_not_in_ledger"

    def next_bill(self, item: LedgerItem) -> LedgerItem:
        """The same supplier's bill for the same amount four weeks later."""
        shift = timedelta(days=28)
        return replace(item, id=f"N{item.id}", number=_add_to_number(item.number, self.rng.randint(1, 40)),
                       issue_date=item.issue_date + shift, due_date=item.due_date + shift)


def _add_to_number(number: str, n: int) -> str:
    m = re.fullmatch(r"(.*?)(\d+)", number)
    return f"{m[1]}{int(m[2]) + n:0{len(m[2])}d}" if m else f"{number}{n}"


def _swap_digits(text: str, rng: random.Random) -> str:
    """Swap two neighbouring digits that differ, the classic keying error. Unchanged if none do."""
    places = [k for k in range(len(text) - 1) if text[k:k + 2].isdigit() and text[k] != text[k + 1]]
    if not places:
        return text
    k = rng.choice(places)
    return text[:k] + text[k + 1] + text[k] + text[k + 2:]


def _keyed_wrong(pence: int, rng: random.Random) -> int:
    return int(_swap_digits(str(pence), rng))


# ---- what the payer or the bank writes ----------------------------------------------------------
def no_reference(s: _Books, rate: float) -> None:
    for b in s.lines(rate):
        s.bank[b.id] = replace(b, description=" ".join(w for w in b.description.split() if not re.search(r"\d", w)))


def wrong_digits(s: _Books, rate: float) -> None:
    for b in s.lines(rate):
        s.bank[b.id] = replace(b, description=_swap_digits(b.description, s.rng))


def other_payee_name(s: _Books, rate: float) -> None:
    aliases = {c.name: sorted(c.bank_aliases, key=len, reverse=True) for c in COUNTERPARTIES}
    for b in s.lines(rate):
        for alias in aliases.get(s.ledger[s.items_of(b.id)[0]].contact_name, []):
            if b.description.startswith(alias):
                s.bank[b.id] = replace(b, description=s.rng.choice(_OTHER_PAYEES) + b.description[len(alias):])
                break


# ---- how the money moves ------------------------------------------------------------------------
def bank_fee_in_payment(s: _Books, rate: float) -> None:
    """The charge is part of the line: more goes out, or less comes in."""
    for b in s.lines(rate):
        s.bank[b.id] = replace(b, amount_pence=b.amount_pence - s.rng.choice([600, 1_500, 2_500]))


def split_payment(s: _Books, rate: float) -> None:
    """One payment made as two or three unequal ones, in whole pounds apart from the last."""
    for b in s.lines(rate):
        total, n = abs(b.amount_pence), s.rng.choice([2, 2, 3])
        if total < 100_000:
            continue
        cuts = sorted(s.rng.sample(range(total // 1_000, total // 100 - total // 1_000), n - 1))
        parts = [hi - lo for lo, hi in zip([0, *(c * 100 for c in cuts)], [*(c * 100 for c in cuts), total],
                                           strict=True)]
        items = s.items_of(b.id)
        del s.bank[b.id]
        s.links = {(x, lid) for x, lid in s.links if x != b.id}
        tag = s.scenario.pop(b.id)
        for k, pence in enumerate(parts):
            piece = replace(b, id=f"{b.id}.{k}", date=b.date + timedelta(days=k * s.rng.randint(0, 3)),
                            amount_pence=pence if b.amount_pence > 0 else -pence)
            s.bank[piece.id] = piece
            s.scenario[piece.id] = tag
            s.links |= {(piece.id, lid) for lid in items}


def merged_payment(s: _Books, rate: float) -> None:
    """Two payments to one supplier within 14 days made as one. Only the second reference is quoted."""
    by_contact: dict[tuple[str, bool], list[BankLine]] = {}
    for b in s.bank.values():
        if items := s.items_of(b.id):
            by_contact.setdefault((s.ledger[items[0]].contact_name, b.amount_pence > 0), []).append(b)
    for lines in by_contact.values():
        lines.sort(key=lambda b: (b.date, b.id))
        k = 0
        while k + 1 < len(lines):
            a, b = lines[k], lines[k + 1]
            shared = set(s.items_of(a.id)) & set(s.items_of(b.id))
            if (b.date - a.date).days > 14 or shared or s.rng.random() >= rate:
                k += 1
                continue
            s.bank[b.id] = replace(b, amount_pence=a.amount_pence + b.amount_pence)
            s.links = {(b.id if x == a.id else x, lid) for x, lid in s.links}
            del s.bank[a.id], s.scenario[a.id]
            k += 2


def paid_twice(s: _Books, rate: float) -> None:
    """The second payment pays nothing. Half of them do not quote the invoice again."""
    for b in s.lines(rate):
        words = b.description.split()
        if s.rng.random() < 0.5:
            words = [w for w in words if not re.search(r"\d", w)]
        again = replace(b, id=f"{b.id}.R", date=b.date + timedelta(days=s.rng.randint(1, 10)),
                        description=" ".join(words))
        s.bank[again.id] = again
        s.unmatched[again.id] = "duplicate_payment"
        s.scenario[again.id] = "paid_twice"


def very_late(s: _Books, rate: float) -> None:
    for b in s.lines(rate):
        s.bank[b.id] = replace(b, date=b.date + timedelta(days=s.rng.randint(45, 150)))


# ---- what is wrong in the ledger ----------------------------------------------------------------
def wrong_amount_due(s: _Books, rate: float) -> None:
    """Part of the balance written off by a payment posted to the wrong bill, net typed instead of
    gross, two digits swapped, or marked as paid."""
    for i in s.bills(rate):
        gross = i.gross_pence
        due = s.rng.choice([gross * s.rng.randint(10, 90) // 100, i.net_pence, _keyed_wrong(gross, s.rng), 0])
        s.ledger[i.id] = replace(i, amount_due_pence=min(due, gross))


def bill_keyed_twice(s: _Books, rate: float) -> None:
    """Once from the email and once from the post. Half the time the second number has a slip."""
    for i in s.bills(rate):
        number = _swap_digits(i.number, s.rng) if s.rng.random() < 0.5 else i.number
        shift = timedelta(days=s.rng.randint(0, 3))
        s.ledger[f"D{i.id}"] = replace(i, id=f"D{i.id}", number=number, issue_date=i.issue_date + shift,
                                       due_date=i.due_date + shift)


def repeat_bill(s: _Books, rate: float) -> None:
    """The supplier's next bill is for the same amount and is still unpaid."""
    for i in s.bills(rate):
        s.ledger[f"N{i.id}"] = s.next_bill(i)


def missing_bill(s: _Books, rate: float) -> None:
    for i in s.bills(rate):
        s.drop_bill(i)


def missing_but_repeated(s: _Books, rate: float) -> None:
    """Both at once: the paid bill was never entered, and next month's identical one was."""
    for i in s.bills(rate):
        s.ledger[f"N{i.id}"] = s.next_bill(i)
        s.drop_bill(i)


def amount_keyed_wrong(s: _Books, rate: float) -> None:
    """Two digits of the net swapped. VAT follows, as accounting software calculates it."""
    for i in s.bills(rate):
        net = _keyed_wrong(i.net_pence, s.rng)
        vat = i.vat_pence * net // i.net_pence
        due = None if i.amount_due_pence is None else min(i.amount_due_pence, net + vat)
        s.ledger[i.id] = replace(i, net_pence=net, vat_pence=vat, gross_pence=net + vat, amount_due_pence=due,
                                 cis_materials_pence=min(i.cis_materials_pence, net))


def cis_not_recorded(s: _Books, rate: float) -> None:
    """The subcontractor's bill was entered like any other, without its CIS rate."""
    for i in s.bills(rate):
        if i.cis_rate_bp:
            s.ledger[i.id] = replace(i, cis_rate_bp=None, cis_materials_pence=0)


def new_supplier_names(s: _Books, rate: float) -> None:
    """Every supplier renamed. The bank text is cut mechanically from the new name: 18 letters,
    or the first two words, or the first word only."""
    names = {c.name: new for c, new in zip(COUNTERPARTIES, _NEW_NAMES, strict=True)}
    aliases = {c.name: sorted(c.bank_aliases, key=len, reverse=True) for c in COUNTERPARTIES}
    for b in s.lines(1.0):
        old = s.ledger[s.items_of(b.id)[0]].contact_name
        for alias in aliases.get(old, []):
            if b.description.startswith(alias):
                text = names[old].upper()
                words = text.split()
                text = s.rng.choice([text[:18], text[:18], " ".join(words[:2]), words[0]]).strip()
                s.bank[b.id] = replace(b, description=text + b.description[len(alias):])
                break
    s.ledger = {k: replace(i, contact_name=names.get(i.contact_name, i.contact_name)) for k, i in s.ledger.items()}


CORRUPTIONS: dict[str, tuple[str, Callable[[_Books, float], None]]] = {
    "no_reference": ("No reference on the payment", no_reference),
    "wrong_digits": ("Two digits swapped in the reference", wrong_digits),
    "other_payee_name": ("Payee is an unknown trading name", other_payee_name),
    "bank_fee_in_payment": ("Bank fee inside the payment", bank_fee_in_payment),
    "split_payment": ("Payment split in 2 or 3", split_payment),
    "merged_payment": ("Two payments merged", merged_payment),
    "paid_twice": ("Bill paid twice", paid_twice),
    "very_late": ("Paid 45 to 150 days later", very_late),
    "wrong_amount_due": ("Wrong AmountDue", wrong_amount_due),
    "bill_keyed_twice": ("Bill entered twice", bill_keyed_twice),
    "repeat_bill": ("Same-amount bill next month, unpaid", repeat_bill),
    "missing_bill": ("Bill never entered", missing_bill),
    "missing_but_repeated": ("Never entered, but next month's twin was", missing_but_repeated),
    "amount_keyed_wrong": ("Bill amount keyed wrong", amount_keyed_wrong),
    "cis_not_recorded": ("CIS rate not recorded", cis_not_recorded),
}


def corrupt(ds: SynthDataset, kinds: list[str], rate: float) -> SynthDataset:
    """A copy of ds with each kind applied in turn at the given rate. "new_supplier_names" is also
    accepted; it renames everybody, so its rate is ignored and it must come first."""
    rng = random.Random(f"corrupt-{ds.config.seed}-{'+'.join(kinds)}-{rate}")
    s = _Books({b.id: b for b in ds.bank_lines}, {i.id: i for i in ds.ledger_items}, set(ds.truth.links),
               dict(ds.truth.expected_unmatched), dict(ds.truth.scenario), rng)
    for kind in kinds:
        fn = new_supplier_names if kind == "new_supplier_names" else CORRUPTIONS[kind][1]
        fn(s, rate)
    return replace(ds, bank_lines=sorted(s.bank.values(), key=lambda b: (b.date, b.id)),
                   ledger_items=list(s.ledger.values()), truth=GroundTruth(s.links, s.unmatched, s.scenario))
