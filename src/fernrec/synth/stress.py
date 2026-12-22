"""Damage a synthetic dataset in ways the plain generator does not. PLUMBING.

The generator's data is clean: every bill is in the ledger, no supplier has two open bills
for the same amount, and payee names are only ever shortened. Real books are not like that.
A matcher can score 100% on the clean set by never being tested, so this module adds:

  missing bills   a paid bill was never entered; the right answer for that line is no match
  twin bills      the same supplier has a second, unpaid bill for the same amount
  typos           one letter of the payee name swapped, dropped or doubled

Weak references are a SynthConfig setting (see HARD_CONFIG), not a perturbation. The truth
set is updated to match. Same inputs and seed -> same output.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import timedelta

from fernrec.models import GroundTruth, LedgerItem, LedgerKind
from fernrec.synth.generator import SynthConfig, SynthDataset, generate


@dataclass(frozen=True)
class StressConfig:
    p_missing_bill: float = 0.10
    p_twin_bill: float = 0.15
    p_name_typo: float = 0.15


def hard_config(seed: int, months: int = 6) -> SynthConfig:
    """Generator settings for the stress set: few usable references, many decoys."""
    return SynthConfig(seed=seed, months=months, p_reference_exact=0.25, p_reference_mangled=0.35, n_decoy_pairs=10)


def _typo(description: str, rng: random.Random) -> str:
    first, _, rest = description.partition(" ")
    if len(first) < 5:
        return description
    k = rng.randrange(1, len(first) - 1)
    kind = rng.choice(["swap", "drop", "double"])
    if kind == "swap":
        first = first[:k] + first[k + 1] + first[k] + first[k + 2:]
    elif kind == "drop":
        first = first[:k] + first[k + 1:]
    else:
        first = first[:k] + first[k] + first[k:]
    return f"{first} {rest}".strip()


def perturb(ds: SynthDataset, cfg: StressConfig | None = None) -> SynthDataset:
    """Return a damaged copy of ds with the truth set brought into line."""
    cfg = cfg or StressConfig()
    rng = random.Random(f"stress-{ds.config.seed}")
    removed: set[str] = set()
    ledger: list[LedgerItem] = []
    for item in ds.ledger_items:
        if item.kind == LedgerKind.BILL and rng.random() < cfg.p_missing_bill:
            removed.add(item.id)
            continue
        ledger.append(item)
        if item.kind == LedgerKind.BILL and rng.random() < cfg.p_twin_bill:
            # Earlier or later, and sorting before or after: neither the date nor the id may
            # give away which twin was paid.
            shift = timedelta(days=rng.choice([-1, 1]) * rng.randint(1, 10))
            ledger.append(replace(item, id=f"{rng.choice('KM')}{item.id}", number=f"{item.number}9",
                                  issue_date=item.issue_date + shift, due_date=item.due_date + shift))

    links = {(b, lid) for b, lid in ds.truth.links if lid not in removed}
    linked = {b for b, _ in links}
    unmatched = dict(ds.truth.expected_unmatched)
    for bank_id, _ in ds.truth.links:
        if bank_id not in linked:
            unmatched[bank_id] = "bill_not_in_ledger"
    bank = [replace(b, description=_typo(b.description, rng)) if rng.random() < cfg.p_name_typo else b
            for b in ds.bank_lines]
    return replace(ds, bank_lines=bank, ledger_items=ledger,
                   truth=GroundTruth(links, unmatched, dict(ds.truth.scenario)))


def generate_hard(seed: int, months: int = 6) -> SynthDataset:
    """The stress set for a seed: weak references, extra decoys, then perturb()."""
    return perturb(generate(hard_config(seed, months)))
