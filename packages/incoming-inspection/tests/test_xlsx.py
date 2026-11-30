"""Review two different synthetic, unmodified supplier layouts through the public CLI."""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from incoming_inspection.cli import main
from incoming_inspection.diff import compare_reviews
from incoming_inspection.ingest import load_measurement_sample, load_workbook_measurements
from incoming_inspection.xlsx import read_worksheet
from xlsx_fixture import make_workbook


BASE = Path(__file__).parent / "fixtures"
KR = {"part": "부품", "revision": "개정", "lot": "로트", "characteristic": "검사항목", "sample": "표본",
      "value": "실측(mm)", "supplier_result": "판정"}
EN = {"part": "Identification / Part", "revision": "Identification / Rev", "lot": "Identification / Lot",
      "characteristic": "Test ID", "sample": "Sample", "value": "Measurement / Reading",
      "unit": "Measurement / Unit", "supplier": "Vendor"}


def korean():
    return ("검사", {
        1: {"A": "가상 검사 성적서"},
        3: dict(zip("ABCDEFG", KR.values())),
        5: {"A": "BRACKET-01", "B": "B", "C": "L42", "D": "H1", "E": "S1", "F": ("n", "10.10", "1"), "G": "합격"},
        8: {"D": "H1", "E": "S2", "F": ("n", "10.100000000000000001", "1"), "G": "합격"},
    }, ["A1:G1", "A5:A8", "B5:B8", "C5:C8"])


def english():
    return ("Inspection", {
        2: {"B": "Identification", "E": "Test ID", "F": "Sample", "G": "Measurement", "J": "Vendor"},
        3: {"B": "Part", "C": "Rev", "D": "Lot", "G": "Reading", "H": "Unit"},
        6: {"B": ("s", "0"), "C": "B", "D": "L42", "E": "H1", "F": "S1", "G": ("n", "0.3937", "3"), "H": "in", "J": "A"},
        7: {"B": ("s", "0"), "C": "B", "D": "L42", "E": "H1", "F": "S2", "G": ("n", "0.4020"), "H": "inch", "J": "A"},
    }, ["B2:D2", "E2:E3", "F2:F3", "G2:H2", "J2:J3"])


class XlsxTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def invoke(self, *args):
        messages = io.StringIO()
        with redirect_stderr(messages), redirect_stdout(messages):
            code = main(list(map(str, args)))
        return code, messages.getvalue()

    def review(self, data, mapping, name="run", *options):
        inp = self.root / (name + ".xlsx")
        inp.write_bytes(data)
        mp = self.root / (name + "-mapping.json")
        mp.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
        folder = self.root / name
        code, text = self.invoke("review", "--requirements", BASE / "requirements.json", "--mapping", mp,
                                 "--measurements", inp, "--supplier", "A", "--lot", "L42", "--out", folder, *options)
        self.assertEqual(code, 0, text)
        return json.loads((folder / "review.json").read_bytes()), folder

    def test_single_sheet_compact_merged_identity_exact_numbers_raw_archive_and_replay(self):
        data = make_workbook([korean()])
        review, out = self.review(data, KR, "first", "--header-row", "3")
        _, replay = self.review(data, KR, "replay", "--header-row", "3")
        self.assertEqual((replay / "review.json").read_bytes(), (out / "review.json").read_bytes())
        self.assertEqual(review["inputs"]["measurements"], {"path": "inputs/measurements.xlsx",
                         "sha256": hashlib.sha256(data).hexdigest()})
        self.assertEqual((out / "inputs/measurements.xlsx").read_bytes(), data)
        self.assertFalse((out / "inputs/measurements.csv").exists())
        self.assertEqual(review["supplier_source"], "operator")
        self.assertEqual(review["source"]["worksheet"]["sheet"], "검사")
        self.assertEqual([r["row"] for r in review["source"]["rows"]], [5, 8])
        self.assertEqual(review["source"]["rows"][1]["cells"][:3], ["", "", ""])
        self.assertEqual(review["source"]["rows"][1]["merged_from"], {"A": "A5", "B": "B5", "C": "C5"})
        s1, s2, s3 = review["results"]
        self.assertEqual(s1["source_rows"], [5])
        self.assertEqual(s1["computed_result"], "in_tolerance")
        self.assertEqual((s2["computed_result"], s2["source_rows"], s2["deviation_mm"]),
                         ("out_of_tolerance", [8], "0.000000000000000001"))
        self.assertIn("supplier_result_mismatch", s2["reasons"])
        self.assertEqual(s3["computed_result"], "missing")
        html = (out / "review.html").read_text(encoding="utf-8")
        self.assertIn("시트 검사", html)
        self.assertIn('href="#source-row-8"', html)
        self.assertIn('href="#source-row-5">병합 A5', html)

    def test_named_bilingual_multirow_sheet_shared_rich_text_sparse_columns_and_diff(self):
        cover = ("Cover", {1: {"A": "Synthetic cover only"}}, [])
        first = english()
        changed = deepcopy(first)
        changed[1][7]["G"] = ("n", "0.3937")
        shared = [("BRACKET", "-01")]
        options = ("--sheet", "Inspection", "--header-row", "2", "--header-depth", "2")
        review, old = self.review(make_workbook([cover, first], shared=shared), EN, "old", *options)
        _, new = self.review(make_workbook([cover, changed], shared=shared), EN, "new", *options)
        self.assertEqual(review["source"]["headers"], list(EN.values()))
        self.assertEqual(review["source"]["worksheet"]["columns"], list("BCDEFGHJ"))
        self.assertEqual(review["supplier_source"], "xlsx")
        self.assertEqual([r["measured_mm"] for r in review["results"]], ["9.99998", "10.2108", None])
        out = self.root / "changes"
        code, text = self.invoke("diff", old / "review.json", new / "review.json", "--out", out)
        self.assertEqual(code, 0, text)
        diff = json.loads((out / "diff.json").read_bytes())
        self.assertEqual(diff["mode"], "comparison")
        self.assertEqual([(r["sample"], r["kind"]) for r in diff["changes"]], [("S2", "changed"), ("S3", "unresolved")])
        self.assertIn('href="#before-source-row-7"', (out / "diff.html").read_text(encoding="utf-8"))
        self.assertIn('href="#after-source-row-7"', (out / "diff.html").read_text(encoding="utf-8"))

    def test_same_bytes_different_sheet_or_header_and_csv_conversion_require_full_review(self):
        name, rows, _ = korean()
        rows.pop(1)
        rows[2] = rows[3].copy()
        del rows[3]
        # Repeated identical layouts in different locations; keep upper header cells outside data.
        second = ("Copy", rows, [])
        data = make_workbook([(name, rows, []), second])
        one, _ = self.review(data, KR, "one", "--sheet", name, "--header-row", "2")
        other, _ = self.review(data, KR, "other", "--sheet", "Copy", "--header-row", "2")
        offset, _ = self.review(data, KR, "offset", "--sheet", name, "--header-row", "1", "--header-depth", "2")
        for candidate in (other, offset):
            diff = compare_reviews(one, candidate)
            self.assertEqual((diff["mode"], diff["reasons"], diff["changes"]),
                             ("full_review_required", ["measurement_layout_changed"], []))
        csv_review = deepcopy(one)
        csv_review["inputs"]["measurements"]["path"] = "inputs/measurements.csv"
        del csv_review["source"]["worksheet"]
        self.assertEqual(compare_reviews(one, csv_review)["mode"], "full_review_required")

    def test_fail_closed_worksheet_selection_headers_merges_cell_types_and_formats(self):
        tab = korean()
        mapping = json.dumps(KR).encode()
        with self.assertRaisesRegex(ValueError, "--sheet"):
            read_worksheet(make_workbook([tab, ("Other", {}, [])]), header_row=3)
        with self.assertRaisesRegex(ValueError, "unknown worksheet"):
            read_worksheet(make_workbook([tab]), sheet="BAD")
        for option in ({"header_row": 0}, {"header_depth": 11}, {"header_row": 1_048_577}):
            with self.subTest(option=option), self.assertRaises(ValueError):
                read_worksheet(make_workbook([tab]), **option)
        for cell in [("formula", "1+9", "10"), ("e", "#N/A"), ("n", "10", "2"), ("n", "10", "4"),
                     ("d", "2026-01-01"), ("b", "1")]:
            wrong = deepcopy(tab)
            wrong[1][8]["F"] = cell
            with self.subTest(cell=cell), self.assertRaisesRegex(ValueError, "F8"):
                load_workbook_measurements(make_workbook([wrong]), mapping, header_row=3)
        for region in ("F5:F8", "G5:G8", "D5:E5", "A3:A5"):
            wrong = deepcopy(tab)
            # Even an empty covered measurement or declaration cannot inherit a numeric observation.
            wrong[1][8].pop("F", None)
            wrong[1][8].pop("G", None)
            wrong[2].append(region)
            with self.subTest(region=region), self.assertRaisesRegex(ValueError, "merge"):
                load_workbook_measurements(make_workbook([wrong]), mapping, header_row=3)
        invalid = self.root / "bad.xlsx"
        invalid.write_bytes(b"not a workbook")
        dest = self.root / "rejected"
        code, _ = self.invoke("review", "--requirements", BASE / "requirements.json", "--mapping", BASE / "supplier-a.json",
                              "--measurements", invalid, "--supplier", "A", "--lot", "L42", "--out", dest)
        self.assertEqual(code, 2)
        self.assertFalse(dest.exists())

    def test_diff_rejects_dangling_source_layout_or_merged_anchor(self):
        review, _ = self.review(make_workbook([korean()]), KR, "valid", "--header-row", "3")
        for edit in (lambda s: s.pop("worksheet"), lambda s: s["worksheet"].update(header_row=5),
                     lambda s: s["worksheet"].update(columns=["X"] * 7), lambda s: s["rows"][1].pop("merged_from"),
                     lambda s: s["rows"][1]["merged_from"].update(A="A4")):
            invalid = deepcopy(review)
            edit(invalid["source"])
            with self.assertRaisesRegex(ValueError, "invalid after review"):
                compare_reviews(review, invalid)

    def test_static_table_is_read_and_formula_defined_at_table_level_is_rejected(self):
        self.assertEqual(read_worksheet(make_workbook([korean()], table_formula=""), header_row=3).rows[0][0], 5)
        with self.assertRaisesRegex(ValueError, "table formulas"):
            read_worksheet(make_workbook([korean()], table_formula="1+9"), header_row=3)

    def test_preview_excludes_later_data_and_accounts_for_physical_header_depth(self):
        name, rows, merges = english()
        for n in range(8, 21):
            rows[n] = {"B": "Later", "G": ("n", str(n))}
        sheet = self.root / "preview.xlsx"
        sheet.write_bytes(make_workbook([(name, rows, merges)], shared=["BRACKET-01"]))
        headers, sample = load_measurement_sample(sheet, header_row=2, header_depth=2)
        self.assertEqual(headers, list(EN.values()))
        self.assertEqual(len(sample), 8)
        self.assertEqual(sample[-1][5], "13")
        csv = self.root / "preview.csv"
        csv.write_text("name,value\n" + "\n".join(f"r{i},{i}" for i in range(20)))
        self.assertEqual(load_measurement_sample(csv)[1][-1], ["r8", "8"])
        with self.assertRaisesRegex(ValueError, "only available"):
            load_measurement_sample(csv, header_row=2)

    def test_bounded_shared_and_merged_header_text_in_preview_and_full_read(self):
        shared_rows = {1: {"A": "H"}, **{n: {"A": ("s", "0")} for n in range(2, 6)}}
        repeated = make_workbook([("Data", shared_rows, [])], shared=[("가", "나", "다")])
        grouped = make_workbook([("Data", {1: {"A": "ABCD"}, 2: {"A": "X", "B": "Y"}}, ["A1:B1"])])
        for name, data, depth, limit, value, message in (
                ("shared-cell", repeated, 1, "MAX_CELL_TEXT_BYTES", 8, "cell text"),
                ("shared-total", repeated, 1, "MAX_LOGICAL_TEXT_BYTES", 24, "cumulative logical text"),
                ("composite-cell", grouped, 2, "MAX_CELL_TEXT_BYTES", 7, "cell text"),
                ("expanded-group", grouped, 2, "MAX_LOGICAL_TEXT_BYTES", 20, "cumulative logical text")):
            path = self.root / (name + ".xlsx")
            path.write_bytes(data)
            with self.subTest(name=name), patch("incoming_inspection.xlsx." + limit, value):
                with self.assertRaisesRegex(ValueError, message):
                    read_worksheet(data, header_depth=depth)
                with self.assertRaisesRegex(ValueError, message):
                    load_measurement_sample(path, header_depth=depth)

    def test_review_counts_inherited_context_in_the_logical_text_budget(self):
        headers = dict(zip("ABCDEFG", "prlcsvu"))
        rows = {1: headers, 2: dict(zip("ABCDEFG", ["abcdefghij", "B", "L", "F", "1", "1", "mm"]))}
        for n in (3, 4, 5):
            rows[n] = dict(zip("BCDEFG", ["B", "L", "F", str(n), "1", "mm"]))
        data = make_workbook([("Data", rows, ["A2:A5"])])
        fields = ("part", "revision", "lot", "characteristic", "sample", "value", "unit")
        mapping = json.dumps(dict(zip(fields, headers.values()))).encode()
        with patch("incoming_inspection.xlsx.MAX_LOGICAL_TEXT_BYTES", 65):
            self.assertEqual(len(read_worksheet(data).rows), 4)
            with self.assertRaisesRegex(ValueError, "cumulative logical text"):
                load_workbook_measurements(data, mapping)


if __name__ == "__main__":
    unittest.main()
