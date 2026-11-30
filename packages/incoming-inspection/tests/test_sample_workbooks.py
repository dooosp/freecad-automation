import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from incoming_inspection.cli import main


FIXTURES = Path(__file__).parent / "fixtures"


class PublishedWorkbookTests(unittest.TestCase):
    def test_documented_workbooks_keep_original_bytes_and_excel_rows(self):
        cases = [
            ("grouped", "supplier-grouped.synthetic.mapping.json", "측정 기록", 3, 2,
             [("in_tolerance", [6]), ("out_of_tolerance", [8]), ("cannot_evaluate", [10])]),
            ("inch", "supplier-b.json", "Readings", 6, 1,
             [("in_tolerance", [7]), ("out_of_tolerance", [11]), ("missing", [])]),
        ]
        with TemporaryDirectory() as temp:
            for layout, mapping, sheet, first, depth, expected in cases:
                with self.subTest(layout=layout):
                    original = FIXTURES / f"supplier-{layout}.synthetic.xlsx"
                    out = Path(temp) / layout
                    rc = main([
                        "review", "--requirements", str(FIXTURES / "requirements.json"),
                        "--mapping", str(FIXTURES / mapping), "--measurements", str(original),
                        "--sheet", sheet, "--header-row", str(first), "--header-depth", str(depth),
                        "--supplier", "SYN", "--lot", "L42", "--out", str(out),
                    ])
                    self.assertEqual(rc, 0)
                    self.assertEqual((out / "inputs/measurements.xlsx").read_bytes(), original.read_bytes())
                    review = json.loads((out / "review.json").read_bytes())
                    self.assertEqual(review["source"]["worksheet"]["sheet"], sheet)
                    self.assertEqual([(r["computed_result"], r["source_rows"]) for r in review["results"]], expected)
