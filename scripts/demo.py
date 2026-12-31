"""Regenerate the example reports from the sample data."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from subcontractor_statement_reconciler.load import load_lines, load_payments
from subcontractor_statement_reconciler.reconcile import reconcile
from subcontractor_statement_reconciler.report import (
    render_exceptions_csv,
    render_json,
    render_markdown,
    render_text,
)


def main() -> int:
    statement = load_lines(ROOT / "data" / "statement.csv", "amount_claimed", "statement")
    records = load_lines(
        ROOT / "data" / "certified_records.csv", "amount_certified", "records"
    )
    payments = load_payments(ROOT / "data" / "payments.csv")
    result = reconcile(statement, records, payments)
    examples = ROOT / "examples"
    examples.mkdir(exist_ok=True)
    (examples / "reconciliation.txt").write_text(render_text(result), encoding="utf-8")
    (examples / "reconciliation.md").write_text(
        render_markdown(result), encoding="utf-8"
    )
    (examples / "reconciliation.json").write_text(render_json(result), encoding="utf-8")
    (examples / "exceptions.csv").write_text(
        render_exceptions_csv(result), encoding="utf-8"
    )
    print(render_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
