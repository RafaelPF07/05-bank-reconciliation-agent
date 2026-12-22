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

from fernrec.match import assignment, confidence, deterministic, fuzzy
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
    if len(c.bank_ids) == 1:  # one line pays several items: allocation is a core rule
        b = bank[c.bank_ids[0]]
        amounts = assignment.allocate_pence(b.amount_pence, [ledger[lid] for lid in c.ledger_ids])
        return [Link(b.id, lid, pence) for lid, pence in zip(c.ledger_ids, amounts, strict=True)]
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
    # Only a confident match closes a line and an item. An uncertain one stays open, so that
    # stage 3 sees it as a rival instead of finding a wrong answer that merely looks unique.
    closed = [c for c in cands if confidence.confidence(c) >= cfg.policy.auto_threshold]
    unsure = [c for c in fz if confidence.confidence(c) < cfg.policy.auto_threshold]
    used_bank = {bid for c in closed for bid in c.bank_ids}
    used_ledger = {lid for c in closed for lid in c.ledger_ids}
    left_bank = [b for b in s1.unmatched_bank if b.id not in used_bank]
    left_ledger = [i for i in s1.unmatched_ledger if i.id not in used_ledger]
    log.info("stage 2: %d candidates (%d unsure), %d lines open", len(fz), len(unsure), len(left_bank))

    # Bills whose cash part is matched stay open for their retention, so a release can find them.
    reopened = assignment.retention_still_held(closed, bank, ledger)
    open_items = left_ledger + reopened
    as_matched = ledger | {i.id: i for i in reopened}
    groups: list[Candidate] = []
    for line in left_bank:
        groups += assignment.batch_payment_candidates(line, open_items, cfg.limits)
    contact_refs = fuzzy.references_by_contact(ledger_items)
    for item in left_ledger:
        groups += assignment.partial_payment_candidates(item, left_bank, cfg.limits, contact_refs[item.contact_name])
    cands += assignment.flag_conflicts(groups, rivals=unsure)
    log.info("stage 3: %d candidates", len(groups))

    proposals: list[Proposal] = []
    explained: set[str] = set()
    for c in cands:
        conf = confidence.confidence(c)
        amount = sum(abs(bank[b].amount_pence) for b in c.bank_ids)
        status = confidence.decide(conf, c, amount, cfg.policy)
        if status == ProposalStatus.NO_MATCH:
            continue
        proposals.append(Proposal(id=f"{run_id}-{len(proposals):05d}", candidate=c, confidence=conf,
                                  status=status, reason=c.explanation, links=_links(c, bank, as_matched)))
        explained.update(c.bank_ids)

    auto = [p for p in proposals if p.status == ProposalStatus.AUTO_MATCHED]
    overpaid = assignment.overpaid_items([p.links for p in auto], ledger)
    for p in auto:
        if overpaid & set(p.candidate.ledger_ids):
            p.status = ProposalStatus.NEEDS_REVIEW
            p.reason += "; the automatic matches together pay more than the bill can take"

    unexplained = [b for b in bank_lines if b.id not in explained]
    if llm is not None:
        unused = [i for i in ledger_items if i.id not in {lid for p in proposals for lid in p.candidate.ledger_ids}]
        for line in unexplained:
            lc = llm(line, unused)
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
