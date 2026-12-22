"""Core tests: normalisation and expected cash."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date

import pytest

from fernrec.match.expected import cis_deduction_pence, expected_amounts, expected_cash_pence, retention_pence
from fernrec.match.normalise import extract_reference_tokens, normalise_name, normalise_reference
from fernrec.models import LedgerItem, LedgerKind, VatTreatment
from fernrec.synth import SynthDataset

pytestmark = pytest.mark.core


@pytest.mark.parametrize(("a", "b"), [
    ("Meridian Groundworks Ltd", "MERIDIAN GROUNDWORKS LIMITED"),
    ("Quillon Architects LLP", "QUILLON ARCHITECTS"),
    ("Azulejos Ribeira Lda", "AZULEJOS RIBEIRA"),
    ("  corran   electrical services ltd. ", "CORRAN ELECTRICAL SERVICES"),
])
def test_normalise_name_equal(a: str, b: str) -> None:
    assert normalise_name(a) == normalise_name(b)


def test_normalise_name_keeps_ampersand_meaning() -> None:
    assert normalise_name("Marrow & Teague Solicitors") == normalise_name("Marrow and Teague Solicitors")


@pytest.mark.parametrize(("a", "b"), [
    ("MGW-00123", "MGW123"), ("INV-0012", "inv 0012"), ("BW/4471", "BW4471"), ("SI-04471", "si4471"),
])
def test_normalise_reference_equal(a: str, b: str) -> None:
    assert normalise_reference(a) == normalise_reference(b)


def test_normalise_reference_distinguishes() -> None:
    assert normalise_reference("MGW-00123") != normalise_reference("MGW-00124")


def test_extract_reference_tokens() -> None:
    toks = extract_reference_tokens("CORRAN ELECTRICAL CES4471 PAYMENT")
    assert normalise_reference("CES4471") in toks
    assert not any(t.isalpha() for t in toks)


def test_expected_cash_matches_oracle(ds: SynthDataset) -> None:
    """Your formula vs the generator's private oracle, on every ledger item."""
    wrong = [(i.id, expected_cash_pence(i), ds.oracle_cash[i.id]) for i in ds.ledger_items
             if expected_cash_pence(i) != ds.oracle_cash[i.id]]
    assert wrong == []


def test_cis_never_on_vat_or_materials(ds: SynthDataset) -> None:
    for i in ds.ledger_items:
        if i.cis_rate_bp:
            assert cis_deduction_pence(i) * 10_000 <= (i.net_pence - i.cis_materials_pence) * i.cis_rate_bp + 5_000
        else:
            assert cis_deduction_pence(i) == 0


def test_retention_only_when_rate(ds: SynthDataset) -> None:
    for i in ds.ledger_items:
        assert (retention_pence(i) > 0) == (i.retention_rate_bp > 0)


def test_expected_amounts_include_gross_and_retention(ds: SynthDataset) -> None:
    item = next(i for i in ds.ledger_items if i.retention_rate_bp and i.kind == LedgerKind.BILL)
    amounts = {a for _, a in expected_amounts(item)}
    assert expected_cash_pence(item) in amounts
    assert retention_pence(item) in amounts


# ---- hand-computed examples ---------------------------------------------------------------
WORKED = LedgerItem(  # the CLAUDE.md section 4 example: labour 7,500 + materials 2,500
    id="W1", kind=LedgerKind.BILL, contact_name="Example Groundworks Ltd", number="EG-0001",
    issue_date=date(2026, 5, 1), due_date=date(2026, 5, 15), net_pence=1_000_000, vat_pence=0,
    gross_pence=1_000_000, vat_treatment=VatTreatment.REVERSE_CHARGE, cis_rate_bp=2000,
    cis_materials_pence=250_000, retention_rate_bp=500)


def test_worked_example_reverse_charge() -> None:
    assert cis_deduction_pence(WORKED) == 150_000
    assert retention_pence(WORKED) == 50_000
    assert expected_cash_pence(WORKED) == 800_000
    assert expected_cash_pence(WORKED, include_retention=False) == 850_000
    assert expected_amounts(WORKED) == [("cash_after_cis_and_retention", 800_000), ("cash_after_cis", 850_000),
                                        ("gross", 1_000_000), ("retention_only", 50_000)]


def test_worked_example_end_user_vat_charged() -> None:
    item = replace(WORKED, vat_pence=200_000, gross_pence=1_200_000, vat_treatment=VatTreatment.STANDARD)
    assert cis_deduction_pence(item) == 150_000  # VAT does not change the CIS base
    assert expected_cash_pence(item) == 1_000_000


def test_only_the_release_is_plausible_once_cash_is_paid() -> None:
    assert expected_amounts(replace(WORKED, amount_due_pence=50_000)) == [("retention_only", 50_000)]


def test_part_paid_bill_offers_its_outstanding_balance() -> None:
    plain = replace(WORKED, cis_rate_bp=None, cis_materials_pence=0, retention_rate_bp=0)
    assert expected_amounts(plain) == [("gross", 1_000_000)]
    assert expected_amounts(replace(plain, amount_due_pence=400_000)) == [("outstanding", 400_000)]


def test_materials_above_net_clamps_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    bad = replace(WORKED, cis_materials_pence=1_000_001)
    with caplog.at_level(logging.WARNING):
        assert cis_deduction_pence(bad) == 0
    assert "W1" in caplog.text


@pytest.mark.parametrize(("raw", "expected"), [
    ("MARROW & TEAGUE CLIENT A/C", "MARROW & TEAGUE"),
    ("J. Smith & Co. Ltd", "J SMITH"),
    ("Construções São João, Lda", "CONSTRUCOES SAO JOAO"),
    ("O'Neill Scaffolding", "ONEILL SCAFFOLDING"),
    ("Client Co Ltd", "CLIENT CO LTD"),  # nothing would be left, so keep it all
    ("Coastal Cladding", "COASTAL CLADDING"),  # CO is dropped as a word, not as a prefix
])
def test_normalise_name_by_hand(raw: str, expected: str) -> None:
    assert normalise_name(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [
    ("INV SI-04472", "SI4472"), ("Invoice No. 0012", "12"), ("FT 5211", "FT5211"), ("3549", "3549"),
    ("REFURB12", "REFURB12"),  # REF is only a prefix when a separator or digit follows
    ("CES1070", "CES1070"), ("0", "0"),
])
def test_normalise_reference_by_hand(raw: str, expected: str) -> None:
    assert normalise_reference(raw) == expected


def test_reference_with_a_space_is_one_token() -> None:
    assert extract_reference_tokens("AZULEJOS RIBEIRA FT 5211") >= {"FT5211", "5211"}
    assert extract_reference_tokens("SERVICE CHARGES") == set()
