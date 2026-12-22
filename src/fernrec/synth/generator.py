"""Seeded synthetic data for a fictional UK property developer, with ground truth. PLUMBING.

What it produces
- Bank statement lines for one current account (signed pence, UK-style descriptions,
  truncated payee names, noisy references, weekend-shifted dates).
- Ledger items: supplier bills, subcontractor applications (CIS, domestic reverse charge,
  retentions), professional fees, utilities, an EUR supplier, stage-payment invoices to a
  housing association, house-sale invoices, and monthly CIS liabilities owed to HMRC.
- GroundTruth: every correct (bank_id, ledger_id) link, the bank lines that should stay
  unmatched (fees, transfers), and a scenario tag per bank line.

The arithmetic for "how much cash should hit the bank for this bill" lives in
`_oracle_cash_pence` below. It is the generator's private oracle. Rafael writes his own
version in fernrec.match.expected without copying this one; the tests compare the two.

Same seed -> byte-identical output. Change SynthConfig, not the code, to vary scenarios.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from fernrec.models import BankLine, GroundTruth, LedgerItem, LedgerKind, VatTreatment
from fernrec.money import pct_of
from fernrec.synth.vocab import COUNTERPARTIES, GENERIC_REFS, SITES, Counterparty, CpType

VAT_STANDARD_BP = 2000
CIS_RATE_BP = {CpType.SUBBIE_CIS20: 2000, CpType.SUBBIE_CIS30: 3000, CpType.SUBBIE_GROSS: 0}


@dataclass(frozen=True)
class SynthConfig:
    seed: int = 7
    start: date = date(2026, 4, 6)  # start of a UK tax month, to keep CIS months tidy
    months: int = 6
    account_id: str = "DEMO-CURRENT"
    opening_balance_pence: int = 25_000_000
    # True: subcontractors apply the construction domestic reverse charge (no VAT on their
    # invoices). False: the developer has notified end-user status, so they charge 20%.
    drc_applies: bool = True
    p_reference_exact: float = 0.55  # bank ref equals the invoice number
    p_reference_mangled: float = 0.25  # bank ref is a damaged version of it
    p_merchant_batch: float = 0.5  # merchant bills paid as one monthly batch line
    p_professional_partial: float = 0.3  # professional fee paid in two instalments
    p_sales_overdue: float = 0.25  # stage-payment invoice left unpaid (chase target)
    n_decoy_pairs: int = 3  # same-amount bills from different suppliers in the same week
    eur_gbp_start: float = 0.85


@dataclass
class SynthDataset:
    config: SynthConfig
    bank_lines: list[BankLine]
    ledger_items: list[LedgerItem]
    truth: GroundTruth
    opening_balance_pence: int
    oracle_cash: dict[str, int] = field(default_factory=dict)  # ledger id -> expected cash


@dataclass
class _PendingBank:
    tmp: int
    date: date
    amount_pence: int
    description: str
    tx_type: str
    scenario: str
    ledger_ids: list[str]
    unmatched_reason: str = ""


def _oracle_cash_pence(item: LedgerItem) -> int:
    """Cash expected for the first payment of a ledger item (positive pence).

    gross - CIS deduction - retention, where
      CIS deduction = cis_rate x (net - materials)   (never on VAT, never on materials)
      retention     = retention_rate x net
    """
    cis = 0
    if item.cis_rate_bp:
        cis = pct_of(item.net_pence - item.cis_materials_pence, item.cis_rate_bp)
    retention = pct_of(item.net_pence, item.retention_rate_bp)
    return item.gross_pence - cis - retention


def _oracle_cis_pence(item: LedgerItem) -> int:
    if not item.cis_rate_bp:
        return 0
    return pct_of(item.net_pence - item.cis_materials_pence, item.cis_rate_bp)


class _Builder:
    def __init__(self, cfg: SynthConfig) -> None:
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.ledger: list[LedgerItem] = []
        self.bank: list[_PendingBank] = []
        self._next_ledger = 1
        self._next_tmp = 0
        self._sales_no = 1
        self._supplier_no: dict[str, int] = {}
        self.end = _add_months(cfg.start, cfg.months)
        self.cis_by_tax_month: dict[date, int] = {}  # tax-month start -> CIS deducted
        self.retentions_held: dict[str, list[LedgerItem]] = {}
        self.eur_rate = cfg.eur_gbp_start

    # ---- helpers ---------------------------------------------------------------------
    def rand_pence(self, lo: int, hi: int) -> int:
        if lo == hi:
            return lo
        # round to whole pounds most of the time; real invoices often are
        v = self.rng.randint(lo, hi)
        return v - v % 100 if self.rng.random() < 0.6 else v

    def supplier_invoice_no(self, cp: Counterparty) -> str:
        n = self._supplier_no.get(cp.name, self.rng.randint(100, 9000))
        self._supplier_no[cp.name] = n + self.rng.randint(1, 40)
        if cp.invoice_prefix == "":
            return str(n)
        return f"{cp.invoice_prefix}{n:05d}" if cp.invoice_prefix.endswith("-") else f"{cp.invoice_prefix}{n}"

    def add_ledger(self, **kw: object) -> LedgerItem:
        lid = f"L{self._next_ledger:05d}"
        self._next_ledger += 1
        item = LedgerItem(id=lid, **kw)  # type: ignore[arg-type]
        self.ledger.append(item)
        return item

    def add_bank(self, d: date, amount: int, description: str, tx_type: str, scenario: str,
                 ledger_ids: list[str] | None = None, unmatched_reason: str = "") -> _PendingBank:
        d = _next_weekday(d)
        pb = _PendingBank(self._next_tmp, d, amount, description, tx_type, scenario,
                          list(ledger_ids or []), unmatched_reason)
        self._next_tmp += 1
        if self.cfg.start <= d < self.end:
            self.bank.append(pb)
        return pb

    def bank_ref(self, invoice_no: str) -> str:
        r = self.rng.random()
        if r < self.cfg.p_reference_exact:
            return invoice_no
        if r < self.cfg.p_reference_exact + self.cfg.p_reference_mangled:
            return _mangle(invoice_no, self.rng)
        return self.rng.choice(GENERIC_REFS)

    def alias(self, cp: Counterparty) -> str:
        return self.rng.choice(cp.bank_aliases)

    def record_cis(self, pay_date: date, cis: int) -> None:
        if cis:
            tm = _tax_month_start(pay_date)
            self.cis_by_tax_month[tm] = self.cis_by_tax_month.get(tm, 0) + cis

    # ---- scenario builders -----------------------------------------------------------
    def merchants(self, cp: Counterparty, month_start: date) -> None:
        bills = []
        for _ in range(self.rng.randint(2, 5)):
            issue = month_start + timedelta(days=self.rng.randint(0, 27))
            net = self.rand_pence(*cp.typical_net_pence)
            vat = pct_of(net, VAT_STANDARD_BP)
            bills.append(self.add_ledger(
                kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
                issue_date=issue, due_date=issue + timedelta(days=30), net_pence=net,
                vat_pence=vat, gross_pence=net + vat, vat_treatment=VatTreatment.STANDARD,
                site=self.rng.choice(SITES)))
        if self.rng.random() < self.cfg.p_merchant_batch and len(bills) >= 2:
            pay = _add_months(month_start, 1) + timedelta(days=self.rng.randint(20, 26))
            total = sum(b.gross_pence for b in bills)
            ref = self.rng.choice(["STATEMENT", f"STMT {pay:%b}".upper(), ""])
            self.add_bank(pay, -total, f"{self.alias(cp)} {ref}".strip(), "FPO", "batch",
                          [b.id for b in bills])
        else:
            for b in bills:
                pay = b.issue_date + timedelta(days=self.rng.randint(10, 40))
                self.add_bank(pay, -b.gross_pence, f"{self.alias(cp)} {self.bank_ref(b.number)}".strip(),
                              "FPO", "exact" if self.rng.random() < 0.5 else "noisy_ref", [b.id])

    def subbie(self, cp: Counterparty, month_start: date) -> None:
        for _ in range(self.rng.randint(1, 2)):
            issue = month_start + timedelta(days=self.rng.randint(0, 25))
            net = self.rand_pence(*cp.typical_net_pence)
            mat_share = self.rng.uniform(*cp.materials_share)
            materials = int(net * mat_share) // 100 * 100
            if cp.cp_type == CpType.SUBBIE_CIS30:
                vat_t, vat = VatTreatment.NO_VAT, 0  # small unregistered trader, not VAT registered
            elif self.cfg.drc_applies:
                vat_t, vat = VatTreatment.REVERSE_CHARGE, 0
            else:
                vat_t, vat = VatTreatment.STANDARD, pct_of(net, VAT_STANDARD_BP)
            item = self.add_ledger(
                kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
                issue_date=issue, due_date=issue + timedelta(days=14), net_pence=net,
                vat_pence=vat, gross_pence=net + vat, vat_treatment=vat_t,
                cis_rate_bp=CIS_RATE_BP[cp.cp_type], cis_materials_pence=materials,
                retention_rate_bp=cp.retention_bp, site=self.rng.choice(SITES))
            cash = _oracle_cash_pence(item)
            pay = issue + timedelta(days=self.rng.randint(5, 14))
            scenario = "cis_retention" if cp.retention_bp else "cis"
            self.add_bank(pay, -cash, f"{self.alias(cp)} {self.bank_ref(item.number)}".strip(),
                          "FPO", scenario, [item.id])
            self.record_cis(_next_weekday(pay), _oracle_cis_pence(item))
            if cp.retention_bp:
                self.retentions_held.setdefault(cp.name, []).append(item)

    def professional(self, cp: Counterparty, month_start: date) -> None:
        if self.rng.random() < 0.3:
            return
        issue = month_start + timedelta(days=self.rng.randint(0, 25))
        net = self.rand_pence(*cp.typical_net_pence)
        vat = pct_of(net, VAT_STANDARD_BP)
        item = self.add_ledger(
            kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
            issue_date=issue, due_date=issue + timedelta(days=30), net_pence=net, vat_pence=vat,
            gross_pence=net + vat, site=self.rng.choice(SITES))
        ref = self.bank_ref(item.number)
        if self.rng.random() < self.cfg.p_professional_partial:
            first = item.gross_pence // 2 - item.gross_pence // 2 % 100
            d1 = issue + timedelta(days=self.rng.randint(7, 20))
            self.add_bank(d1, -first, f"{self.alias(cp)} {ref}".strip(), "FPO", "partial", [item.id])
            self.add_bank(d1 + timedelta(days=self.rng.randint(20, 35)), -(item.gross_pence - first),
                          f"{self.alias(cp)} {ref} BAL".strip(), "FPO", "partial", [item.id])
        elif self.rng.random() < 0.1:
            # paid before the bill was raised (fee agreed on the phone): timing difference
            self.add_bank(issue - timedelta(days=self.rng.randint(1, 5)), -item.gross_pence,
                          f"{self.alias(cp)} {ref}".strip(), "FPO", "prepayment", [item.id])
        else:
            self.add_bank(issue + timedelta(days=self.rng.randint(10, 35)), -item.gross_pence,
                          f"{self.alias(cp)} {ref}".strip(), "FPO", "noisy_ref", [item.id])

    def utility(self, cp: Counterparty, month_start: date) -> None:
        issue = month_start + timedelta(days=2)
        net = self.rand_pence(*cp.typical_net_pence)
        vat = pct_of(net, VAT_STANDARD_BP)
        item = self.add_ledger(
            kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
            issue_date=issue, due_date=issue + timedelta(days=12), net_pence=net, vat_pence=vat,
            gross_pence=net + vat)
        self.add_bank(issue + timedelta(days=12), -item.gross_pence,
                      f"{self.alias(cp)} {item.number}", "DD", "direct_debit", [item.id])

    def overseas(self, cp: Counterparty, month_start: date) -> None:
        self.eur_rate *= 1 + self.rng.uniform(-0.01, 0.01)
        if self.rng.random() < 0.5:
            return
        issue = month_start + timedelta(days=self.rng.randint(0, 20))
        eur_minor = self.rand_pence(*cp.typical_net_pence)
        gbp_at_issue = round(eur_minor * self.eur_rate)
        item = self.add_ledger(
            kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
            issue_date=issue, due_date=issue + timedelta(days=30), net_pence=gbp_at_issue,
            vat_pence=0, gross_pence=gbp_at_issue, vat_treatment=VatTreatment.NO_VAT,
            currency="EUR", foreign_gross_minor=eur_minor, site=self.rng.choice(SITES))
        pay_rate = self.eur_rate * (1 + self.rng.uniform(-0.03, 0.03))
        gbp_paid = round(eur_minor * pay_rate)
        pay = issue + timedelta(days=self.rng.randint(15, 30))
        ref = self.bank_ref(item.number)
        self.add_bank(pay, -gbp_paid, f"{self.alias(cp)} {ref} EUR {eur_minor / 100:.2f}".strip(),
                      "FPO", "fx", [item.id])
        fee = self.rng.choice([500, 800, 1500])
        self.add_bank(pay, -fee, "NON-STERLING TRANSACTION FEE", "CHG", "fx_fee",
                      unmatched_reason="bank_fee")

    def customer_ha(self, cp: Counterparty, month_start: date) -> None:
        issue = month_start + timedelta(days=self.rng.randint(24, 27))
        net = self.rand_pence(*cp.typical_net_pence)
        vat = pct_of(net, VAT_STANDARD_BP)
        number = f"INV-{self._sales_no:04d}"
        self._sales_no += 1
        item = self.add_ledger(
            kind=LedgerKind.SALES_INVOICE, contact_name=cp.name, number=number,
            issue_date=issue, due_date=issue + timedelta(days=28), net_pence=net, vat_pence=vat,
            gross_pence=net + vat, retention_rate_bp=cp.retention_bp, reference="APPLICATION",
            site="MILLRACE")
        if self.rng.random() < self.cfg.p_sales_overdue:
            return  # unpaid: shows up in the chase list
        cash = _oracle_cash_pence(item)
        self.add_bank(issue + timedelta(days=self.rng.randint(25, 40)), cash,
                      f"{self.alias(cp)} {self.bank_ref(number)}".strip(), "BGC", "stage_payment",
                      [item.id])

    def house_sale(self, cp: Counterparty, completion: date, plot: str) -> None:
        price = self.rand_pence(*cp.typical_net_pence) // 100_000 * 100_000  # whole thousands
        number = f"INV-{self._sales_no:04d}"
        self._sales_no += 1
        item = self.add_ledger(
            kind=LedgerKind.SALES_INVOICE, contact_name=cp.name, number=number,
            issue_date=completion - timedelta(days=7), due_date=completion, net_pence=price,
            vat_pence=0, gross_pence=price, vat_treatment=VatTreatment.ZERO,
            reference=f"PLOT {plot}", site=plot.split("/")[0])
        if self.rng.random() < 0.5:
            deposit = 500_000  # £5,000.00 reservation fee
            self.add_bank(completion - timedelta(days=self.rng.randint(30, 60)), deposit,
                          f"{self.alias(cp)} RESERVATION PLOT {plot}", "FPI", "deposit", [item.id])
            self.add_bank(completion, price - deposit, f"{self.alias(cp)} COMPLETION {plot}",
                          "CHAPS", "completion", [item.id])
        else:
            self.add_bank(completion, price, f"{self.alias(cp)} COMPLETION {plot}", "CHAPS",
                          "completion", [item.id])

    def fees_and_noise(self, month_start: date) -> None:
        self.add_bank(month_start + timedelta(days=self.rng.randint(0, 3)),
                      -self.rng.choice([1_250, 1_800, 2_400]), "SERVICE CHARGES", "CHG", "fee",
                      unmatched_reason="bank_fee")
        if self.rng.random() < 0.4:
            amt = self.rng.choice([1_000_000, 2_000_000, 5_000_000])
            self.add_bank(month_start + timedelta(days=self.rng.randint(5, 25)), -amt,
                          "TFR TO DEMO RESERVE A/C", "TFR", "transfer", unmatched_reason="transfer")

    def credit_note_refund(self, month_start: date) -> None:
        cp = next(c for c in COUNTERPARTIES if c.cp_type == CpType.MERCHANT)
        net = self.rand_pence(2_000, 40_000)
        vat = pct_of(net, VAT_STANDARD_BP)
        issue = month_start + timedelta(days=self.rng.randint(0, 15))
        item = self.add_ledger(
            kind=LedgerKind.BILL_CREDIT, contact_name=cp.name, number=f"CN{self.rng.randint(1000, 9999)}",
            issue_date=issue, due_date=issue + timedelta(days=30), net_pence=net, vat_pence=vat,
            gross_pence=net + vat)
        self.add_bank(issue + timedelta(days=self.rng.randint(3, 20)), item.gross_pence,
                      f"{self.alias(cp)} REFUND {item.number}", "FPI", "credit_note_refund", [item.id])

    def decoys(self) -> None:
        merchants = [c for c in COUNTERPARTIES if c.cp_type == CpType.MERCHANT]
        for _ in range(self.cfg.n_decoy_pairs):
            a, b = self.rng.sample(merchants, 2)
            issue = self.cfg.start + timedelta(days=self.rng.randint(10, 30 * (self.cfg.months - 1)))
            net = self.rand_pence(20_000, 200_000)
            vat = pct_of(net, VAT_STANDARD_BP)
            items = []
            for cp in (a, b):
                items.append(self.add_ledger(
                    kind=LedgerKind.BILL, contact_name=cp.name, number=self.supplier_invoice_no(cp),
                    issue_date=issue, due_date=issue + timedelta(days=30), net_pence=net,
                    vat_pence=vat, gross_pence=net + vat))
            pay = issue + timedelta(days=self.rng.randint(5, 10))
            for cp, it in zip((a, b), items, strict=True):
                self.add_bank(pay + timedelta(days=self.rng.randint(0, 2)), -it.gross_pence,
                              f"{self.alias(cp)} {self.rng.choice(GENERIC_REFS)}".strip(), "FPO",
                              "decoy", [it.id])

    def retention_releases(self) -> None:
        release_day = _add_months(self.cfg.start, self.cfg.months - 1) + timedelta(days=10)
        for name, items in sorted(self.retentions_held.items()):
            cp = next(c for c in COUNTERPARTIES if c.name == name)
            due = [i for i in items if i.issue_date < release_day - timedelta(days=30)]
            if not due:
                continue
            total = sum(pct_of(i.net_pence, i.retention_rate_bp) for i in due)
            self.add_bank(release_day, -total, f"{self.alias(cp)} RETENTION RELEASE", "FPO",
                          "retention_release", [i.id for i in due])

    def hmrc_cis(self) -> None:
        for tm_start, total in sorted(self.cis_by_tax_month.items()):
            tm_end = _add_months(tm_start, 1) - timedelta(days=1)  # the 5th
            due = tm_end + timedelta(days=17)  # 22nd
            item = self.add_ledger(
                kind=LedgerKind.TAX_LIABILITY, contact_name="HM Revenue & Customs",
                number=f"CIS {tm_end:%Y-%m}", issue_date=tm_end + timedelta(days=1), due_date=due,
                net_pence=total, vat_pence=0, gross_pence=total, vat_treatment=VatTreatment.NO_VAT,
                reference="CIS deductions")
            pay = due - timedelta(days=self.rng.randint(0, 4))
            self.add_bank(pay, -total, f"HMRC CIS {tm_end:%m%y}", "FPO", "hmrc_cis", [item.id])

    # ---- finalise --------------------------------------------------------------------
    def finalise(self) -> SynthDataset:
        in_window = sorted(self.bank, key=lambda b: (b.date, b.tmp))
        in_window.sort(key=lambda b: (b.date, b.tmp))
        lines: list[BankLine] = []
        truth = GroundTruth()
        for i, pb in enumerate(in_window, start=1):
            bid = f"B{i:05d}"
            lines.append(BankLine(id=bid, account_id=self.cfg.account_id, date=pb.date,
                                  amount_pence=pb.amount_pence, description=pb.description,
                                  tx_type=pb.tx_type, source="synthetic"))
            truth.scenario[bid] = pb.scenario
            for lid in pb.ledger_ids:
                truth.links.add((bid, lid))
            if not pb.ledger_ids:
                truth.expected_unmatched[bid] = pb.unmatched_reason or pb.scenario
        oracle = {i.id: _oracle_cash_pence(i) for i in self.ledger}
        return SynthDataset(self.cfg, lines, list(self.ledger), truth,
                            self.cfg.opening_balance_pence, oracle)


def generate(cfg: SynthConfig | None = None) -> SynthDataset:
    """Build a dataset. Deterministic for a given config."""
    cfg = cfg or SynthConfig()
    b = _Builder(cfg)
    by_type: dict[CpType, list[Counterparty]] = {}
    for cp in COUNTERPARTIES:
        by_type.setdefault(cp.cp_type, []).append(cp)

    plots = [f"WREN-01/{n}" for n in range(1, 5)] + [f"HOLLY-A/{n}" for n in range(1, 4)]
    b.rng.shuffle(plots)
    for m in range(cfg.months):
        ms = _add_months(cfg.start, m)
        for cp in by_type[CpType.MERCHANT]:
            b.merchants(cp, ms)
        for t in (CpType.SUBBIE_CIS20, CpType.SUBBIE_CIS30, CpType.SUBBIE_GROSS):
            for cp in by_type[t]:
                b.subbie(cp, ms)
        for cp in by_type[CpType.PROFESSIONAL]:
            b.professional(cp, ms)
        for cp in by_type[CpType.UTILITY]:
            b.utility(cp, ms)
        for cp in by_type[CpType.OVERSEAS]:
            b.overseas(cp, ms)
        for cp in by_type[CpType.CUSTOMER_HA]:
            b.customer_ha(cp, ms)
        if m >= 1 and plots and b.rng.random() < 0.7:
            sol = b.rng.choice(by_type[CpType.BUYER_SOLICITOR])
            b.house_sale(sol, ms + timedelta(days=b.rng.randint(5, 25)), plots.pop())
        if b.rng.random() < 0.3:
            b.credit_note_refund(ms)
        b.fees_and_noise(ms)
    b.decoys()
    b.retention_releases()
    b.hmrc_cis()
    return b.finalise()


def running_balances(ds: SynthDataset) -> list[int]:
    """Balance after each bank line, for writing realistic CSVs."""
    out, bal = [], ds.opening_balance_pence
    for line in ds.bank_lines:
        bal += line.amount_pence
        out.append(bal)
    return out


# ---- date helpers ---------------------------------------------------------------------
def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, min(d.day, 28))


def _next_weekday(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _tax_month_start(d: date) -> date:
    """UK tax months run from the 6th to the 5th."""
    if d.day >= 6:
        return date(d.year, d.month, 6)
    prev = _add_months(date(d.year, d.month, 6), -1)
    return date(prev.year, prev.month, 6)


def _mangle(ref: str, rng: random.Random) -> str:
    """Damage a reference the way humans and banks do."""
    ops = [
        lambda s: s.replace("-", "").replace("/", ""),
        lambda s: s.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ-/ ").lstrip("0") or s,
        lambda s: "INV " + s,
        lambda s: s[:-1] if len(s) > 4 else s,  # typo: last digit dropped
        lambda s: s.lower(),
    ]
    return rng.choice(ops)(ref)
