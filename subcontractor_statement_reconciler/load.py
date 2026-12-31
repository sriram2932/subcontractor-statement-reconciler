"""CSV loading and validation.

Amounts can be written the way spreadsheets write them: 1234.50,
1,234.50, $1,234.50, SGD 1,234.50, -1,234.50, or (1,234.50) for a
negative. Bad rows stop the run and name the row, because a
reconciliation built on a silently dropped line is worse than none.
"""

import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import CATEGORIES, DEDUCTION_CATEGORIES, Line, Payment


class InputError(ValueError):
    """Raised when an input file cannot be trusted."""


def parse_money(raw: str, where: str) -> Decimal:
    text = (raw or "").strip()
    if not text:
        raise InputError(f"{where}: amount is blank")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    text = re.sub(r"^(SGD|sgd|\$)\s*", "", text)
    text = text.replace(",", "").replace(" ", "")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise InputError(f"{where}: cannot read amount {raw!r}") from None
    if negative:
        value = -abs(value)
    return value.quantize(Decimal("0.01"))


def parse_date(raw: str, where: str) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise InputError(f"{where}: cannot read date {raw!r}, use YYYY-MM-DD")


def _read_rows(path: Path, required: set[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise InputError(f"file not found: {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise InputError(f"{path.name}: file is empty")
        headers = {(h or "").strip().lower() for h in reader.fieldnames}
        missing = required - headers
        if missing:
            raise InputError(
                f"{path.name}: missing column(s): {', '.join(sorted(missing))}"
            )
        rows = []
        for raw in reader:
            row = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in raw.items()
                if k is not None
            }
            if any(row.values()):
                rows.append(row)
    if not rows:
        raise InputError(f"{path.name}: no data rows")
    return rows


def load_lines(path: Path, amount_column: str, label: str) -> list[Line]:
    """Load statement lines (amount_claimed) or certified lines."""
    rows = _read_rows(path, {"ref", "description", "category", amount_column})
    lines: list[Line] = []
    for index, row in enumerate(rows, start=2):
        where = f"{label} row {index}"
        ref = row["ref"]
        if not ref:
            raise InputError(f"{where}: ref is blank")
        if not row["description"]:
            raise InputError(f"{where}: description is blank")
        category = row["category"].lower()
        if category not in CATEGORIES:
            raise InputError(
                f"{where}: unknown category {row['category']!r}, "
                f"use one of {', '.join(CATEGORIES)}"
            )
        lines.append(
            Line(
                ref=ref,
                description=row["description"],
                category=category,
                amount=parse_money(row[amount_column], where),
                line_date=parse_date(row.get("date", ""), where),
                row=index,
            )
        )
    return lines


def load_payments(path: Path) -> list[Payment]:
    rows = _read_rows(path, {"ref", "amount"})
    payments: list[Payment] = []
    for index, row in enumerate(rows, start=2):
        where = f"payments row {index}"
        amount = parse_money(row["amount"], where)
        if amount < 0:
            raise InputError(f"{where}: payment amount is negative")
        payments.append(
            Payment(
                payment_date=parse_date(row.get("date", ""), where),
                ref=row["ref"],
                amount=amount,
                method=row.get("method", ""),
                row=index,
            )
        )
    return payments


def sign_warnings(lines: list[Line], label: str) -> list[str]:
    """Deductions should be negative and work should be positive.

    These are warnings, not errors. A contra reversal is a real thing,
    but somebody should look at it before the statement goes out.
    """
    warnings: list[str] = []
    for line in lines:
        if line.category in DEDUCTION_CATEGORIES and line.amount > 0:
            warnings.append(
                f"{label} {line.ref}: {line.category} is positive "
                f"({line.amount}), deductions are normally negative"
            )
        if line.category not in DEDUCTION_CATEGORIES and line.amount < 0:
            warnings.append(
                f"{label} {line.ref}: {line.category} is negative "
                f"({line.amount}), check the sign"
            )
    return warnings
