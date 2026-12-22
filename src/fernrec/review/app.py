"""Review UI for the exceptions queue. PLUMBING.

Run: uv run fernrec review   (serves http://127.0.0.1:8765, localhost only)

Shows NEEDS_REVIEW proposals, highest confidence first, with the bank line and ledger
items side by side. Approve / reject buttons POST without a body, so no form parsing
dependency is needed. Approving a proposal closes the
others for the same bank line. Lines with no live proposal are listed at the bottom, so
nothing is silently left out. Each decision records how long the page was open for that
proposal (sent by the browser as ?seconds=), which feeds the time-saved metric.
Binds to 127.0.0.1 only: this page shows financial data and has no login.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fernrec.models import Decision, ProposalStatus
from fernrec.money import format_pence
from fernrec.store import Store

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["money"] = format_pence


def create_app(store: Store, reviewer: str = "rafael") -> FastAPI:
    app = FastAPI(title="fernrec review")

    @app.get("/", response_class=HTMLResponse)
    def queue(request: Request) -> HTMLResponse:
        bank = {b.id: b for b in store.bank_lines()}
        ledger = {i.id: i for i in store.ledger_items()}
        rows = []
        for p in store.proposals(ProposalStatus.NEEDS_REVIEW):
            allocated: dict[str, int] = {}
            for link in p.links:
                allocated[link.ledger_id] = allocated.get(link.ledger_id, 0) + link.amount_pence
            rows.append({"p": p, "allocated": allocated,
                         "bank": [bank[b] for b in p.candidate.bank_ids if b in bank],
                         "ledger": [ledger[x] for x in p.candidate.ledger_ids if x in ledger]})
        counts = {s.value: len(store.proposals(s)) for s in ProposalStatus}
        live = {ProposalStatus.AUTO_MATCHED, ProposalStatus.NEEDS_REVIEW, ProposalStatus.APPROVED}
        explained = {b for p in store.proposals() if p.status in live for b in p.candidate.bank_ids}
        unexplained = [b for b in bank.values() if b.id not in explained]
        return TEMPLATES.TemplateResponse(request, "queue.html",
                                          {"rows": rows, "counts": counts, "unexplained": unexplained})

    def _decide(proposal_id: str, approved: bool, seconds: float | None) -> RedirectResponse:
        p = store.proposal(proposal_id)
        if p is None:
            raise HTTPException(404, "no such proposal")
        if p.status != ProposalStatus.NEEDS_REVIEW:
            raise HTTPException(409, f"proposal is {p.status.value}")
        if approved:
            taken = {b for q in store.proposals() if q.status in (ProposalStatus.AUTO_MATCHED, ProposalStatus.APPROVED)
                     for b in q.candidate.bank_ids}
            if taken & set(p.candidate.bank_ids):
                raise HTTPException(409, "a bank line in this proposal is already matched")
        store.record_decision(Decision(proposal_id, approved, reviewer,
                                       datetime.now(UTC).isoformat(timespec="seconds"),
                                       seconds_spent=seconds))
        if approved:
            store.retire_alternatives(proposal_id)
        return RedirectResponse("/", status_code=303)

    @app.post("/proposals/{proposal_id}/approve")
    def approve(proposal_id: str, seconds: float | None = None) -> RedirectResponse:
        return _decide(proposal_id, True, seconds)

    @app.post("/proposals/{proposal_id}/reject")
    def reject(proposal_id: str, seconds: float | None = None) -> RedirectResponse:
        return _decide(proposal_id, False, seconds)

    return app
