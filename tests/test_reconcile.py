import unittest
from decimal import Decimal
from pathlib import Path

from subcontractor_statement_reconciler.load import load_lines, load_payments
from subcontractor_statement_reconciler.models import Line
from subcontractor_statement_reconciler.reconcile import (
    description_similarity,
    reconcile,
)

ROOT = Path(__file__).resolve().parent.parent


def line(ref, amount, category="work", description="Formwork"):
    return Line(ref, description, category, Decimal(amount))


def by_ref(result):
    return {f.ref: f for f in result.findings}


class MatchingTests(unittest.TestCase):
    def test_agreed(self):
        result = reconcile([line("S-001", "1000")], [line("S-001", "1000")])
        self.assertTrue(result.is_clean)
        self.assertEqual(result.agreed_value, Decimal("1000"))

    def test_ref_matching_ignores_case_and_hyphens(self):
        result = reconcile([line("s 001", "1000")], [line("S-001", "1000")])
        self.assertTrue(result.is_clean)

    def test_overclaimed(self):
        result = reconcile([line("S-001", "1200")], [line("S-001", "1000")])
        finding = result.findings[0]
        self.assertEqual(finding.status, "overclaimed")
        self.assertEqual(finding.difference, Decimal("200"))
        self.assertEqual(result.disputed_value, Decimal("200"))

    def test_underclaimed(self):
        result = reconcile([line("S-001", "900")], [line("S-001", "1000")])
        self.assertEqual(result.findings[0].status, "underclaimed")

    def test_tolerance(self):
        result = reconcile(
            [line("S-001", "1000.50")],
            [line("S-001", "1000")],
            tolerance=Decimal("1.00"),
        )
        self.assertTrue(result.is_clean)

    def test_negative_tolerance_rejected(self):
        with self.assertRaises(ValueError):
            reconcile([], [], tolerance=Decimal("-1"))

    def test_claimed_not_certified(self):
        result = reconcile([line("S-001", "1000")], [line("S-002", "500", description="Steel fixing")])
        statuses = {f.status for f in result.findings}
        self.assertIn("claimed_not_certified", statuses)
        self.assertIn("certified_not_claimed", statuses)

    def test_category_mismatch_hinted_even_when_agreed(self):
        result = reconcile(
            [line("S-001", "1000", category="daywork")],
            [line("S-001", "1000", category="work")],
        )
        self.assertEqual(result.findings[0].status, "agreed")
        self.assertTrue(any("category differs" in h for h in result.findings[0].hints))

    def test_sign_mismatch_hinted(self):
        result = reconcile(
            [line("S-001", "1000", category="contra")],
            [line("S-001", "-1000", category="contra")],
        )
        self.assertTrue(any("signs differ" in h for h in result.findings[0].hints))


class HintTests(unittest.TestCase):
    def test_retention_percentage_hint(self):
        result = reconcile([line("S-001", "10000")], [line("S-001", "9500")])
        self.assertTrue(any("retention" in h for h in result.findings[0].hints))

    def test_gst_percentage_hint(self):
        result = reconcile([line("S-001", "10000")], [line("S-001", "9100")])
        self.assertTrue(any("GST" in h for h in result.findings[0].hints))

    def test_rounding_hint(self):
        result = reconcile([line("S-001", "1000.50")], [line("S-001", "1000")])
        self.assertTrue(any("rounding" in h for h in result.findings[0].hints))

    def test_variation_hint(self):
        result = reconcile(
            [line("S-001", "1200", category="variation")],
            [line("S-001", "1000", category="variation")],
        )
        self.assertTrue(any("unapproved" in h for h in result.findings[0].hints))

    def test_materials_hint(self):
        result = reconcile(
            [line("S-001", "1200", category="materials")],
            [line("S-001", "1000", category="materials")],
        )
        self.assertTrue(any("percentage" in h for h in result.findings[0].hints))

    def test_unapproved_variation_unmatched_hint(self):
        result = reconcile(
            [line("S-001", "1200", category="variation")],
            [line("S-002", "100", description="Painting")],
        )
        finding = by_ref(result)["S-001"]
        self.assertTrue(any("not be" in h for h in finding.hints))


