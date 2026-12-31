"""Matching statement lines against certified records.

Matching is by reference first, ignoring case, spaces and hyphens.
Lines left over on both sides are then compared by description. A
close description under a different reference is reported as a
possible match, never quietly reconciled, because two similar lines
of formwork are not automatically the same line of formwork.

Duplicate references on either side are flagged and left out of the
totals. Counting a duplicated line twice would make the difference
look bigger than the real argument.
"""

import re
from decimal import Decimal

from .load import sign_warnings
from .models import Finding, Line, Payment, Reconciliation

CENT = Decimal("0.01")
RETENTION_RATES = (Decimal("0.05"), Decimal("0.10"))
GST_RATE = Decimal("0.09")


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def description_similarity(a: str, b: str) -> float:
    """Jaccard similarity of the words in two descriptions."""
    left, right = _tokens(a), _tokens(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _split_duplicates(
    lines: list[Line], side: str
) -> tuple[dict[str, Line], list[Finding]]:
    seen: dict[str, Line] = {}
    duplicates: list[Finding] = []
    for line in lines:
        key = line.normalised_ref
        if key in seen:
            duplicates.append(
                Finding(
                    ref=line.ref,
                    description=line.description,
                    status=f"duplicate_in_{side}",
                    claimed=line.amount if side == "statement" else None,
                    certified=line.amount if side == "records" else None,
                    hints=[
                        f"reference {line.ref} appears more than once in the "
                        f"{side}; this copy (row {line.row}) is left out of "
                        "the totals"
                    ],
                )
            )
        else:
            seen[key] = line
    return seen, duplicates


def _difference_hints(claimed: Line, certified: Line, diff: Decimal) -> list[str]:
    hints: list[str] = []
    if claimed.category != certified.category:
        hints.append(
            f"category differs: statement says {claimed.category}, "
            f"records say {certified.category}"
        )
    if claimed.amount != 0 and certified.amount != 0:
        if (claimed.amount < 0) != (certified.amount < 0):
            hints.append("signs differ, one side has this as a deduction")
    # A difference that is a clean percentage of the claimed amount
    # usually has a plain cause. Name the likely one.
    base = abs(claimed.amount)
    if base > 0:
        for rate in RETENTION_RATES:
            if abs(abs(diff) - (base * rate).quantize(CENT)) <= CENT:
                hints.append(
                    f"difference is {int(rate * 100)} percent of the claimed "
                    "amount, which looks like retention treated differently "
                    "on the two sides"
                )
        if abs(abs(diff) - (base * GST_RATE).quantize(CENT)) <= CENT:
            hints.append(
                "difference is 9 percent of the claimed amount, which looks "
                "like GST included on one side only"
            )
    if abs(diff) <= Decimal("1.00"):
        hints.append("difference is a dollar or less, likely rounding")
    if claimed.category == "variation" and diff > 0:
        hints.append(
            "variation claimed above the certified figure; check the "
            "approved amount and whether part is still unapproved"
        )
    if claimed.category == "materials" and diff > 0:
        hints.append(
            "materials on site are often certified at a percentage of "
            "invoice value; check the percentage used"
        )
    if claimed.category == "contra" and diff > 0:
        hints.append(
            "contra deducted in our records is larger than the statement "
            "allows; send the subcontractor the contra backup"
        )
    return hints


def _unmatched_hints(line: Line, side: str) -> list[str]:
    if side == "statement":
        if line.category == "variation":
            return [
                "claimed but not certified; the variation may not be "
                "approved yet, or it was certified under another reference"
            ]
        if line.category in ("contra", "retention"):
            return [
                "deduction on the statement with no matching record; "
                "check whether we deducted it under another reference"
            ]
        return [
            "claimed but not certified; it may not be measured yet, or "
            "it sits in the next certificate"
        ]
    if line.category == "variation":
        return [
            "certified but not claimed; the subcontractor may have left "
            "an approved variation off the statement"
        ]
    if line.category in ("contra", "retention", "advance"):
        return [
            "deduction in our records that the statement does not show; "
            "the subcontractor may not have seen the backup yet"
        ]
    return [
        "certified but not claimed; check the statement covers the "
        "same period as our records"
    ]


def reconcile(
    statement: list[Line],
    records: list[Line],
    payments: list[Payment] | None = None,
    tolerance: Decimal = CENT,
) -> Reconciliation:
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")
    payments = payments or []
    claimed_by_ref, dup_claimed = _split_duplicates(statement, "statement")
    certified_by_ref, dup_certified = _split_duplicates(records, "records")

    findings: list[Finding] = []
    agreed_value = Decimal("0.00")
    disputed_value = Decimal("0.00")

    for key in sorted(claimed_by_ref.keys() & certified_by_ref.keys()):
        claimed = claimed_by_ref[key]
        certified = certified_by_ref[key]
        diff = claimed.amount - certified.amount
        if abs(diff) <= tolerance:
            status = "agreed"
            agreed_value += certified.amount
            hints = []
            if claimed.category != certified.category:
                hints.append(
                    f"amounts agree but category differs: statement says "
                    f"{claimed.category}, records say {certified.category}"
                )
        elif diff > 0:
            status = "overclaimed"
            disputed_value += diff
            hints = _difference_hints(claimed, certified, diff)
        else:
            status = "underclaimed"
            disputed_value += -diff
            hints = _difference_hints(claimed, certified, diff)
        findings.append(
            Finding(
                ref=claimed.ref,
                description=claimed.description,
                status=status,
                claimed=claimed.amount,
                certified=certified.amount,
                category_claimed=claimed.category,
                category_certified=certified.category,
                hints=hints,
            )
        )

    only_claimed = {
        k: v for k, v in claimed_by_ref.items() if k not in certified_by_ref
    }
    only_certified = {
        k: v for k, v in certified_by_ref.items() if k not in claimed_by_ref
    }

    # Possible matches under different references. Best pair first,
    # each line used once, and the pair stays an exception to confirm.
    pairs: list[tuple[float, str, str]] = []
    for c_key, c_line in only_claimed.items():
        for r_key, r_line in only_certified.items():
            score = description_similarity(c_line.description, r_line.description)
            if score >= 0.6:
                pairs.append((score, c_key, r_key))
    pairs.sort(reverse=True)
    used_claimed: set[str] = set()
    used_certified: set[str] = set()
    for score, c_key, r_key in pairs:
        if c_key in used_claimed or r_key in used_certified:
            continue
        used_claimed.add(c_key)
        used_certified.add(r_key)
        claimed = only_claimed[c_key]
        certified = only_certified[r_key]
        diff = claimed.amount - certified.amount
        hints = [
            f"descriptions match closely ({score:.0%} of words shared) but "
            f"the references differ: statement {claimed.ref}, records "
            f"{certified.ref}; confirm it is the same line before "
            "treating it as reconciled"
        ]
        if abs(diff) > tolerance:
            hints.extend(_difference_hints(claimed, certified, diff))
            disputed_value += abs(diff)
        findings.append(
            Finding(
                ref=claimed.ref,
                description=claimed.description,
                status="possible_match_different_ref",
                claimed=claimed.amount,
                certified=certified.amount,
                category_claimed=claimed.category,
                category_certified=certified.category,
                hints=hints,
            )
        )

    for key in sorted(only_claimed.keys() - used_claimed):
        line = only_claimed[key]
        disputed_value += abs(line.amount)
        findings.append(
            Finding(
                ref=line.ref,
                description=line.description,
                status="claimed_not_certified",
                claimed=line.amount,
                category_claimed=line.category,
                hints=_unmatched_hints(line, "statement"),
            )
        )
    for key in sorted(only_certified.keys() - used_certified):
        line = only_certified[key]
        disputed_value += abs(line.amount)
        findings.append(
            Finding(
                ref=line.ref,
                description=line.description,
                status="certified_not_claimed",
                certified=line.amount,
                category_certified=line.category,
                hints=_unmatched_hints(line, "records"),
            )
        )

    findings.extend(dup_claimed)
    findings.extend(dup_certified)

    def magnitude(finding: Finding) -> Decimal:
        if finding.status.startswith("duplicate"):
            return Decimal(0)
        if finding.difference is not None:
            return abs(finding.difference)
        amount = finding.claimed
        if amount is None:
            amount = finding.certified
        return abs(amount) if amount is not None else Decimal(0)

    # Exceptions first, biggest amount in dispute first, agreed last.
    findings.sort(
        key=lambda f: (f.status == "agreed", -magnitude(f), f.ref)
    )

    return Reconciliation(
        findings=findings,
        total_claimed=sum(
            (line.amount for line in claimed_by_ref.values()), Decimal("0.00")
        ),
        total_certified=sum(
            (line.amount for line in certified_by_ref.values()), Decimal("0.00")
        ),
        agreed_value=agreed_value,
        disputed_value=disputed_value,
        payments_total=sum((p.amount for p in payments), Decimal("0.00")),
        tolerance=tolerance,
        warnings=sign_warnings(statement, "statement")
        + sign_warnings(records, "records"),
    )
