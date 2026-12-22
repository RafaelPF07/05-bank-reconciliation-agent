"""Review UI for the exceptions queue. PLUMBING.

Run: uv run fernrec review   (serves http://127.0.0.1:8765, localhost only)

Shows NEEDS_REVIEW proposals, highest confidence first, with the bank line and ledger
items side by side. Approve / reject buttons POST without a body, so no form parsing
dependency is needed. Approving a proposal closes the
others for the same bank line. An approval that would use a bank line twice, or pay a bill
more than it can take, is refused (409) and the proposal stays in the queue. Lines with
no live proposal are listed at the bottom, so nothing is silently left out. Each decision
records how long the page was open for that proposal (sent by the browser as
?seconds=), which feeds the time-saved metric.
Binds to 127.0.0.1 only: this page shows financial data and has no login.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fernrec.match.assignment import capacity_pence
from fernrec.models import Decision, Proposal, ProposalStatus
from fernrec.money import format_pence
from fernrec.store import Store

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["money"] = format_pence


def create_app(store: Store, reviewer: str = "rafael") -> FastAPI:
    app = FastAPI(title="fernrec review")
    deciding = Lock()  # requests run in threads: two quick clicks must not both pass the checks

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

    def _check_free(p: Proposal) -> None:
        """Raise 409 if approving p would count a bank line or a bill's money twice."""
        accepted = [q for q in store.proposals() if q.status in (ProposalStatus.AUTO_MATCHED, ProposalStatus.APPROVED)]
        if {b for q in accepted for b in q.candidate.bank_ids} & set(p.candidate.bank_ids):
            raise HTTPException(409, "a bank line in this proposal is already matched")
        already: Counter[str] = Counter()
        for q in accepted:
            for link in q.links:
                already[link.ledger_id] += link.amount_pence
        adding: Counter[str] = Counter()
        for link in p.links:
            adding[link.ledger_id] += link.amount_pence
        ledger = {i.id: i for i in store.ledger_items()}
        for lid, pence in adding.items():
            if lid not in ledger:
                raise HTTPException(409, f"{lid} is not in the ledger")
            if already[lid] + pence > capacity_pence(ledger[lid], already[lid]):
                raise HTTPException(409, f"{ledger[lid].number} cannot take this payment: {format_pence(already[lid])} "
                                         f"is already matched to it and this would add {format_pence(pence)}")

    def _decide(proposal_id: str, approved: bool, seconds: float | None) -> RedirectResponse:
        with deciding:
            return _decide_locked(proposal_id, approved, seconds)

    def _decide_locked(proposal_id: str, approved: bool, seconds: float | None) -> RedirectResponse:
        p = store.proposal(proposal_id)
        if p is None:
            raise HTTPException(404, "no such proposal")
        if p.status != ProposalStatus.NEEDS_REVIEW:
            raise HTTPException(409, f"proposal is {p.status.value}")
        if approved:
            _check_free(p)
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