class DuplicateAndPossibleMatchTests(unittest.TestCase):
    def test_duplicate_in_statement_flagged_and_excluded(self):
        result = reconcile(
            [line("S-001", "1000"), line("S-001", "1000")],
            [line("S-001", "1000")],
        )
        self.assertEqual(result.total_claimed, Decimal("1000"))
        statuses = [f.status for f in result.findings]
        self.assertIn("duplicate_in_statement", statuses)
        self.assertIn("agreed", statuses)

    def test_duplicate_in_records_flagged_and_excluded(self):
        result = reconcile(
            [line("S-001", "1000")],
            [line("S-001", "1000"), line("S-001", "1000")],
        )
        self.assertEqual(result.total_certified, Decimal("1000"))
        self.assertIn(
            "duplicate_in_records", [f.status for f in result.findings]
        )

    def test_possible_match_different_ref(self):
        result = reconcile(
            [line("INV-9", "3450", category="materials",
                  description="Supply of formwork ties and spacers")],
            [line("S-011", "3450", category="materials",
                  description="Supply of formwork ties and spacers")],
        )
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(
            result.findings[0].status, "possible_match_different_ref"
        )
        self.assertFalse(result.is_clean)

    def test_unrelated_descriptions_not_paired(self):
        result = reconcile(
            [line("A-1", "100", description="Roof waterproofing membrane")],
            [line("B-1", "100", description="Lift installation works")],
        )
        self.assertEqual(len(result.findings), 2)

    def test_similarity_bounds(self):
        self.assertEqual(description_similarity("a b", "a b"), 1.0)
        self.assertEqual(description_similarity("a b", "c d"), 0.0)
        self.assertEqual(description_similarity("", "a"), 0.0)


class SampleDataTests(unittest.TestCase):
    """The sample figures the README quotes, checked exactly."""

    @classmethod
    def setUpClass(cls):
        statement = load_lines(
            ROOT / "data" / "statement.csv", "amount_claimed", "statement"
        )
        records = load_lines(
            ROOT / "data" / "certified_records.csv", "amount_certified", "records"
        )
        payments = load_payments(ROOT / "data" / "payments.csv")
        cls.result = reconcile(statement, records, payments)

    def test_totals(self):
        self.assertEqual(self.result.total_claimed, Decimal("619300.00"))
        self.assertEqual(self.result.total_certified, Decimal("418325.00"))
        self.assertEqual(self.result.difference, Decimal("200975.00"))

    def test_agreed_and_disputed(self):
        self.assertEqual(self.result.agreed_value, Decimal("207300.00"))
        self.assertEqual(self.result.disputed_value, Decimal("220175.00"))

    def test_outstanding(self):
        self.assertEqual(self.result.payments_total, Decimal("270000.00"))
        self.assertEqual(
            self.result.outstanding_certified, Decimal("148325.00")
        )

    def test_status_counts(self):
        counts = self.result.counts_by_status()
        self.assertEqual(counts["agreed"], 3)
        self.assertEqual(counts["overclaimed"], 4)
        self.assertEqual(counts["underclaimed"], 1)
        self.assertEqual(counts["claimed_not_certified"], 1)
        self.assertEqual(counts["certified_not_claimed"], 2)
        self.assertEqual(counts["possible_match_different_ref"], 1)
        self.assertEqual(counts["duplicate_in_statement"], 1)

    def test_biggest_difference_first(self):
        first = self.result.findings[0]
        self.assertEqual(first.ref, "S-008")
        self.assertEqual(first.status, "claimed_not_certified")


if __name__ == "__main__":
    unittest.main()
