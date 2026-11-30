"""One-shot local inference uses synthetic test rows and a recording loopback server."""

import csv
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest


FIXTURES = Path(__file__).parent / "fixtures"
MODEL = "synthetic-local-model"


class RecordingModel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, request, self.headers.get("Authorization")))
        status, headers, payload = self.server.respond(request)
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode())


def completion(mapping, model=MODEL):
    return 200, {}, {"model": model, "choices": [{"finish_reason": "stop", "message": {
        "role": "assistant", "content": json.dumps(mapping, ensure_ascii=False)}}]}


class SuggestTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.workspace = Path(workspace.name)
        self.server = HTTPServer(("127.0.0.1", 0), RecordingModel)
        self.server.calls = []
        self.server.respond = lambda request: completion(json.loads((FIXTURES / "supplier-a.json").read_bytes()))
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"
        self.draft = self.workspace / "draft.json"
        self.mapping = self.workspace / "mapping.json"

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-m", "incoming_inspection", *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def suggest(self, source=None, **kwargs):
        return self.cli("suggest-mapping", "--measurements", source or FIXTURES / "first.csv",
                        "--endpoint", self.endpoint, "--model", MODEL, "--out", self.draft, **kwargs)

    def test_inference_receives_one_bounded_table_and_data_shapes_change_the_suggestion(self):
        source = self.workspace / "secret-file-name.csv"
        headers = ["part", "rev", "lot", "sample", "characteristic", "column X", "column Y"]
        def run(swapped):
            with source.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                for i in range(9):
                    values = ["mm", str(i)] if swapped else [str(i), "mm"]
                    writer.writerow(["P12", "B", "L42", "S1", "H1", *values])
                writer.writerow(["DO_NOT_SEND", "B", "L42", "S1", "H1", "9", "mm"])
            self.suggest(source)
            draft = json.loads(self.draft.read_bytes())
            self.draft.unlink()
            return draft

        def infer(request):
            data = json.loads(request["messages"][1]["content"])
            value, unit = (headers[6], headers[5]) if data["rows"][0][5] == "mm" else (headers[5], headers[6])
            return completion({"part": "part", "revision": "rev", "lot": "lot", "sample": "sample",
                               "characteristic": "characteristic", "value": value, "unit": unit})
        self.server.respond = infer
        first, changed = run(False), run(True)
        self.assertEqual((first["mapping"]["value"], changed["mapping"]["value"]), ("column X", "column Y"))
        self.assertEqual(first["status"], "needs_human_review")
        self.assertEqual(first["kind"], "mapping_draft")
        self.assertEqual(len(self.server.calls), 2)
        for path, request, auth in self.server.calls:
            self.assertEqual(path, "/v1/chat/completions")
            self.assertIsNone(auth)
            self.assertEqual(request["model"], MODEL)
            self.assertNotIn("tools", request)
            sample = json.loads(request["messages"][1]["content"])
            self.assertEqual(set(sample), {"headers", "rows"})
            self.assertEqual(sample["headers"], headers)
            self.assertEqual(len(sample["rows"]), 9)
            self.assertNotIn("DO_NOT_SEND", json.dumps(request))
            self.assertNotIn(source.name, json.dumps(request))

    def confirm(self, source=None, *flags, ok=True):
        return self.cli("confirm-mapping", "--draft", self.draft, "--measurements", source or FIXTURES / "first.csv",
                        "--out", self.mapping, *flags, ok=ok)

    def review(self, name, mapping, source, ok=True):
        out = self.workspace / name
        self.cli("review", "--requirements", FIXTURES / "requirements.json", "--measurements", source,
                 "--mapping", mapping, "--supplier", "A", "--lot", "L42", "--out", out, ok=ok)
        return out

    def test_human_edits_and_explicitly_saves_before_offline_review_and_diff(self):
        trusted = json.loads((FIXTURES / "supplier-a.json").read_bytes())
        self.server.respond = lambda request: completion({**trusted, "value": None})
        self.suggest()
        raw = json.loads(self.draft.read_bytes())
        self.assertIn("value", {issue["field"] for issue in raw["issues"]})
        self.confirm(ok=False)
        self.confirm(None, "--confirm", ok=False)
        self.assertFalse(self.mapping.exists())
        self.review("bad", self.draft, FIXTURES / "first.csv", ok=False)
        self.assertFalse((self.workspace / "bad").exists())
        raw["mapping"]["value"] = trusted["value"]
        self.draft.write_text(json.dumps(raw))
        self.confirm(None, "--confirm")
        self.assertEqual(json.loads(self.mapping.read_bytes()), trusted)
        self.confirm(None, "--confirm", ok=False)
        self.suggest(ok=False)
        before = self.review("before", self.mapping, FIXTURES / "first.csv")
        after = self.review("after", self.mapping, FIXTURES / "revised.csv")
        self.cli("diff", before / "review.json", after / "review.json", "--out", self.workspace / "diff")
        self.assertTrue((self.workspace / "diff" / "diff.json").exists())
        self.assertEqual(len(self.server.calls), 1)

    def test_hallucinated_ambiguous_and_reused_headers_remain_unresolved(self):
        mapping = json.loads((FIXTURES / "supplier-a.json").read_bytes())
        mapping.update(part="made-up", lot=["로트", "부품"], revision="도면개정", sample="도면개정",
                       supplier_result="실제로 없음", unexpected_field="검사항목")
        self.server.respond = lambda request: completion(mapping)
        self.suggest()
        draft = json.loads(self.draft.read_bytes())
        self.assertTrue(all(draft["mapping"][field] is None for field in ("part", "revision", "lot", "sample")))
        self.assertNotIn("unexpected_field", draft["mapping"])
        codes = {issue["code"] for issue in draft["issues"]}
        self.assertTrue({"unknown_header", "ambiguous_headers", "reused_header", "unknown_field"} <= codes)
        self.confirm(None, "--confirm", ok=False)
        self.assertFalse(self.mapping.exists())

    def test_compact_missing_unit_requires_an_explicit_unit_suffix_and_same_source_headers(self):
        folder = Path(__file__).parents[1] / "benchmarks" / "cases" / "B07_compact_identity_conflicts"
        self.server.respond = lambda request: completion(json.loads((folder / "mapping.json").read_bytes()))
        self.suggest(folder / "first.csv")
        self.confirm(folder / "first.csv", "--confirm")
        self.assertNotIn("unit", json.loads(self.mapping.read_bytes()))
        self.mapping.unlink()
        changed = self.workspace / "changed.csv"
        changed.write_text((folder / "first.csv").read_text().replace("실측(mm)", "실측"))
        self.confirm(changed, "--confirm", ok=False)
        self.draft.unlink()
        original = json.loads((folder / "mapping.json").read_bytes())
        self.server.respond = lambda request: completion({**original, "value": "실측"})
        self.suggest(changed)
        self.assertIn("unit", {item["field"] for item in json.loads(self.draft.read_bytes())["issues"]})
        self.confirm(changed, "--confirm", ok=False)
        self.assertFalse(self.mapping.exists())

    def test_inference_rejects_http_redirects_wrong_models_and_tool_calls_without_retry(self):
        def with_tool_call(request):
            status, headers, data = completion({})
            data["choices"][0]["message"]["tool_calls"] = [{"type": "function"}]
            return status, headers, data

        for respond in [lambda request: (307, {"Location": self.endpoint + "/elsewhere"}, {}),
                        lambda request: (503, {}, {}), lambda request: completion({}, "different-model"),
                        with_tool_call, lambda request: (200, {}, {"choices": []})]:
            with self.subTest(respond=respond):
                self.server.respond = respond
                prior = len(self.server.calls)
                self.suggest(ok=False)
                self.assertFalse(self.draft.exists())
                self.assertEqual(len(self.server.calls), prior + 1)
        for endpoint, model in [(self.endpoint + "/other", MODEL),
                                (self.endpoint.replace("http://", "http://user:pass@"), MODEL),
                                (self.endpoint, "sample:cloud"), (self.endpoint, "sample:large-cloud")]:
            with self.subTest(endpoint=endpoint, model=model):
                prior = len(self.server.calls)
                self.cli("suggest-mapping", "--measurements", FIXTURES / "first.csv", "--endpoint", endpoint,
                         "--model", model, "--out", self.draft, ok=False)
                self.assertEqual(len(self.server.calls), prior)

    def test_xlsx_uses_the_selected_sheet_grouped_headers_and_bounded_rows(self):
        from xlsx_fixture import make_workbook
        path = self.workspace / "supplier.xlsx"
        rows = {1: {"A": "TITLE-MUST-NOT-LEAK"}, 2: {"A": "Group", "C": "Lot", "D": "Sample",
                "E": "Feature", "F": "Measurement"}, 3: {"A": "Part", "B": "Rev", "F": "Value", "G": "Unit"}}
        for num in range(4, 13):
            rows[num] = {"A": "OUTSIDE" if num == 12 else "P12", "B": "B", "C": "L42", "D": "S1",
                         "E": "H1", "F": ("n", "10.05"), "G": "mm"}
        path.write_bytes(make_workbook([("Other", {1: {"A": "OTHER-SHEET"}}, []),
                                        ("Consolidated", rows, ["A2:B2", "C2:C3", "D2:D3", "E2:E3", "F2:G2"])]))
        labels = ["Group / Part", "Group / Rev", "Lot", "Sample", "Feature", "Measurement / Value",
                  "Measurement / Unit"]
        result = dict(zip(["part", "revision", "lot", "sample", "characteristic", "value", "unit"], labels))
        self.server.respond = lambda request: completion(result)
        flags = ["--sheet", "Consolidated", "--header-row", "2", "--header-depth", "2"]
        self.cli("suggest-mapping", "--measurements", path, "--endpoint", self.endpoint + "/v1/",
                 "--model", MODEL, "--out", self.draft, *flags)
        sample = json.loads(self.server.calls[0][1]["messages"][1]["content"])
        self.assertEqual(sample["headers"], labels)
        self.assertEqual(len(sample["rows"]), 8)
        for hidden in ("TITLE-MUST-NOT-LEAK", "OUTSIDE", "OTHER-SHEET"):
            self.assertNotIn(hidden, json.dumps(sample))
        self.confirm(path, *flags, "--confirm")
        self.assertEqual(json.loads(self.mapping.read_bytes()), result)
        self.assertEqual(len(self.server.calls), 1)

    def test_invalid_edits_do_not_publish_or_overwrite_a_mapping(self):
        self.suggest()
        raw = json.loads(self.draft.read_bytes())
        valid = raw["mapping"]
        for edit in ({"value": 42}, {"value": ["실측값"]}, {"part": "미등록 열"},
                     {"revision": valid["part"]}, {"injected": "부품"}):
            with self.subTest(edit=edit):
                self.draft.write_text(json.dumps({**raw, "mapping": {**valid, **edit}}, ensure_ascii=False))
                self.confirm(None, "--confirm", ok=False)
                self.assertFalse(self.mapping.exists())
        self.assertEqual(len(self.server.calls), 1)

    def test_only_literal_loopback_addresses_or_pinned_localhost_are_accepted(self):
        from incoming_inspection.suggest_mapping import _loopback
        self.assertEqual(_loopback("http://localhost:8080/v1"), ("127.0.0.1", 8080))
        self.assertEqual(_loopback("http://[::1]:1234/v1/chat/completions"), ("::1", 1234))
        for endpoint in ["http://example.invalid:1000", "http://127.0.0.1.example.invalid",
                         "http://192.0.2.1:1234", "http://0.0.0.0:1234", "https://127.0.0.1:34",
                         "http://127.0.0.1:0", "http://localhost:34/v1?token=unused"]:
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                _loopback(endpoint)

    def test_duplicate_source_headers_stop_before_inference_and_duplicate_json_fields_are_rejected(self):
        source = self.workspace / "duplicate.csv"
        source.write_text("part,part\nA,B\n")
        self.suggest(source, ok=False)
        self.assertEqual(self.server.calls, [])
        def repeated(request):
            status, headers, body = completion({})
            body["choices"][0]["message"]["content"] = '{"part": "first", "part": "second"}'
            return status, headers, body
        self.server.respond = repeated
        self.suggest(ok=False)
        self.assertEqual(len(self.server.calls), 1)
        self.assertFalse(self.draft.exists())

    def test_model_schema_requires_canonical_keys_and_limits_values_to_input_headers(self):
        self.suggest()
        _, request, _ = self.server.calls[0]
        form = request["response_format"]
        self.assertEqual(form["type"], "json_schema")
        self.assertIs(form["json_schema"]["strict"], True)
        schema = form["json_schema"]["schema"]
        fields = {"part", "revision", "lot", "sample", "characteristic", "value", "unit", "supplier", "supplier_result"}
        self.assertEqual(set(schema["properties"]), fields)
        self.assertEqual(set(schema["required"]), fields)
        self.assertIs(schema["additionalProperties"], False)
        headers = json.loads(request["messages"][1]["content"])["headers"]
        def resolve(node):
            if "$ref" in node:
                return schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
            return node
        for prop in schema["properties"].values():
            variants = {resolve(x)["type"]: resolve(x) for x in resolve(prop)["anyOf"]}
            self.assertEqual(set(variants), {"string", "array", "null"})
            self.assertEqual(variants["string"]["enum"], headers)
            self.assertEqual(resolve(variants["array"]["items"])["enum"], headers)
        self.assertIn('"part":', request["messages"][0]["content"])

    def test_sole_worksheet_draft_binds_actual_name_and_accepts_equivalent_explicit_selection(self):
        from xlsx_fixture import make_workbook
        with (FIXTURES / "first.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = {n: dict(zip("ABCDEFGHIJ", cells)) for n, cells in enumerate(csv.reader(stream), 1)}
        workbook = self.workspace / "supplier.xlsx"
        workbook.write_bytes(make_workbook([("Incoming A", rows, [])]))
        self.suggest(workbook)
        self.assertEqual(json.loads(self.draft.read_bytes())["source"]["sheet"], "Incoming A")
        confirm = ["confirm-mapping", "--measurements", workbook, "--draft", self.draft, "--confirm", "--out"]
        self.cli(*confirm, self.mapping, "--sheet", "Incoming A")
        renamed_output = self.workspace / "renamed.json"
        workbook.write_bytes(make_workbook([("Incoming B", rows, [])]))
        self.assertIn("worksheet selection changed", self.cli(*confirm, renamed_output, ok=False).stderr)
        self.assertFalse(renamed_output.exists())
        self.assertEqual(len(self.server.calls), 1)

    def test_csv_confirmation_preserves_suffix_independent_layout_identity(self):
        text = self.workspace / "measurements.txt"
        no_extension = self.workspace / "measurements"
        data = (FIXTURES / "first.csv").read_bytes()
        text.write_bytes(data)
        no_extension.write_bytes(data)
        self.suggest(text)
        source = json.loads(self.draft.read_bytes())["source"]
        self.assertEqual((source["format"], source["sheet"]), ("csv", None))
        self.cli("confirm-mapping", "--measurements", no_extension, "--draft", self.draft, "--confirm",
                 "--out", self.mapping)
        self.assertEqual(json.loads(self.mapping.read_bytes()), json.loads((FIXTURES / "supplier-a.json").read_bytes()))
