import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from subcontractor_statement_reconciler.load import (
    InputError,
    load_lines,
    load_payments,
    parse_date,
    parse_money,
    sign_warnings,
)
from subcontractor_statement_reconciler.models import Line


def write_csv(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".csv", delete=False, encoding="utf-8"
    )
    handle.write(text)
    handle.close()
    return Path(handle.name)


class ParseMoneyTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_money("1234.50", "x"), Decimal("1234.50"))

    def test_commas_and_dollar(self):
        self.assertEqual(parse_money("$1,234.50", "x"), Decimal("1234.50"))

    def test_sgd_prefix(self):
        self.assertEqual(parse_money("SGD 1,234.50", "x"), Decimal("1234.50"))

    def test_bracket_negative(self):
        self.assertEqual(parse_money("(1,234.50)", "x"), Decimal("-1234.50"))

    def test_negative(self):
        self.assertEqual(parse_money("-4200", "x"), Decimal("-4200.00"))

    def test_blank_rejected(self):
        with self.assertRaises(InputError):
            parse_money("", "row 2")

    def test_garbage_rejected(self):
        with self.assertRaises(InputError):
            parse_money("lots", "row 2")


class ParseDateTests(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(str(parse_date("2027-03-31", "x")), "2027-03-31")

    def test_day_month_year(self):
        self.assertEqual(str(parse_date("31/03/2027", "x")), "2027-03-31")

    def test_blank_is_none(self):
        self.assertIsNone(parse_date("", "x"))

    def test_garbage_rejected(self):
        with self.assertRaises(InputError):
            parse_date("next Friday", "x")


class LoadLinesTests(unittest.TestCase):
    def test_loads_statement(self):
        path = write_csv(
            "ref,description,category,amount_claimed,date\n"
            "S-001,Formwork,work,1000.00,2027-03-31\n"
        )
        lines = load_lines(path, "amount_claimed", "statement")
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].amount, Decimal("1000.00"))
        self.assertEqual(lines[0].row, 2)

    def test_missing_column_named(self):
        path = write_csv("ref,description,amount_claimed\nS-001,Formwork,10\n")
        with self.assertRaises(InputError) as ctx:
            load_lines(path, "amount_claimed", "statement")
        self.assertIn("category", str(ctx.exception))

    def test_unknown_category_rejected_with_row(self):
        path = write_csv(
            "ref,description,category,amount_claimed\n"
            "S-001,Formwork,stuff,1000\n"
        )
        with self.assertRaises(InputError) as ctx:
            load_lines(path, "amount_claimed", "statement")
        self.assertIn("row 2", str(ctx.exception))

    def test_blank_ref_rejected(self):
        path = write_csv(
            "ref,description,category,amount_claimed\n,Formwork,work,1000\n"
        )
        with self.assertRaises(InputError):
            load_lines(path, "amount_claimed", "statement")

    def test_missing_file_rejected(self):
        with self.assertRaises(InputError):
            load_lines(Path("/no/such/file.csv"), "amount_claimed", "statement")

    def test_blank_rows_skipped(self):
        path = write_csv(
            "ref,description,category,amount_claimed\n"
            "S-001,Formwork,work,1000\n\n"
        )
        self.assertEqual(len(load_lines(path, "amount_claimed", "s")), 1)


class LoadPaymentsTests(unittest.TestCase):
    def test_loads_payments(self):
        path = write_csv("date,ref,amount,method\n2027-03-15,PAY-01,120000,bank\n")
        payments = load_payments(path)
        self.assertEqual(payments[0].amount, Decimal("120000.00"))

    def test_negative_payment_rejected(self):
        path = write_csv("ref,amount\nPAY-01,-5\n")
        with self.assertRaises(InputError):
            load_payments(path)


class SignWarningTests(unittest.TestCase):
    def test_positive_contra_warns(self):
        line = Line("S-1", "Crane", "contra", Decimal("100"))
        self.assertEqual(len(sign_warnings([line], "statement")), 1)

    def test_negative_work_warns(self):
        line = Line("S-1", "Formwork", "work", Decimal("-100"))
        self.assertEqual(len(sign_warnings([line], "statement")), 1)

    def test_normal_signs_quiet(self):
        lines = [
            Line("S-1", "Formwork", "work", Decimal("100")),
            Line("S-2", "Crane", "contra", Decimal("-100")),
        ]
        self.assertEqual(sign_warnings(lines, "statement"), [])


if __name__ == "__main__":
    unittest.main()
