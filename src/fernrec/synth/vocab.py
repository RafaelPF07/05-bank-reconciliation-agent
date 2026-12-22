"""Fictional counterparties for the synthetic generator. PLUMBING.

Every name here is invented. If a name turns out to belong to a real business, change it.
Never add real pilot suppliers, customers or people to this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class CpType(StrEnum):
    MERCHANT = "merchant"  # builders' merchant: materials, 20% VAT, no CIS
    SUBBIE_CIS20 = "subbie_cis20"  # CIS registered subcontractor, 20% deduction
    SUBBIE_CIS30 = "subbie_cis30"  # unregistered subcontractor, 30% deduction
    SUBBIE_GROSS = "subbie_gross"  # gross payment status, 0% deduction
    PROFESSIONAL = "professional"  # architect, surveyor, solicitor: 20% VAT, no CIS
    UTILITY = "utility"  # direct debit, fixed-ish monthly amount
    OVERSEAS = "overseas"  # EUR supplier, FX on payment
    CUSTOMER_HA = "customer_ha"  # housing association client paying stage payments
    BUYER_SOLICITOR = "buyer_solicitor"  # pays completion monies on a house sale


@dataclass(frozen=True)
class Counterparty:
    name: str  # legal name as it appears on invoices / in the ledger
    cp_type: CpType
    bank_aliases: tuple[str, ...]  # how the name appears on bank lines
    invoice_prefix: str  # supplier's own invoice numbering style
    typical_net_pence: tuple[int, int]  # min, max net invoice value
    materials_share: tuple[float, float] = (0.0, 0.0)  # for subbies: share of net that is materials
    retention_bp: int = 0
    tags: tuple[str, ...] = field(default_factory=tuple)


COUNTERPARTIES: tuple[Counterparty, ...] = (
    Counterparty("Kestrel Builders Merchants Ltd", CpType.MERCHANT,
                 ("KESTREL BUILDERS M", "KESTREL BLDRS MERCH", "KBM LTD"), "SI-", (8_000, 450_000)),
    Counterparty("Halden Timber Supplies Ltd", CpType.MERCHANT,
                 ("HALDEN TIMBER", "HALDEN TIMBER SUPPL"), "HT", (15_000, 300_000)),
    Counterparty("Brightwater Plumbing Supplies", CpType.MERCHANT,
                 ("BRIGHTWATER PLUMB", "BWPS"), "BW/", (5_000, 120_000)),
    Counterparty("Meridian Groundworks Ltd", CpType.SUBBIE_CIS20,
                 ("MERIDIAN GROUNDWO", "MERIDIAN GW LTD", "MGW"), "MGW-", (300_000, 1_800_000),
                 materials_share=(0.15, 0.35), retention_bp=500),
    Counterparty("Corran Electrical Services Ltd", CpType.SUBBIE_CIS20,
                 ("CORRAN ELECTRICAL", "CORRAN ELEC SVCS"), "CES", (150_000, 900_000),
                 materials_share=(0.25, 0.45), retention_bp=500),
    Counterparty("Penlow Plastering", CpType.SUBBIE_CIS30,
                 ("PENLOW PLASTERING", "D PENLOW"), "", (60_000, 300_000),
                 materials_share=(0.0, 0.1)),
    Counterparty("Tessaly Roofing Ltd", CpType.SUBBIE_GROSS,
                 ("TESSALY ROOFING", "TESSALY ROOF LTD"), "TR", (250_000, 1_200_000),
                 materials_share=(0.3, 0.5), retention_bp=300),
    Counterparty("Quillon Architects LLP", CpType.PROFESSIONAL,
                 ("QUILLON ARCHITECTS", "QUILLON ARCH LLP"), "QA", (120_000, 600_000)),
    Counterparty("Ostrander Building Surveyors", CpType.PROFESSIONAL,
                 ("OSTRANDER SURVEY", "OSTRANDER BLDG SURV"), "OBS-", (40_000, 250_000)),
    Counterparty("Wexcombe Energy Ltd", CpType.UTILITY,
                 ("WEXCOMBE ENERGY", "WEXCOMBE ENERGY DD"), "WE", (9_000, 25_000)),
    Counterparty("Lamberth Site Welfare Hire", CpType.UTILITY,
                 ("LAMBERTH HIRE", "LAMBERTH SITE WELF"), "LSW", (30_000, 30_000)),
    Counterparty("Azulejos Ribeira Lda", CpType.OVERSEAS,
                 ("AZULEJOS RIBEIRA", "AZULEJOS RIBEIRA LD"), "FT ", (150_000, 600_000)),
    Counterparty("Northmere Housing Association", CpType.CUSTOMER_HA,
                 ("NORTHMERE HOUSING", "NORTHMERE HA"), "", (2_000_000, 6_000_000),
                 retention_bp=500),
    Counterparty("Marrow & Teague Solicitors", CpType.BUYER_SOLICITOR,
                 ("MARROW & TEAGUE CLI", "MARROW TEAGUE CLIENT"), "", (28_000_000, 42_000_000)),
    Counterparty("Pellingham Law LLP", CpType.BUYER_SOLICITOR,
                 ("PELLINGHAM LAW CLIEN", "PELLINGHAM LAW"), "", (30_000_000, 45_000_000)),
)

SITES: tuple[str, ...] = ("WREN-01", "WREN-02", "HOLLY-A", "MILLRACE")

GENERIC_REFS: tuple[str, ...] = ("PAYMENT", "INVOICE", "THANK YOU", "ACCOUNT", "")
