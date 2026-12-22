"""Draft chase emails for overdue sales invoices. PLUMBING.

This module has no code that sends email and must never gain any. Drafts go to the
SQLite store and, optionally, to text files under data/private/drafts/ for a human to
copy into their mail client. Reason: a chase email to a customer who has already paid
(because the matcher missed their payment) damages a real relationship.

Before drafting, an invoice must be (a) a SALES_INVOICE, (b) past due by the stage's
threshold, (c) not linked by any AUTO_MATCHED or APPROVED proposal, and (d) not linked by
any NEEDS_REVIEW proposal (an unreviewed match might be the payment). The amount asked for
leaves out any retention, and an invoice with only retention outstanding is not chased.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from string import Template

from fernrec.match.expected import expected_amounts
from fernrec.models import LedgerItem, LedgerKind, Proposal, ProposalStatus
from fernrec.money import format_pence

TEMPLATE_DIR = Path(__file__).parent / "templates"
STAGES: tuple[tuple[str, int], ...] = (("final", 45), ("firm", 21), ("polite", 7))


@dataclass(frozen=True)
class ChaseDraft:
    ledger_id: str
    stage: str
    subject: str
    body: str


def _template(stage: str) -> Template:
    return Template((TEMPLATE_DIR / f"{stage}.txt").read_text(encoding="utf-8"))


def stage_for(days_overdue: int) -> str | None:
    for name, threshold in STAGES:
        if days_overdue >= threshold:
            return name
    return None


def blocked_ledger_ids(proposals: list[Proposal]) -> set[str]:
    live = {ProposalStatus.AUTO_MATCHED, ProposalStatus.APPROVED, ProposalStatus.NEEDS_REVIEW}
    return {lid for p in proposals if p.status in live for lid in p.candidate.ledger_ids}


def draft_chases(items: list[LedgerItem], proposals: list[Proposal], today: date,
                 sender_name: str = "Accounts team", company: str = "Demo Developer Ltd") -> list[ChaseDraft]:
    blocked = blocked_ledger_ids(proposals)
    out: list[ChaseDraft] = []
    for item in items:
        if item.kind != LedgerKind.SALES_INVOICE or item.id in blocked:
            continue
        # Never ask for retention: the client may hold it until it is released.
        owed = expected_amounts(item)[0] if expected_amounts(item) else ("nothing", 0)
        if owed[0] in ("retention_only", "nothing"):
            continue
        days = (today - item.due_date).days
        stage = stage_for(days)
        if stage is None:
            continue
        text = _template(stage).substitute(
            contact=item.contact_name, number=item.number, amount=format_pence(owed[1]),
            due=item.due_date.strftime("%d %B %Y"), days=days, sender=sender_name, company=company,
            reference=item.reference or item.number)
        subject, _, body = text.partition("\n\n")
        out.append(ChaseDraft(item.id, stage, subject.removeprefix("Subject: ").strip(), body.strip() + "\n"))
    return out


def write_drafts(drafts: list[ChaseDraft], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for d in drafts:
        p = out_dir / f"{d.ledger_id}-{d.stage}.txt"
        p.write_text(f"Subject: {d.subject}\n\n{d.body}", encoding="utf-8")
        paths.append(p)
    return paths
