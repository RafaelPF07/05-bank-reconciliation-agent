"""Core tests: normalisation and expected cash. Remove the xfail marker once implemented."""

from __future__ import annotations

import pytest

from fernrec.match.expected import cis_deduction_pence, expected_amounts, expected_cash_pence, retention_pence
from fernrec.match.normalise import extract_reference_tokens, normalise_name, normalise_reference
from fernrec.models import LedgerKind
from fernrec.synth import SynthDataset

pytestmark = [pytest.mark.core, pytest.mark.xfail(reason="core: not implemented yet", strict=False)]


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
