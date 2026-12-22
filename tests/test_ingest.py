from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from fernrec.ingest.csv_bank import PRESETS, BankCsvFormat, balance_breaks, parse_bank_csv, parse_bank_rows
from fernrec.ingest.csv_ledger import parse_ledger_csv
from fernrec.ingest.ofx import parse_ofx
from fernrec.ingest.qif import parse_qif, parse_qif_text
from fernrec.synth import SynthDataset
from fernrec.synth.writers import write_all


@pytest.fixture(scope="module")
def files(ds: SynthDataset, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    return write_all(ds, tmp_path_factory.mktemp("synth"))


def _strip(line: object, *fields: str) -> object:
    return dataclasses.replace(line, **{f: "" for f in fields})  # type: ignore[type-var]


def test_csv_roundtrip(ds: SynthDataset, files: dict[str, Path]) -> None:
    parsed = parse_bank_csv(files["bank_csv"], PRESETS["synthetic"], ds.config.account_id)
    assert [_strip(x, "source") for x in parsed.lines] == [_strip(x, "source") for x in ds.bank_lines]
    assert balance_breaks(parsed, ds.opening_balance_pence) == []


def test_balance_break_detects_missing_line(ds: SynthDataset, files: dict[str, Path]) -> None:
    parsed = parse_bank_csv(files["bank_csv"], PRESETS["synthetic"], ds.config.account_id)
    gappy = dataclasses.replace(parsed, lines=parsed.lines[:5] + parsed.lines[6:],
                                balances=parsed.balances[:5] + parsed.balances[6:])
    assert balance_breaks(gappy) == [5]


def test_newest_first_statement_is_not_reported_as_broken(ds: SynthDataset, files: dict[str, Path]) -> None:
    """Many banks export the latest line first. Every row then looked like a missing line."""
    parsed = parse_bank_csv(files["bank_csv"], PRESETS["synthetic"], ds.config.account_id)
    newest_first = dataclasses.replace(parsed, lines=parsed.lines[::-1], balances=parsed.balances[::-1])
    assert balance_breaks(newest_first) == []
    gappy = dataclasses.replace(newest_first, lines=newest_first.lines[:5] + newest_first.lines[6:],
                                balances=newest_first.balances[:5] + newest_first.balances[6:])
    assert balance_breaks(gappy) == [4]  # the line above the gap


def test_csv_without_id_gets_stable_unique_ids() -> None:
    rows = [{"Date": "01/05/2026", "Description": "X", "Amount": "-1.00"}] * 2
    a = parse_bank_rows(rows, PRESETS["single_amount"], "ACC").lines
    b = parse_bank_rows(rows, PRESETS["single_amount"], "ACC").lines
    assert a[0].id != a[1].id
    assert [x.id for x in a] == [x.id for x in b]


def test_csv_day_first_dates() -> None:
    rows = [{"Date": "03/04/2026", "Description": "X", "Amount": "1"}]
    (line,) = parse_bank_rows(rows, PRESETS["single_amount"], "A").lines
    assert (line.date.month, line.date.day) == (4, 3)


def test_csv_rejects_both_columns() -> None:
    rows = [{"Date": "01/05/2026", "Description": "X", "Paid out": "1", "Paid in": "1"}]
    with pytest.raises(ValueError, match="both"):
        parse_bank_rows(rows, BankCsvFormat(type_col=None, balance_col=None), "A")


def test_ledger_roundtrip(ds: SynthDataset, files: dict[str, Path]) -> None:
    assert parse_ledger_csv(files["ledger_csv"]) == ds.ledger_items


def test_ofx_roundtrip(ds: SynthDataset, files: dict[str, Path]) -> None:
    lines = parse_ofx(files["bank_ofx"], ds.config.account_id)
    assert len(lines) == len(ds.bank_lines)
    for got, want in zip(lines, ds.bank_lines, strict=True):
        assert (got.id, got.date, got.amount_pence, got.description) == (
            want.id, want.date, want.amount_pence, want.description)


def test_qif_roundtrip(ds: SynthDataset, files: dict[str, Path]) -> None:
    lines = parse_qif(files["bank_qif"], ds.config.account_id)
    assert [(x.date, x.amount_pence, x.description) for x in lines] == [
        (x.date, x.amount_pence, x.description) for x in ds.bank_lines]


def test_qif_minimal() -> None:
    text = "!Type:Bank\nD31/12/2026\nT-1,234.50\nPSOME PAYEE\nMmemo\n^\n"
    (line,) = parse_qif_text(text, "A")
    assert line.amount_pence == -123450
    assert line.description == "SOME PAYEE memo"
