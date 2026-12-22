from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "check_private_data", Path(__file__).resolve().parents[1] / "scripts" / "check_private_data.py")
assert _spec and _spec.loader
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)


@pytest.mark.parametrize("path", [
    "data/private/statement.csv", "data/raw/client_bank_2026.csv", "exports/ledger.xlsx", "bank.ofx",
    ".env", ".env.local", "data/private/xero_token.json",
])
def test_blocked_paths(path: str) -> None:
    assert chk.path_problems(path)


@pytest.mark.parametrize("path", [
    "tests/fixtures/sample.csv", "data/synthetic/bank.csv", "src/fernrec/money.py", ".env.example",
    "data/README.md",
])
def test_allowed_paths(path: str) -> None:
    assert chk.path_problems(path) == []


# Placeholder values, split so this file does not trip the check it tests.
@pytest.mark.parametrize("text", [
    "Sort code 12-34-56 account 1234" + "5678",
    "IBAN GB29 " + "NWBK 6016 1331 9268 19",
    "UTR: 12345" + "67890",
])
def test_blocked_content(text: str) -> None:
    assert chk.content_problems(text)


def test_clean_content() -> None:
    assert chk.content_problems("MERIDIAN GROUNDWO MGW-00123 paid 2026-05-01") == []
