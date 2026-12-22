"""Reconciliation pipeline. PLUMBING: wires the core stages together.

    bank lines + ledger items
        -> stage 1 deterministic        (exact, unique)            -> candidates
        -> stage 2 fuzzy + one_to_one   (leftovers)                -> candidates
        -> stage 3 assignment           (batches, partials)        -> candidates
        -> confidence + threshold policy                           -> proposals
        -> stage 4 LLM (optional)       (lines still unexplained)  -> NEEDS_REVIEW proposals
        -> store

This file contains no matching logic. If you want to change how matching works, change
the core modules, not this one.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from fernrec.match import assignment, confidence, deterministic, expected, fuzzy
from fernrec.models import BankLine, Candidate, LedgerItem, Link, Proposal, ProposalStatus, Stage

log = logging.getLogger(__name__)

LlmProposer = Callable[[BankLine, list[LedgerItem]], Candidate | None]


@dataclass
class PipelineConfig:
    rules: deterministic.DeterministicRules = field(default_factory=deterministic.DeterministicRules)
    fuzzy: fuzzy.FuzzyConfig = field(default_factory=fuzzy.FuzzyConfig)
    limits: assignment.SubsetSearchLimits = field(default_factory=assignment.SubsetSearchLimits)
    policy: confidence.ThresholdPolicy = field(default_factory=confidence.ThresholdPolicy)


@dataclass
class PipelineResult:
    run_id: str
    proposals: list[Proposal]
    unexplained_bank: list[BankLine]


def _links(c: Candidate, bank: dict[str, BankLine], ledger: dict[str, LedgerItem]) -> list[Link]:
    if len(c.bank_ids) == 1 and len(c.ledger_ids) == 1:
        b = bank[c.bank_ids[0]]
        return [Link(b.id, c.ledger_ids[0], abs(b.amount_pence))]
    if len(c.bank_ids) == 1:  # one line pays several items: allocate by expected cash
        b = bank[c.bank_ids[0]]
        return [Link(b.id, lid, expected.expected_cash_pence(ledger[lid])) for lid in c.ledger_ids]
    # several lines pay one item: each line's full amount goes to it
    return [Link(bid, c.ledger_ids[0], abs(bank[bid].amount_pence)) for bid in c.bank_ids]


def run(bank_lines: list[BankLine], ledger_items: list[LedgerItem], cfg: PipelineConfig | None = None,
        llm: LlmProposer | None = None) -> PipelineResult:
    cfg = cfg or PipelineConfig()
    run_id = uuid.uuid4().hex[:8]
    bank = {b.id: b for b in bank_lines}
    ledger = {i.id: i for i in ledger_items}

    s1 = deterministic.match_deterministic(bank_lines, ledger_items, cfg.rules)
    cands: list[Candidate] = list(s1.candidates)
    log.info("stage 1: %d candidates, %d lines left", len(s1.candidates), len(s1.unmatched_bank))

    fz = fuzzy.one_to_one(fuzzy.candidate_pairs(s1.unmatched_bank, s1.unmatched_ledger, cfg.fuzzy))
    cands += fz
    used_bank = {bid for c in fz for bid in c.bank_ids}
    used_ledger = {lid for c in fz for lid in c.ledger_ids}
    left_bank = [b for b in s1.unmatched_bank if b.id not in used_bank]
    left_ledger = [i for i in s1.unmatched_ledger if i.id not in used_ledger]
    log.info("stage 2: %d candidates, %d lines left", len(fz), len(left_bank))

    for line in left_bank:
        cands += assignment.batch_payment_candidates(line, left_ledger, cfg.limits)
    for item in left_ledger:
        cands += assignment.partial_payment_candidates(item, left_bank, cfg.limits)

    proposals: list[Proposal] = []
    explained: set[str] = set()
    for c in cands:
        conf = confidence.confidence(c)
        amount = sum(abs(bank[b].amount_pence) for b in c.bank_ids)
        status = confidence.decide(conf, c, amount, cfg.policy)
        if status == ProposalStatus.NO_MATCH:
            continue
        proposals.append(Proposal(id=f"{run_id}-{len(proposals):05d}", candidate=c, confidence=conf,
                                  status=status, reason=c.explanation, links=_links(c, bank, ledger)))
        explained.update(c.bank_ids)

    unexplained = [b for b in bank_lines if b.id not in explained]
    if llm is not None:
        open_items = [i for i in ledger_items if i.id not in {lid for p in proposals for lid in p.candidate.ledger_ids}]
        for line in unexplained:
            lc = llm(line, open_items)
            if lc is None:
                continue
            lc.stage = Stage.LLM
            # LLM output is never auto-matched, whatever confidence it reports.
            proposals.append(Proposal(id=f"{run_id}-{len(proposals):05d}", candidate=lc,
                                      confidence=lc.score, status=ProposalStatus.NEEDS_REVIEW,
                                      reason=lc.explanation, links=_links(lc, bank, ledger)))
        unexplained = [b for b in unexplained
                       if b.id not in {bid for p in proposals for bid in p.candidate.bank_ids}]
    return PipelineResult(run_id, proposals, unexplained)
