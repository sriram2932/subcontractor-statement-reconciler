import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from subcontractor_statement_reconciler.cli import main
from subcontractor_statement_reconciler.models import Line
from subcontractor_statement_reconciler.reconcile import reconcile
from subcontractor_statement_reconciler.report import (
    money,
    render_exceptions_csv,
    render_json,
    render_markdown,
    render_text,
)

ROOT = Path(__file__).resolve().parent.parent
STATEMENT = str(ROOT / "data" / "statement.csv")
RECORDS = str(ROOT / "data" / "certified_records.csv")
PAYMENTS = str(ROOT / "data" / "payments.csv")


def sample_result():
    return reconcile(
        [Line("S-001", "Formwork", "work", Decimal("1200"))],
        [Line("S-001", "Formwork", "work", Decimal("1000"))],
    )


class ReportTests(unittest.TestCase):
    def test_money_format(self):
        self.assertEqual(money(Decimal("1234.5")), "SGD 1,234.50")
        self.assertEqual(money(Decimal("-1234.5")), "-SGD 1,234.50")
        self.assertEqual(money(None), "-")

    def test_text_report_names_difference(self):
        text = render_text(sample_result())
        self.assertIn("Overclaimed", text)
        self.assertIn("SGD 200.00", text)

    def test_markdown_report_has_table(self):
        text = render_markdown(sample_result())
        self.assertIn("| Ref | Status |", text)

    def test_json_report_parses(self):
        payload = json.loads(render_json(sample_result()))
        self.assertEqual(payload["difference"], "200.00")
        self.assertFalse(payload["clean"])

    def test_exceptions_csv_has_header_and_row(self):
        text = render_exceptions_csv(sample_result())
        self.assertIn("ref,description,status", text)
        self.assertIn("overclaimed", text)

    def test_clean_report_says_nothing_to_chase(self):
        result = reconcile(
            [Line("S-001", "Formwork", "work", Decimal("1000"))],
            [Line("S-001", "Formwork", "work", Decimal("1000"))],
        )
        self.assertIn("Nothing to chase", render_text(result))

    def test_no_long_dashes_in_reports(self):
        for text in (
            render_text(sample_result()),
            render_markdown(sample_result()),
            render_json(sample_result()),
        ):
            for dash in ("\\u2014", "\\u2013", "\\u2212", "\\u2015"):
                self.assertNotIn(dash, text)


class CliTests(unittest.TestCase):
    def test_sample_reconcile_exit_1(self):
        code = main(
            ["reconcile", "--statement", STATEMENT, "--records", RECORDS,
             "--payments", PAYMENTS, "--exceptions-only"]
        )
        self.assertEqual(code, 1)

    def test_summary_exit_1(self):
        code = main(
            ["summary", "--statement", STATEMENT, "--records", RECORDS]
        )
        self.assertEqual(code, 1)

    def test_exceptions_to_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "exceptions.csv"
            code = main(
                ["exceptions", "--statement", STATEMENT, "--records", RECORDS,
                 "--out", str(out)]
            )
            self.assertEqual(code, 1)
            self.assertIn("claimed_not_certified", out.read_text())

    def test_clean_files_exit_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            statement = Path(tmp) / "s.csv"
            records = Path(tmp) / "r.csv"
            statement.write_text(
                "ref,description,category,amount_claimed\n"
                "S-001,Formwork,work,1000\n"
            )
            records.write_text(
                "ref,description,category,amount_certified\n"
                "S-001,Formwork,work,1000\n"
            )
            code = main(
                ["reconcile", "--statement", str(statement),
                 "--records", str(records)]
            )
            self.assertEqual(code, 0)

    def test_bad_input_exit_2(self):
        code = main(
            ["reconcile", "--statement", "/no/such.csv", "--records", RECORDS]
        )
        self.assertEqual(code, 2)

    def test_bad_tolerance_exit_2(self):
        code = main(
            ["summary", "--statement", STATEMENT, "--records", RECORDS,
             "--tolerance", "lots"]
        )
        self.assertEqual(code, 2)

    def test_markdown_to_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.md"
            code = main(
                ["reconcile", "--statement", STATEMENT, "--records", RECORDS,
                 "--format", "markdown", "--out", str(out)]
            )
            self.assertEqual(code, 1)
            self.assertIn("SGD 619,300.00", out.read_text())


if __name__ == "__main__":
    unittest.main()
