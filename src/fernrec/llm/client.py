"""Structured-output call to Claude for ambiguous bank lines. PLUMBING.

Uses the Anthropic Python SDK's `client.messages.parse(..., output_format=<Pydantic model>)`,
which sends the schema as `output_config.format` and validates the reply
(https://platform.claude.com/docs/en/build-with-claude/structured-outputs). No beta
header is needed. Model id comes from ANTHROPIC_MODEL in .env.

Safety rules enforced here, not left to the prompt:
- returned ledger ids must be a subset of the ids offered, else the answer is dropped
- the result is always a NEEDS_REVIEW proposal (pipeline enforces this too)
- only the fields in prompts.render_* leave the machine; no account numbers, no notes
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from pydantic import BaseModel, Field

from fernrec.llm import prompts
from fernrec.models import BankLine, Candidate, LedgerItem, Stage

log = logging.getLogger(__name__)


class LlmMatch(BaseModel):
    abstain: bool = Field(description="true if no offered item fits")
    ledger_ids: list[str] = Field(default_factory=list, description="ids of the matched items")
    confidence: float = Field(description="probability 0..1 that the match is exactly right")
    reason: str = Field(description="one or two sentences, cite amounts")


class _Messages(Protocol):
    def parse(self, **kwargs: Any) -> Any: ...


class _Client(Protocol):
    @property
    def messages(self) -> _Messages: ...


class LlmMatcher:
    def __init__(self, client: _Client, model: str, max_candidates: int = 8,
                 max_tokens: int = 600) -> None:
        self.client = client
        self.model = model
        self.max_candidates = max_candidates
        self.max_tokens = max_tokens
        self.calls = 0

    @classmethod
    def from_settings(cls, api_key: str, model: str, max_candidates: int = 8) -> LlmMatcher:
        from anthropic import Anthropic  # imported lazily so tests never need a key

        return cls(Anthropic(api_key=api_key), model, max_candidates)  # type: ignore[arg-type]

    def propose(self, line: BankLine, open_items: list[LedgerItem],
                shortlist: list[LedgerItem] | None = None) -> Candidate | None:
        """Ask the model about one line. `shortlist` should come from fuzzy scoring;
        without it we take same-direction open items closest in due date."""
        items = shortlist if shortlist is not None else default_shortlist(
            line, open_items, self.max_candidates)
        if not items:
            return None
        self.calls += 1
        resp = self.client.messages.parse(
            model=self.model,
            max_tokens=self.max_tokens,
            system=prompts.SYSTEM,
            messages=[{"role": "user", "content": prompts.user_prompt(line, items)}],
            output_format=LlmMatch,
        )
        out: LlmMatch | None = getattr(resp, "parsed_output", None)
        if out is None or out.abstain or not out.ledger_ids:
            return None
        offered = {i.id for i in items}
        if not set(out.ledger_ids) <= offered:
            log.warning("LLM returned ids not offered for %s: %s", line.id, out.ledger_ids)
            return None
        conf = min(max(out.confidence, 0.0), 1.0)
        return Candidate(bank_ids=(line.id,), ledger_ids=tuple(sorted(set(out.ledger_ids))),
                         stage=Stage.LLM, features={"llm_confidence": conf}, score=conf,
                         explanation=out.reason.strip())

    def __call__(self, line: BankLine, open_items: list[LedgerItem]) -> Candidate | None:
        return self.propose(line, open_items)


def default_shortlist(line: BankLine, items: list[LedgerItem], k: int) -> list[LedgerItem]:
    same_dir = [i for i in items if i.direction == line.direction]
    return sorted(same_dir, key=lambda i: (abs((i.due_date - line.date).days), i.id))[:k]
