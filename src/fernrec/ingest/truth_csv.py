"""Ground-truth CSV: synthetic truth, or a hand-labelled set for the pilot. PLUMBING.

Columns: bank_id, ledger_id, scenario, unmatched_reason. One row per true link. A line with
no ledger item has one row with an empty ledger_id and a reason (bank_fee, transfer, ...).
A bank line that is absent has not been labelled. fernrec report refuses to score it.
"""

from __future__ import annotations

import csv
from pathlib import Path

from fernrec.models import BankLine, GroundTruth


def parse_truth_csv(path: Path) -> GroundTruth:
    truth = GroundTruth()
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            bank_id = row["bank_id"].strip()
            ledger_id = (row.get("ledger_id") or "").strip()
            reason = (row.get("unmatched_reason") or "").strip()
            if ledger_id:
                truth.links.add((bank_id, ledger_id))
            elif reason:
                truth.expected_unmatched[bank_id] = reason
            else:
                raise ValueError(f"{path.name} row {n}: needs a ledger_id or an unmatched_reason")
            if row.get("scenario"):
                truth.scenario[bank_id] = row["scenario"].strip()
    both = {b for b, _ in truth.links} & set(truth.expected_unmatched)
    if both:
        raise ValueError(f"labelled both matched and unmatched: {sorted(both)[:5]}")
    return truth


def write_label_sheet(lines: list[BankLine], path: Path) -> int:
    """An empty label sheet: one row per bank line, to fill in by hand. Extra columns are
    ignored when it is read back. It never contains fernrec's own guesses, because a person
    who sees the answer first tends to agree with it. An existing file is never overwritten."""
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["bank_id", "ledger_id", "scenario", "unmatched_reason", "date", "amount", "description"])
        for b in sorted(lines, key=lambda b: (b.date, b.id)):
            pence = abs(b.amount_pence)
            sign = "-" if b.amount_pence < 0 else ""
            out.writerow([b.id, "", "", "", b.date.isoformat(), f"{sign}{pence // 100}.{pence % 100:02d}",
                          b.description])
    return len(lines)
