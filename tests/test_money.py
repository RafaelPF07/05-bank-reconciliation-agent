from decimal import Decimal

import pytest

from fernrec.money import format_pence, parse_pence, pct_of


@pytest.mark.parametrize(("text", "pence"), [
    ("1,234.56", 123456), ("£1,234.56", 123456), ("-12.30", -1230), ("(12.30)", -1230),
    ("12.3", 1230), ("12", 1200), ("0.01", 1), ("12.30-", -1230), (" 7.00 ", 700),
    (Decimal("1.005"), 101), (0.1, 10), (5, 500),
])
def test_parse_pence(text: object, pence: int) -> None:
    assert parse_pence(text) == pence  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", ["", "-", "abc", "1.2.3"])
def test_parse_pence_rejects(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_pence(bad)


def test_parse_pence_rejects_bool() -> None:
    with pytest.raises(TypeError):
        parse_pence(True)  # type: ignore[arg-type]


def test_format_pence() -> None:
    assert format_pence(-123456) == "-£1,234.56"
    assert format_pence(5) == "£0.05"


@pytest.mark.parametrize(("pence", "bp", "out"), [
    (10000, 2000, 2000), (12345, 2000, 2469), (12, 2000, 2), (-12345, 2000, -2469), (250, 2000, 50),
    (2, 2500, 1),  # 0.5p rounds half up
])
def test_pct_of(pence: int, bp: int, out: int) -> None:
    assert pct_of(pence, bp) == out
