"""SQLite persistence. PLUMBING.

One file database (default data/processed/fernrec.db, gitignored). Money columns are
INTEGER pence. Dates are ISO text. The schema is created on first open.
A proposal's links are stored in their own table so one bank line can be split across
several ledger items and vice versa.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Self

from fernrec.models import (
    BankLine,
    Candidate,
    Decision,
    LedgerItem,
    LedgerKind,
    Link,
    Proposal,
    ProposalStatus,
    Stage,
    VatTreatment,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS bank_lines (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    date TEXT NOT NULL,
    amount_pence INTEGER NOT NULL,
    description TEXT NOT NULL,
    counterparty TEXT NOT NULL DEFAULT '',
    reference TEXT NOT NULL DEFAULT '',
    tx_type TEXT NOT NULL DEFAULT '',
    currency TEXT NOT NULL DEFAULT 'GBP',
    source TEXT NOT NULL DEFAULT '',
    external_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ledger_items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    contact_name TEXT NOT NULL,
    number TEXT NOT NULL,
    issue_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    net_pence INTEGER NOT NULL,
    vat_pence INTEGER NOT NULL,
    gross_pence INTEGER NOT NULL,
    vat_treatment TEXT NOT NULL,
    reference TEXT NOT NULL DEFAULT '',
    currency TEXT NOT NULL DEFAULT 'GBP',
    foreign_gross_minor INTEGER,
    cis_rate_bp INTEGER,
    cis_materials_pence INTEGER NOT NULL DEFAULT 0,
    retention_rate_bp INTEGER NOT NULL DEFAULT 0,
    amount_due_pence INTEGER,
    site TEXT NOT NULL DEFAULT '',
    external_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    confidence REAL NOT NULL,
    score REAL NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    explanation TEXT NOT NULL DEFAULT '',
    features_json TEXT NOT NULL DEFAULT '{}',
    bank_ids_json TEXT NOT NULL,
    ledger_ids_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposal_links (
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    bank_id TEXT NOT NULL,
    ledger_id TEXT NOT NULL,
    amount_pence INTEGER NOT NULL,
    PRIMARY KEY (proposal_id, bank_id, ledger_id)
);
CREATE TABLE IF NOT EXISTS decisions (
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    approved INTEGER NOT NULL,
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    seconds_spent REAL
);
CREATE TABLE IF NOT EXISTS chase_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ledger_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_proposals_status ON proposals(status);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path) if path != ":memory:" else path
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ---- bank / ledger ---------------------------------------------------------------
    def upsert_bank_lines(self, lines: Iterable[BankLine]) -> int:
        rows = [(b.id, b.account_id, b.date.isoformat(), b.amount_pence, b.description,
                 b.counterparty, b.reference, b.tx_type, b.currency, b.source, b.external_id)
                for b in lines]
        with self.tx() as c:
            c.executemany("INSERT OR REPLACE INTO bank_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        return len(rows)

    def upsert_ledger_items(self, items: Iterable[LedgerItem]) -> int:
        rows = [(i.id, i.kind.value, i.contact_name, i.number, i.issue_date.isoformat(),
                 i.due_date.isoformat(), i.net_pence, i.vat_pence, i.gross_pence,
                 i.vat_treatment.value, i.reference, i.currency, i.foreign_gross_minor,
                 i.cis_rate_bp, i.cis_materials_pence, i.retention_rate_bp, i.amount_due_pence,
                 i.site, i.external_id) for i in items]
        with self.tx() as c:
            c.executemany(
                "INSERT OR REPLACE INTO ledger_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        return len(rows)

    def bank_lines(self) -> list[BankLine]:
        cur = self.conn.execute("SELECT * FROM bank_lines ORDER BY date, id")
        return [BankLine(id=r["id"], account_id=r["account_id"], date=date.fromisoformat(r["date"]),
                         amount_pence=r["amount_pence"], description=r["description"],
                         counterparty=r["counterparty"], reference=r["reference"],
                         tx_type=r["tx_type"], currency=r["currency"], source=r["source"],
                         external_id=r["external_id"]) for r in cur]

    def ledger_items(self) -> list[LedgerItem]:
        cur = self.conn.execute("SELECT * FROM ledger_items ORDER BY issue_date, id")
        return [LedgerItem(
            id=r["id"], kind=LedgerKind(r["kind"]), contact_name=r["contact_name"], number=r["number"],
            issue_date=date.fromisoformat(r["issue_date"]), due_date=date.fromisoformat(r["due_date"]),
            net_pence=r["net_pence"], vat_pence=r["vat_pence"], gross_pence=r["gross_pence"],
            vat_treatment=VatTreatment(r["vat_treatment"]), reference=r["reference"],
            currency=r["currency"], foreign_gross_minor=r["foreign_gross_minor"],
            cis_rate_bp=r["cis_rate_bp"], cis_materials_pence=r["cis_materials_pence"],
            retention_rate_bp=r["retention_rate_bp"], amount_due_pence=r["amount_due_pence"],
            site=r["site"], external_id=r["external_id"]) for r in cur]

    # ---- proposals -------------------------------------------------------------------
    def save_proposal(self, p: Proposal, run_id: str) -> None:
        c = p.candidate
        with self.tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (p.id, run_id, c.stage.value, p.status.value, p.confidence, c.score, p.reason,
                 c.explanation, json.dumps(c.features, sort_keys=True), json.dumps(list(c.bank_ids)),
                 json.dumps(list(c.ledger_ids)), _now()))
            conn.execute("DELETE FROM proposal_links WHERE proposal_id = ?", (p.id,))
            conn.executemany("INSERT INTO proposal_links VALUES (?,?,?,?)",
                             [(p.id, link.bank_id, link.ledger_id, link.amount_pence) for link in p.links])

    def _row_to_proposal(self, r: sqlite3.Row) -> Proposal:
        cand = Candidate(bank_ids=tuple(json.loads(r["bank_ids_json"])),
                         ledger_ids=tuple(json.loads(r["ledger_ids_json"])), stage=Stage(r["stage"]),
                         features=json.loads(r["features_json"]), score=r["score"],
                         explanation=r["explanation"])
        links = [Link(x["bank_id"], x["ledger_id"], x["amount_pence"]) for x in self.conn.execute(
            "SELECT * FROM proposal_links WHERE proposal_id = ? ORDER BY bank_id, ledger_id", (r["id"],))]
        return Proposal(id=r["id"], candidate=cand, confidence=r["confidence"],
                        status=ProposalStatus(r["status"]), reason=r["reason"], links=links)

    def proposals(self, status: ProposalStatus | None = None) -> list[Proposal]:
        if status is None:
            cur = self.conn.execute("SELECT * FROM proposals ORDER BY id")
        else:
            cur = self.conn.execute("SELECT * FROM proposals WHERE status = ? ORDER BY confidence DESC, id",
                                    (status.value,))
        return [self._row_to_proposal(r) for r in cur.fetchall()]

    def proposal(self, proposal_id: str) -> Proposal | None:
        r = self.conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        return self._row_to_proposal(r) if r else None

    def record_decision(self, d: Decision) -> None:
        status = ProposalStatus.APPROVED if d.approved else ProposalStatus.REJECTED
        with self.tx() as c:
            cur = c.execute("UPDATE proposals SET status = ? WHERE id = ?", (status.value, d.proposal_id))
            if cur.rowcount != 1:
                raise KeyError(d.proposal_id)
            c.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?)",
                      (d.proposal_id, int(d.approved), d.decided_by, d.decided_at, d.note, d.seconds_spent))

    def decisions(self) -> list[Decision]:
        cur = self.conn.execute("SELECT * FROM decisions ORDER BY decided_at")
        return [Decision(r["proposal_id"], bool(r["approved"]), r["decided_by"], r["decided_at"],
                         r["note"], r["seconds_spent"]) for r in cur]

    def retire_alternatives(self, approved_id: str) -> int:
        """After an approval, close the undecided proposals that explain the same bank line.

        They become NO_MATCH, not REJECTED: nobody judged them, so they must not count as
        human disagreement. Returns how many were closed.
        """
        approved = self.proposal(approved_id)
        if approved is None:
            raise KeyError(approved_id)
        lines = set(approved.candidate.bank_ids)
        rivals = [p.id for p in self.proposals(ProposalStatus.NEEDS_REVIEW)
                  if p.id != approved_id and lines & set(p.candidate.bank_ids)]
        with self.tx() as c:
            note = f" [closed: {approved_id} was approved]"
            c.executemany("UPDATE proposals SET status = ?, reason = reason || ? WHERE id = ?",
                          [(ProposalStatus.NO_MATCH.value, note, r) for r in rivals])
        return len(rivals)

    def clear_undecided(self) -> int:
        """Delete proposals that no person has decided on, so a new run replaces the old one."""
        undecided = "SELECT id FROM proposals WHERE id NOT IN (SELECT proposal_id FROM decisions)"
        with self.tx() as c:
            c.execute(f"DELETE FROM proposal_links WHERE proposal_id IN ({undecided})")
            return c.execute(f"DELETE FROM proposals WHERE id IN ({undecided})").rowcount

    # ---- chase drafts ----------------------------------------------------------------
    def save_chase_draft(self, ledger_id: str, stage: str, subject: str, body: str) -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO chase_drafts (ledger_id, stage, subject, body, created_at) "
                            "VALUES (?,?,?,?,?)", (ledger_id, stage, subject, body, _now()))
            return int(cur.lastrowid or 0)

    def chase_drafts(self) -> list[dict[str, object]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM chase_drafts ORDER BY id")]
