from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

import fernrec.chase.drafts as drafts_mod
from fernrec.chase.drafts import draft_chases, stage_for, write_drafts
from fernrec.eval.metrics import Metrics
from fernrec.models import Candidate, LedgerKind, Link, Proposal, ProposalStatus, Stage
from fernrec.report import render_markdown
from fernrec.review.app import create_app
from fernrec.store import Store
from fernrec.synth import SynthDataset


def _add_proposal(s: Store, ds: SynthDataset) -> Proposal:
    s.upsert_bank_lines(ds.bank_lines)
    s.upsert_ledger_items(ds.ledger_items)
    bid, lid = sorted(ds.truth.links)[0]
    p = Proposal("r-00000", Candidate((bid,), (lid,), Stage.FUZZY, {}, 0.6, "close"), 0.6,
                 ProposalStatus.NEEDS_REVIEW, "names match, amount within 1p", [Link(bid, lid, 1)])
    s.save_proposal(p, "r")
    return p


def test_review_queue_approve_flow(ds: SynthDataset, open_store: Callable[..., Store]) -> None:
    store = open_store()
    p = _add_proposal(store, ds)
    c = TestClient(create_app(store))
    page = c.get("/")
    assert page.status_code == 200 and p.id in page.text and "names match" in page.text
    r = c.post(f"/proposals/{p.id}/approve?seconds=4.5", follow_redirects=False)
    assert r.status_code == 303
    got = store.proposal(p.id)
    assert got is not None and got.status == ProposalStatus.APPROVED
    assert store.decisions()[0].seconds_spent == 4.5
    assert c.post(f"/proposals/{p.id}/reject").status_code == 409
    assert c.post("/proposals/nope/reject").status_code == 404


def test_chase_stage_thresholds() -> None:
    assert stage_for(3) is None and stage_for(7) == "polite" and stage_for(21) == "firm"
    assert stage_for(100) == "final"


def test_chase_only_unpaid_unblocked_sales_invoices(ds: SynthDataset, tmp_path: Path) -> None:
    sales = [i for i in ds.ledger_items if i.kind == LedgerKind.SALES_INVOICE]
    today = max(i.due_date for i in sales) + timedelta(days=60)
    blocker = Proposal("p", Candidate(("B1",), (sales[0].id,), Stage.FUZZY), 0.5, ProposalStatus.NEEDS_REVIEW)
    out = draft_chases(ds.ledger_items, [blocker], today)
    ids = {d.ledger_id for d in out}
    assert sales[0].id not in ids
    assert ids and ids <= {i.id for i in sales}
    d = out[0]
    assert d.subject and "$" not in d.body and d.stage == "final"
    assert write_drafts(out, tmp_path)[0].read_text(encoding="utf-8").startswith("Subject: ")


def test_chase_never_asks_for_retention(ds: SynthDataset) -> None:
    base = next(i for i in ds.ledger_items if i.kind == LedgerKind.SALES_INVOICE)
    item = replace(base, net_pence=1_000_000, vat_pence=200_000, gross_pence=1_200_000, retention_rate_bp=500)
    today = item.due_date + timedelta(days=60)
    assert "£11,500.00" in draft_chases([item], [], today)[0].body  # 12,000 less 5% of 10,000
    assert draft_chases([replace(item, amount_due_pence=50_000)], [], today) == []


def test_chase_module_cannot_send_email() -> None:
    tree = ast.parse(Path(drafts_mod.__file__).read_text(encoding="utf-8"))
    imported = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)}
    imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {"smtplib", "email", "httpx", "requests", "anthropic"}


def test_report_renders() -> None:
    m = Metrics(100, 90, 0.7, 0.995, 0.68, 0.97, 20, None, 95.0,
                per_scenario={"batch": {"precision": 1.0, "recall": 0.5}}, notes=["90 s per line assumed"])
    md = render_markdown(m)
    assert "| Auto-match precision (links) | 99.5% |" in md
    assert "| batch |" in md and "90 s per line assumed" in md
