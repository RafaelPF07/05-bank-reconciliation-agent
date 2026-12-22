"""Money helpers. PLUMBING.

All money in fernrec is an integer number of pence (or minor units of the item's
currency). Never use float for money. Parsing goes through Decimal.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_CURRENCY_SYMBOLS = "£$€"


def parse_pence(text: str | int | float | Decimal) -> int:
    """Parse a human or CSV amount into integer pence.

    Accepts "1,234.56", "£1,234.56", "-12.30", "(12.30)" (accounting negative),
    "12.3", "12", Decimal("1.005") (rounded half-up to 101 pence).

    Floats are accepted only because some libraries hand them out; they are converted via
    str() first so 0.1 becomes "0.1", not 0.1000000000000000055.
    """
    if isinstance(text, bool):
        raise TypeError("bool is not money")
    if isinstance(text, int):
        return text * 100
    if isinstance(text, float):
        text = str(text)
    if isinstance(text, Decimal):
        value = text
    else:
        s = text.strip().replace(",", "").replace(" ", "")
        for sym in _CURRENCY_SYMBOLS:
            s = s.replace(sym, "")
        negative = False
        if s.startswith("(") and s.endswith(")"):
            negative = True
            s = s[1:-1]
        if s.endswith("-"):  # some bank exports put the sign at the end
            negative = True
            s = s[:-1]
        if s in ("", "-"):
            raise ValueError(f"empty amount: {text!r}")
        try:
            value = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f"not an amount: {text!r}") from exc
        if negative:
            value = -value
    pence = (value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(pence)


def format_pence(pence: int, symbol: str = "£") -> str:
    """Format pence as a string, e.g. -123456 -> '-£1,234.56'."""
    sign = "-" if pence < 0 else ""
    p = abs(pence)
    return f"{sign}{symbol}{p // 100:,}.{p % 100:02d}"


def pct_of(pence: int, basis_points: int) -> int:
    """Return basis_points/10000 of pence, rounded half-up away from zero.

    20% is 2000 basis points. Use for VAT, CIS and retention calculations so that the
    rounding rule lives in one place. Rounding convention for each tax is a domain
    question (see CLAUDE.md, pitfalls); this helper only does arithmetic.
    """
    num = abs(pence) * basis_points
    q, r = divmod(num, 10_000)
    if r * 2 >= 10_000:
        q += 1
    return q if pence >= 0 else -q
