"""Text, Markdown, JSON and CSV reports."""

import csv
import io
import json
from decimal import Decimal

from .models import Finding, Reconciliation

STATUS_LABELS = {
    "agreed": "Agreed",
    "overclaimed": "Overclaimed",
    "underclaimed": "Underclaimed",
    "claimed_not_certified": "Claimed, not certified",
    "certified_not_claimed": "Certified, not claimed",
    "possible_match_different_ref": "Possible match, different ref",
    "duplicate_in_statement": "Duplicate in statement",
    "duplicate_in_records": "Duplicate in records",
}


def money(value: Decimal | None) -> str:
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    return f"{sign}SGD {abs(value):,.2f}"


def _summary_lines(result: Reconciliation) -> list[tuple[str, str]]:
    lines = [
        ("Total claimed on statement", money(result.total_claimed)),
        ("Total certified in our records", money(result.total_certified)),
        ("Difference (claimed less certified)", money(result.difference)),
        ("Agreed value", money(result.agreed_value)),
        ("Value in dispute", money(result.disputed_value)),
    ]
    if result.payments_total:
        lines.append(("Payments made to date", money(result.payments_total)))
        lines.append(
            ("Certified and not yet paid", money(result.outstanding_certified))
        )
    return lines


def _exceptions(result: Reconciliation) -> list[Finding]:
    return [f for f in result.findings if f.status != "agreed"]


def render_text(result: Reconciliation, include_agreed: bool = True) -> str:
    out: list[str] = []
    out.append("Subcontractor statement reconciliation")
    out.append("=" * 40)
    out.append("")
    for label, value in _summary_lines(result):
        out.append(f"{label}: {value}")
    counts = result.counts_by_status()
    out.append("")
    out.append(
        "Lines: "
        + "; ".join(
            f"{STATUS_LABELS.get(status, status).lower()} {count}"
            for status, count in sorted(counts.items())
        )
    )
    if result.is_clean:
        out.append("")
        out.append("Every line agrees within tolerance. Nothing to chase.")
    exceptions = _exceptions(result)
    if exceptions:
        out.append("")
        out.append("Differences to sort out, biggest first")
        out.append("-" * 40)
        for finding in exceptions:
            out.append("")
            out.append(
                f"{finding.ref}  {STATUS_LABELS.get(finding.status, finding.status)}"
            )
            out.append(f"  {finding.description}")
            out.append(
                f"  claimed {money(finding.claimed)}   "
                f"certified {money(finding.certified)}   "
                f"difference {money(finding.difference)}"
            )
            for hint in finding.hints:
                out.append(f"  note: {hint}")
    agreed = [f for f in result.findings if f.status == "agreed"]
    if include_agreed and agreed:
        out.append("")
        out.append("Agreed lines")
        out.append("-" * 40)
        for finding in agreed:
            out.append(
                f"{finding.ref}  {finding.description}  {money(finding.certified)}"
            )
            for hint in finding.hints:
                out.append(f"  note: {hint}")
    if result.warnings:
        out.append("")
        out.append("Warnings")
        out.append("-" * 40)
        out.extend(f"- {warning}" for warning in result.warnings)
    return "\n".join(out) + "\n"


def render_markdown(result: Reconciliation, include_agreed: bool = True) -> str:
    out: list[str] = []
    out.append("# Subcontractor statement reconciliation")
    out.append("")
    out.append("| | Amount |")
    out.append("| --- | ---: |")
    for label, value in _summary_lines(result):
        out.append(f"| {label} | {value} |")
    out.append("")
    if result.is_clean:
        out.append("Every line agrees within tolerance. Nothing to chase.")
        out.append("")
    exceptions = _exceptions(result)
    if exceptions:
        out.append("## Differences to sort out")
        out.append("")
        out.append("| Ref | Status | Claimed | Certified | Difference |")
        out.append("| --- | --- | ---: | ---: | ---: |")
        for finding in exceptions:
            out.append(
                f"| {finding.ref} | "
                f"{STATUS_LABELS.get(finding.status, finding.status)} | "
                f"{money(finding.claimed)} | {money(finding.certified)} | "
                f"{money(finding.difference)} |"
            )
        out.append("")
        for finding in exceptions:
            out.append(f"### {finding.ref}: {finding.description}")
            out.append("")
            for hint in finding.hints:
                out.append(f"- {hint}")
            out.append("")
    agreed = [f for f in result.findings if f.status == "agreed"]
    if include_agreed and agreed:
        out.append("## Agreed lines")
        out.append("")
        out.append("| Ref | Description | Certified |")
        out.append("| --- | --- | ---: |")
        for finding in agreed:
            out.append(
                f"| {finding.ref} | {finding.description} | "
                f"{money(finding.certified)} |"
            )
        out.append("")
    if result.warnings:
        out.append("## Warnings")
        out.append("")
        out.extend(f"- {warning}" for warning in result.warnings)
        out.append("")
    return "\n".join(out)


def render_json(result: Reconciliation) -> str:
    payload = {
        "total_claimed": str(result.total_claimed),
        "total_certified": str(result.total_certified),
        "difference": str(result.difference),
        "agreed_value": str(result.agreed_value),
        "disputed_value": str(result.disputed_value),
        "payments_total": str(result.payments_total),
        "outstanding_certified": str(result.outstanding_certified),
        "tolerance": str(result.tolerance),
        "clean": result.is_clean,
        "counts_by_status": result.counts_by_status(),
        "warnings": result.warnings,
        "findings": [
            {
                "ref": f.ref,
                "description": f.description,
                "status": f.status,
                "claimed": str(f.claimed) if f.claimed is not None else None,
                "certified": (
                    str(f.certified) if f.certified is not None else None
                ),
                "difference": (
                    str(f.difference) if f.difference is not None else None
                ),
                "category_claimed": f.category_claimed or None,
                "category_certified": f.category_certified or None,
                "hints": f.hints,
            }
            for f in result.findings
        ],
    }
    return json.dumps(payload, indent=2) + "\n"


def render_exceptions_csv(result: Reconciliation) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["ref", "description", "status", "claimed", "certified",
         "difference", "notes"]
    )
    for finding in _exceptions(result):
        writer.writerow(
            [
                finding.ref,
                finding.description,
                finding.status,
                finding.claimed if finding.claimed is not None else "",
                finding.certified if finding.certified is not None else "",
                finding.difference if finding.difference is not None else "",
                "; ".join(finding.hints),
            ]
        )
    return buffer.getvalue()
