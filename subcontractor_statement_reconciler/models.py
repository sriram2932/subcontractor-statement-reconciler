"""Data types for the statement reconciler."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

CATEGORIES = (
    "work",
    "variation",
    "materials",
    "daywork",
    "contra",
    "retention",
    "advance",
    "other",
)

# Categories that normally reduce what is payable.
DEDUCTION_CATEGORIES = ("contra", "retention", "advance")


@dataclass(frozen=True)
class Line:
    """One line from either the statement or the certified records."""

    ref: str
    description: str
    category: str
    amount: Decimal
    line_date: date | None = None
    row: int = 0

    @property
    def normalised_ref(self) -> str:
        return normalise_ref(self.ref)


@dataclass(frozen=True)
class Payment:
    payment_date: date | None
    ref: str
    amount: Decimal
    method: str = ""
    row: int = 0


def normalise_ref(ref: str) -> str:
    """Refs match ignoring case, spaces and hyphens: S-001 equals s 001."""
    return "".join(ch for ch in ref.strip().upper() if ch.isalnum())


@dataclass
class Finding:
    """The result for one reference, or one unmatched line."""

    ref: str
    description: str
    status: str
    claimed: Decimal | None = None
    certified: Decimal | None = None
    category_claimed: str = ""
    category_certified: str = ""
    hints: list[str] = field(default_factory=list)

    @property
    def difference(self) -> Decimal | None:
        if self.claimed is None or self.certified is None:
            return None
        return self.claimed - self.certified


@dataclass
class Reconciliation:
    findings: list[Finding]
    total_claimed: Decimal
    total_certified: Decimal
    agreed_value: Decimal
    disputed_value: Decimal
    payments_total: Decimal
    tolerance: Decimal
    warnings: list[str] = field(default_factory=list)

    @property
    def difference(self) -> Decimal:
        return self.total_claimed - self.total_certified

    @property
    def outstanding_certified(self) -> Decimal:
        """Certified and not yet paid, on our records."""
        return self.total_certified - self.payments_total

    @property
    def is_clean(self) -> bool:
        return all(f.status == "agreed" for f in self.findings)

    def counts_by_status(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.status] = counts.get(finding.status, 0) + 1
        return counts
