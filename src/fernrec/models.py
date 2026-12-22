"""Data model. PLUMBING (but read it closely: the core modules are written against it).

Conventions
- Money is integer pence (minor units). Never float.
- BankLine.amount_pence is signed from the business's point of view:
  positive = money in (receipt), negative = money out (payment).
- LedgerItem amounts are positive. Direction comes from `kind`:
  SALES_INVOICE -> we expect money IN; BILL -> we expect money OUT.
- Rates are integer basis points: 2000 = 20.00%.
- IDs are strings, stable across runs (synthetic: "B0001", "L0001").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class LedgerKind(StrEnum):
    SALES_INVOICE = "sales_invoice"  # Xero ACCREC
    BILL = "bill"  # Xero ACCPAY (supplier or subcontractor invoice)
    SALES_CREDIT = "sales_credit"  # credit note we issued
    BILL_CREDIT = "bill_credit"  # credit note a supplier issued
    TAX_LIABILITY = "tax_liability"  # e.g. CIS deductions owed to HMRC for a tax month


class VatTreatment(StrEnum):
    STANDARD = "standard"  # 20% charged on the invoice
    REDUCED = "reduced"  # 5%
    ZERO = "zero"  # zero-rated, e.g. first sale of a new dwelling (check VAT Notice 708)
    EXEMPT = "exempt"
    REVERSE_CHARGE = "reverse_charge"  # construction DRC: supplier charges no VAT, customer accounts
    NO_VAT = "no_vat"  # supplier not VAT registered, or outside scope


class Direction(StrEnum):
    IN = "in"
    OUT = "out"


@dataclass(frozen=True, slots=True)
class BankLine:
    """One line on a bank statement."""

    id: str
    account_id: str
    date: date
    amount_pence: int  # signed: + in, - out
    description: str  # raw text as the bank shows it, often truncated
    counterparty: str = ""  # payee/payer name if the export has a separate column
    reference: str = ""  # payment reference if the export has a separate column
    tx_type: str = ""  # bank's type code: FPO, FPI, DD, BGC, CHG, TFR...
    currency: str = "GBP"
    source: str = ""  # "csv", "ofx", "qif", "xero", "synthetic"
    external_id: str = ""  # e.g. OFX FITID, used for de-duplication

    @property
    def direction(self) -> Direction:
        return Direction.IN if self.amount_pence > 0 else Direction.OUT


@dataclass(frozen=True, slots=True)
class LedgerItem:
    """An invoice, bill, credit note or tax liability on the accounting side."""

    id: str
    kind: LedgerKind
    contact_name: str
    number: str  # invoice number, ours or the supplier's
    issue_date: date
    due_date: date
    net_pence: int
    vat_pence: int
    gross_pence: int  # net + vat, in ledger currency converted to GBP for non-GBP items
    vat_treatment: VatTreatment = VatTreatment.STANDARD
    reference: str = ""
    currency: str = "GBP"
    foreign_gross_minor: int | None = None  # gross in the invoice currency, minor units
    cis_rate_bp: int | None = None  # None = not a CIS payment; 0, 2000 or 3000
    cis_materials_pence: int = 0  # materials cost excluded from the CIS deduction base
    retention_rate_bp: int = 0  # e.g. 500 = 5% retention withheld
    amount_due_pence: int | None = None  # outstanding balance; None = gross
    site: str = ""  # development / project code
    external_id: str = ""  # e.g. Xero InvoiceID

    @property
    def direction(self) -> Direction:
        if self.kind in (LedgerKind.SALES_INVOICE, LedgerKind.BILL_CREDIT):
            return Direction.IN
        return Direction.OUT

    @property
    def outstanding_pence(self) -> int:
        return self.gross_pence if self.amount_due_pence is None else self.amount_due_pence


class Stage(StrEnum):
    DETERMINISTIC = "deterministic"
    FUZZY = "fuzzy"
    ASSIGNMENT = "assignment"  # one-to-many / many-to-one search
    LLM = "llm"
    HUMAN = "human"


class ProposalStatus(StrEnum):
    AUTO_MATCHED = "auto_matched"  # policy accepted without a human
    NEEDS_REVIEW = "needs_review"  # in the exceptions queue
    APPROVED = "approved"  # human said yes
    REJECTED = "rejected"  # human said no
    NO_MATCH = "no_match"  # nothing plausible found


@dataclass(frozen=True, slots=True)
class Link:
    """One bank line allocated (partly or fully) to one ledger item."""

    bank_id: str
    ledger_id: str
    amount_pence: int  # positive allocation in pence


@dataclass(slots=True)
class Candidate:
    """A possible match group: some bank lines and some ledger items that may go together.

    One-to-one: 1 bank id, 1 ledger id. One-to-many (batch payment): 1 bank id, n ledger ids.
    Many-to-one (partial payments): n bank ids, 1 ledger id.
    """

    bank_ids: tuple[str, ...]
    ledger_ids: tuple[str, ...]
    stage: Stage
    features: dict[str, float] = field(default_factory=dict)
    score: float = 0.0  # raw score from the stage that produced it
    explanation: str = ""


@dataclass(slots=True)
class Proposal:
    """A candidate after the confidence model and threshold policy have looked at it."""

    id: str
    candidate: Candidate
    confidence: float  # 0..1, meant to be calibrated: P(correct)
    status: ProposalStatus
    reason: str = ""
    links: list[Link] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Decision:
    """A human's verdict on a proposal."""

    proposal_id: str
    approved: bool
    decided_by: str
    decided_at: str  # ISO 8601 timestamp
    note: str = ""
    seconds_spent: float | None = None  # for the time-saved metric


@dataclass(slots=True)
class GroundTruth:
    """Known correct answer for a dataset (synthetic or hand-labelled).

    links: every correct (bank_id, ledger_id) pair.
    expected_unmatched: bank ids that have no ledger item, with the reason (fee, transfer...).
    scenario: bank id -> scenario tag, for per-scenario error analysis.
    """

    links: set[tuple[str, str]] = field(default_factory=set)
    expected_unmatched: dict[str, str] = field(default_factory=dict)
    scenario: dict[str, str] = field(default_factory=dict)
