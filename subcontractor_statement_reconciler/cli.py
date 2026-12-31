"""Command line interface.

Exit codes: 0 when every line agrees, 1 when there are differences
to sort out, 2 when an input file cannot be trusted.
"""

import argparse
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .load import InputError, load_lines, load_payments
from .reconcile import reconcile
from .report import (
    money,
    render_exceptions_csv,
    render_json,
    render_markdown,
    render_text,
)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--statement", required=True, help="subcontractor statement CSV"
    )
    parser.add_argument(
        "--records", required=True, help="certified records CSV"
    )
    parser.add_argument(
        "--payments", help="optional payments CSV, for the outstanding figure"
    )
    parser.add_argument(
        "--tolerance",
        default="0.01",
        help="amounts within this many dollars count as agreed (default 0.01)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subcontractor-statement-reconciler",
        description=(
            "Reconcile a subcontractor statement against certified "
            "records and flag every difference with a likely reason."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    report = sub.add_parser("reconcile", help="full reconciliation report")
    _add_common(report)
    report.add_argument(
        "--format", choices=("text", "markdown", "json"), default="text"
    )
    report.add_argument("--out", help="write the report to this file")
    report.add_argument(
        "--exceptions-only",
        action="store_true",
        help="leave agreed lines out of the report",
    )

    summary = sub.add_parser("summary", help="totals only, a few lines")
    _add_common(summary)

    exceptions = sub.add_parser(
        "exceptions", help="differences only, as CSV to send back"
    )
    _add_common(exceptions)
    exceptions.add_argument("--out", help="write the CSV to this file")
    return parser


def _run(args: argparse.Namespace) -> int:
    try:
        tolerance = Decimal(args.tolerance)
    except InvalidOperation:
        print(f"error: cannot read tolerance {args.tolerance!r}", file=sys.stderr)
        return 2
    if tolerance < 0:
        print("error: tolerance cannot be negative", file=sys.stderr)
        return 2
    try:
        statement = load_lines(
            Path(args.statement), "amount_claimed", "statement"
        )
        records = load_lines(Path(args.records), "amount_certified", "records")
        payments = load_payments(Path(args.payments)) if args.payments else []
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    result = reconcile(statement, records, payments, tolerance)

    if args.command == "summary":
        print(f"Total claimed:    {money(result.total_claimed)}")
        print(f"Total certified:  {money(result.total_certified)}")
        print(f"Difference:       {money(result.difference)}")
        print(f"Agreed value:     {money(result.agreed_value)}")
        print(f"Value in dispute: {money(result.disputed_value)}")
        if payments:
            print(f"Payments made:    {money(result.payments_total)}")
            print(f"Certified unpaid: {money(result.outstanding_certified)}")
        counts = result.counts_by_status()
        print(
            "Lines: "
            + ", ".join(f"{status} {count}" for status, count in sorted(counts.items()))
        )
    elif args.command == "exceptions":
        text = render_exceptions_csv(result)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            sys.stdout.write(text)
    else:
        if args.format == "markdown":
            text = render_markdown(result, not args.exceptions_only)
        elif args.format == "json":
            text = render_json(result)
        else:
            text = render_text(result, not args.exceptions_only)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            sys.stdout.write(text)

    return 0 if result.is_clean else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
