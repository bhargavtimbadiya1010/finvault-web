"""Exact integer-paise monetary arithmetic and Indian INR formatting utilities.

Every monetary value in FinVault is stored as an integer number of paise
(1 INR = 100 paise). Decimal arithmetic with ROUND_HALF_UP is used strictly
at parsing boundaries to eliminate IEEE-754 floating-point drift.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.config import CURRENCY_SYMBOL

PAISE_PER_RUPEE = Decimal("100")
_CLEAN_RE = re.compile(r"[^\d.\-+]")


class MoneyParseError(ValueError):
    """Raised when a string cannot be parsed as a valid INR monetary amount."""


def parse_amount_to_paise(
    raw: str | int | float | Decimal,
    *,
    allow_negative: bool = False,
    allow_zero: bool = False,
    allow_round: bool = False,
) -> int:
    """Parse user or CSV monetary input into exact integer paise."""
    if raw is None:
        raise MoneyParseError("Amount is required.")

    if isinstance(raw, Decimal):
        dec = raw
    elif isinstance(raw, bool):
        raise MoneyParseError("Invalid amount value.")
    elif isinstance(raw, int):
        dec = Decimal(raw)
    elif isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            raise MoneyParseError("Amount must be a finite number.")
        dec = Decimal(str(raw))
    else:
        text = str(raw).strip()
        if not text:
            raise MoneyParseError("Amount is required.")
        # Handle trailing CR / DR bank statement markers carefully outside if needed
        text = text.replace("₹", "").replace("Rs.", "").replace("Rs", "").replace("INR", "")
        text = text.replace(",", "").replace(" ", "").strip()
        # Handle parentheses accounting negative format: (1,250.00)
        if text.startswith("(") and text.endswith(")"):
            text = "-" + text[1:-1].strip()
        if not re.fullmatch(r"[+-]?(\d+(\.\d*)?|\.\d+)", text):
            raise MoneyParseError(f"Invalid amount format: '{raw}'.")
        try:
            dec = Decimal(text)
        except InvalidOperation as exc:
            raise MoneyParseError(f"Invalid amount: '{raw}'.") from exc

    if not dec.is_finite():
        raise MoneyParseError("Amount must be a finite number.")

    scaled = dec * PAISE_PER_RUPEE
    if not allow_round and scaled != scaled.to_integral_value():
        raise MoneyParseError("Amount cannot have more than 2 decimal places (paise).")

    paise = int(scaled.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    if not allow_negative and paise < 0:
        raise MoneyParseError("Amount cannot be negative.")
    if not allow_zero and paise == 0:
        raise MoneyParseError("Amount must be greater than zero.")
    if abs(paise) > 999_999_999_999_99:  # ₹9.99 trillion guard
        raise MoneyParseError("Amount exceeds maximum supported limit.")

    return paise


def paise_to_decimal(paise: int) -> Decimal:
    """Convert integer paise to exact Decimal rupees."""
    return (Decimal(int(paise)) / PAISE_PER_RUPEE).quantize(Decimal("0.01"))


def paise_to_float(paise: int) -> float:
    """Convert integer paise to float ONLY for plotting libraries / ML features."""
    return float(paise_to_decimal(paise))


def format_indian_integer(n: int) -> str:
    """Format a non-negative integer using Indian numbering (xx,xx,xxx)."""
    s = str(abs(int(n)))
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def format_inr(
    paise: int,
    *,
    show_paise: bool = True,
    show_sign: bool = False,
    symbol: str = CURRENCY_SYMBOL,
) -> str:
    """Format integer paise into Indian Rupee string, e.g. ₹1,25,000.50."""
    val = int(paise)
    neg = val < 0
    abs_val = abs(val)
    rupees, rem = divmod(abs_val, 100)
    if not show_paise:
        # Round half-up to nearest rupee for clean KPI/summary displays
        if rem >= 50:
            rupees += 1
        num_str = format_indian_integer(rupees)
    else:
        num_str = f"{format_indian_integer(rupees)}.{rem:02d}"

    prefix = "-" if neg else ("+" if show_sign and val > 0 else "")
    return f"{prefix}{symbol}{num_str}"


def format_inr_compact(paise: int, *, symbol: str = CURRENCY_SYMBOL) -> str:
    """Format paise compactly for chart axes (₹850, ₹12.5K, ₹1.25L, ₹2.40Cr)."""
    val = int(paise)
    neg = val < 0
    rupees = abs(Decimal(val)) / PAISE_PER_RUPEE
    prefix = "-" if neg else ""

    if rupees >= Decimal("10000000"):  # >= 1 Crore
        scaled = (rupees / Decimal("10000000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        text = _strip_zeros(f"{scaled:.2f}") + "Cr"
    elif rupees >= Decimal("100000"):  # >= 1 Lakh
        scaled = (rupees / Decimal("100000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        text = _strip_zeros(f"{scaled:.2f}") + "L"
    elif rupees >= Decimal("1000"):  # >= 1 Thousand
        scaled = (rupees / Decimal("1000")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        text = _strip_zeros(f"{scaled:.1f}") + "K"
    else:
        text = str(int(rupees.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))

    return f"{prefix}{symbol}{text}"


def _strip_zeros(s: str) -> str:
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def safe_pct(numerator: int | Decimal, denominator: int | Decimal) -> float:
    """Compute percentage safely without ZeroDivisionError, rounded to 1 decimal."""
    den = Decimal(denominator)
    if den == 0:
        return 0.0
    num = Decimal(numerator)
    return float((num * Decimal("100") / den).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
