"""Read a selected OOXML worksheet as stored values. No Excel calculation or display formatting."""

import io
import posixpath
import re
from bisect import bisect_right
from zlib import error as DeflateError
from dataclasses import dataclass
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
DOC_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CONTENT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
WORKBOOK_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_UNPACKED = 64 * 1024 * 1024
MAX_PART = 16 * 1024 * 1024
MAX_CELLS = 250_000
MAX_CELL_TEXT_BYTES = 128 * 1024
MAX_LOGICAL_TEXT_BYTES = 16 * 1024 * 1024
MAX_ROW = 1_048_576
MAX_COL = 16_384
MAX_HEADER_DEPTH = 10
A1 = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})\Z")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?\Z")
PLAIN_FORMAT = re.compile(r"(?:#,##)?0(?:\.[0#]+)?(?:[Ee][+-]0+)?\Z")


def coordinate(ref):
    match = A1.fullmatch(ref or "")
    if not match:
        raise ValueError(f"invalid XLSX cell reference {ref!r}")
    letters, digits = match.groups()
    col = 0
    for char in letters:
        col = col * 26 + ord(char) - 64
    row = int(digits)
    if row > MAX_ROW or col > MAX_COL:
        raise ValueError(f"XLSX cell outside worksheet bounds: {ref}")
    return row, col


def column_name(col):
    letters = ""
    while col:
        col, offset = divmod(col - 1, 26)
        letters = chr(65 + offset) + letters
    return letters


def rectangle(ref):
    ends = ref.split(":")
    if len(ends) != 2:
        raise ValueError(f"invalid merged range {ref!r}")
    first, last = map(coordinate, ends)
    if last[0] < first[0] or last[1] < first[1]:
        raise ValueError(f"reversed merged range {ref}")
    return first, last


def _xml(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_PART:
        raise ValueError(f"XLSX XML part exceeds 16 MiB: {name}")
    data = archive.read(info)
    # Office XML parts are UTF-8 or UTF-16; reject DTDs before handing the bounded bytes to ElementTree.
    if b"<!DOCTYPE" in data.replace(b"\0", b"").upper():
        raise ValueError("XLSX document types are unsupported")
    return data


def _relationships(archive, part=""):
    path = (PurePosixPath(part).parent / "_rels" / (PurePosixPath(part).name + ".rels")
            if part else PurePosixPath("_rels/.rels"))
    root = ET.fromstring(_xml(archive, str(path)))
    if root.tag != REL + "Relationships":
        raise ValueError("invalid XLSX relationships part")
    records = {}
    for rel in root.findall(REL + "Relationship"):
        key, kind, target = (rel.get(k) for k in ("Id", "Type", "Target"))
        if not key or key in records or not kind or not target:
            raise ValueError("missing or duplicate XLSX relationship")
        # Only internal package members are opened. Hyperlinks and other external relationships are never followed.
        if rel.get("TargetMode", "Internal") != "Internal":
            target = None
        else:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(part), target)).lstrip("/")
            if target in (".", "..") or target.startswith("../") or any(c in target for c in "\\:#?"):
                raise ValueError("invalid XLSX part target")
        records[key] = (kind, target)
    return records


def _single_part(rels, kind, required=False):
    found = [p for typ, p in rels.values() if typ == DOC_REL + kind]
    if not found and not required:
        return None
    if len(found) != 1 or not found[0]:
        raise ValueError(f"missing or ambiguous internal XLSX {kind} part")
    return found[0]


def _literal_tables(archive, sheet_part, table_ids):
    if not table_ids:
        return
    if len(table_ids) > 2048 or len(set(table_ids)) != len(table_ids):
        raise ValueError("too many or duplicate XLSX table relationships")
    links = _relationships(archive, sheet_part)
    for rel_id in table_ids:
        kind, part = links[rel_id]
        if kind != DOC_REL + "table" or not part:
            raise ValueError("unsupported worksheet table relationship")
        table = ET.fromstring(_xml(archive, part))
        if table.tag != MAIN + "table":
            raise ValueError("invalid XLSX structured table")
        for col in table.findall(MAIN + "tableColumns/" + MAIN + "tableColumn"):
            if (col.find(MAIN + "calculatedColumnFormula") is not None
                    or col.find(MAIN + "totalsRowFormula") is not None
                    or col.get("totalsRowFunction", "none") != "none"):
                raise ValueError("XLSX table formulas are unsupported; supply literal measurements")


def _worksheet(archive, sheet):
    rels = _relationships(archive)
    workbook = _single_part(rels, "officeDocument", required=True)
    types = ET.fromstring(_xml(archive, "[Content_Types].xml"))
    main_types = [t.get("ContentType") for t in types.findall(CONTENT + "Override")
                  if t.get("PartName") == "/" + workbook]
    if main_types != [WORKBOOK_TYPE]:
        raise ValueError("only standard .xlsx workbooks are supported")
    root = ET.fromstring(_xml(archive, workbook))
    rels = _relationships(archive, workbook)
    sheets = {}
    names = set()
    for item in root.findall(MAIN + "sheets/" + MAIN + "sheet"):
        name = item.get("name")
        if not name or name.casefold() in names:
            raise ValueError("invalid or duplicated worksheet name")
        names.add(name.casefold())
        kind, target = rels[item.attrib["{" + DOC_REL[:-1] + "}id"]]
        if kind == DOC_REL + "worksheet":
            if not target:
                raise ValueError("external worksheet is unsupported")
            sheets[name] = target
    if sheet is None:
        if len(sheets) != 1:
            raise ValueError(f"choose --sheet by exact name; available worksheets: {', '.join(sheets)}")
        sheet = next(iter(sheets))
    if sheet not in sheets:
        raise ValueError(f"unknown worksheet {sheet!r}; available worksheets: {', '.join(sheets)}")
    return sheet, sheets[sheet], rels


def _text_size(text):
    if len(text) <= MAX_CELL_TEXT_BYTES:
        size = len(text.encode("utf-8"))
        if size <= MAX_CELL_TEXT_BYTES:
            return size
    raise ValueError(f"XLSX cell text exceeds {MAX_CELL_TEXT_BYTES} UTF-8 bytes")


def _join_text(parts, separator=""):
    size = (len(parts) - 1) * len(separator.encode("utf-8")) if parts else 0
    for part in parts:
        size += _text_size(part)
        if size > MAX_CELL_TEXT_BYTES:
            raise ValueError(f"XLSX cell text exceeds {MAX_CELL_TEXT_BYTES} UTF-8 bytes")
    return separator.join(parts), size


class _TextBudget:
    """Count logical UTF-8 bytes each time a cell, derived heading or merged value is consumed."""

    def __init__(self):
        self.remaining = MAX_LOGICAL_TEXT_BYTES
        self.shared = {}

    def consume(self, text, size=None):
        size = _text_size(text) if size is None else size
        if size > self.remaining:
            raise ValueError(f"XLSX cumulative logical text exceeds {MAX_LOGICAL_TEXT_BYTES} UTF-8 bytes")
        self.remaining -= size
        return text


def _rich_text(element):
    if element is None:
        raise ValueError("missing XLSX string")
    parts = []
    for child in element:
        if child.tag == MAIN + "t":
            parts.append(child.text or "")
        elif child.tag == MAIN + "r":
            parts.append(child.findtext(MAIN + "t", ""))
    return _join_text(parts)


def _numeric_styles(archive, rels):
    part = _single_part(rels, "styles")
    if not part:
        return [True]
    styles = ET.fromstring(_xml(archive, part))
    formats = {fmt.attrib["numFmtId"]: fmt.attrib["formatCode"]
               for fmt in styles.findall(MAIN + "numFmts/" + MAIN + "numFmt")}
    bases = [xf.get("numFmtId", "0") for xf in styles.findall(MAIN + "cellStyleXfs/" + MAIN + "xf")]

    def is_plain(fmt):
        if fmt not in formats:
            return fmt in {"0", "1", "2", "3", "4", "11", "48"}
        code = formats[fmt]
        return code.casefold() == "general" or bool(PLAIN_FORMAT.fullmatch(code))

    plain = []
    for xf in styles.findall(MAIN + "cellXfs/" + MAIN + "xf"):
        base = xf.get("xfId", "0")
        if not re.fullmatch(r"[0-9]{1,7}", base) or (bases and int(base) >= len(bases)):
            raise ValueError("invalid XLSX base style index")
        parent = bases[int(base)] if bases else "0"
        num = xf.get("numFmtId", parent)
        # An inherited date, percent or scaled display is not a plain decimal measurement.
        plain.append(is_plain(num) and (xf.get("applyNumberFormat") in {"1", "true"} or is_plain(parent)))
    return plain or [True]


def _value(cell, strings, styles, budget):
    ref = cell.get("r")
    kind = cell.get("t", "n")
    raw = cell.findtext(MAIN + "v", "")
    if len(cell.findall(MAIN + "v")) > 1 or len(cell.findall(MAIN + "is")) > 1:
        raise ValueError(f"ambiguous XLSX value in {ref}")
    if cell.find(MAIN + "f") is not None:
        raise ValueError(f"formula in XLSX cell {ref}; provide stored measurements")
    if kind == "inlineStr":
        return budget.consume(*_rich_text(cell.find(MAIN + "is")))
    if kind == "s":
        if not re.fullmatch(r"[0-9]{1,7}", raw) or int(raw) >= len(strings):
            raise ValueError(f"invalid shared string index in {ref}")
        index = int(raw)
        if index not in budget.shared:
            budget.shared[index] = _rich_text(strings[index])
        return budget.consume(*budget.shared[index])
    if kind == "str":
        return budget.consume(raw)
    if kind != "n":
        raise ValueError(f"unsupported XLSX cell type {kind!r} at {ref}")
    raw = budget.consume(raw)
    if raw:
        style = cell.get("s", "0")
        if (not re.fullmatch(r"[0-9]{1,7}", style) or int(style) >= len(styles) or not styles[int(style)]
                or not NUMBER.fullmatch(raw)):
            raise ValueError(f"unsupported XLSX numeric format or value at {ref}")
    return raw


def _sheet_rows(archive, part, strings, styles, first, depth, sample, budget):
    rows, ranges = {}, []
    table_ids = []
    end_header = first + depth - 1
    limit = max(0, 10 - depth) if sample else None
    data_count = 0
    count = 0
    last_row = 0
    sheet_data = None
    seen_data = False
    # Merge declarations follow sheetData. Traverse that metadata without decoding later sample rows.
    xml = io.BytesIO(_xml(archive, part))
    for event, node in ET.iterparse(xml, events=("start", "end")):
        if node.tag == MAIN + "sheetData":
            if event == "start":
                if seen_data:
                    raise ValueError("duplicate worksheet data section")
                seen_data, sheet_data = True, node
            else:
                sheet_data = None
        elif event == "end" and node.tag == MAIN + "row" and sheet_data is not None:
            ref = node.attrib["r"]
            if not re.fullmatch(r"[1-9][0-9]{0,6}", ref):
                raise ValueError("invalid XLSX row coordinate")
            number = int(ref)
            if number <= last_row or number > MAX_ROW:
                raise ValueError("worksheet rows must have increasing valid Excel row numbers")
            last_row = number
            if limit is None or number <= end_header or data_count < limit:
                values = {}
                for cell in node.findall(MAIN + "c"):
                    ref = cell.attrib["r"]
                    row, col = coordinate(ref)
                    if row != number or col in values:
                        raise ValueError(f"duplicate or misplaced XLSX cell {ref}")
                    count += 1
                    if count > MAX_CELLS:
                        raise ValueError("worksheet exceeds 250,000 stored cells")
                    # Preserve preamble anchors for headers merged down into the selected header band.
                    if number < first and cell.find(MAIN + "f") is None:
                        values[col] = cell
                    else:
                        values[col] = _value(cell, strings, styles, budget)
                if number < first and values:
                    rows[number] = values
                elif any(str(v).strip() for v in values.values()):
                    rows[number] = values
                    if number > end_header:
                        data_count += 1
            node.clear()
            sheet_data.remove(node)
        elif event == "end" and node.tag == MAIN + "mergeCell":
            if len(ranges) >= 10_000:
                raise ValueError("worksheet exceeds 10,000 merged ranges")
            ranges.append(node.attrib["ref"])
        elif event == "end" and node.tag == MAIN + "tablePart":
            table_ids.append(node.attrib["{" + DOC_REL[:-1] + "}id"])
    if not seen_data:
        raise ValueError("worksheet has no supported sheet data")
    _literal_tables(archive, part, table_ids)
    return rows, ranges


@dataclass
class Worksheet:
    headers: list
    rows: list
    selection: dict
    budget: _TextBudget


def merged_context(selection, row_numbers):
    """Bind each mapped merged data cell to its physical donor. Measurements cannot be shared."""
    numbers = sorted(row_numbers)
    fields = {coordinate(label + "1")[1]: field for field, label in selection["mapped_columns"].items()}
    first_data = selection["header_row"] + selection["header_depth"]
    origins = {}
    for region in selection["merged_ranges"]:
        (start, left), (stop, right) = rectangle(region)
        if start < first_data <= stop:
            raise ValueError(f"merged range {region} crosses from headers into measurements")
        if start < first_data:
            continue
        affected = [field for col, field in fields.items() if left <= col <= right]
        if not affected:
            continue
        if left != right or (stop != start and any(field in {"value", "supplier_result"} for field in affected)):
            raise ValueError(f"ambiguous merged measurement or mapped columns in {region}")
        label = column_name(left)
        for index in range(bisect_right(numbers, start), bisect_right(numbers, stop)):
            key = numbers[index], label
            if key in origins or len(origins) >= MAX_CELLS:
                raise ValueError("overlapping or oversized worksheet merge evidence")
            origins[key] = start
    return origins


def _table(raw, ranges, sheet, part, first, depth, strings, styles, budget):
    end = first + depth - 1
    last = max(max(raw, default=end), end)
    anchors, used_ranges = {}, []
    for ref in ranges:
        (r1, c1), (r2, c2) = rectangle(ref)
        if r2 < first or r1 > last:
            continue
        if r1 <= end < r2:
            raise ValueError(f"merged range {ref} crosses from headers into measurements")
        height = min(r2, last) - max(r1, first) + 1
        if len(anchors) + height * (c2 - c1 + 1) > MAX_CELLS:
            raise ValueError("merged worksheet coverage exceeds 250,000 cells")
        used_ranges.append(ref)
        for row in range(max(r1, first), min(r2, last) + 1):
            for col in range(c1, c2 + 1):
                if (row, col) in anchors:
                    raise ValueError("overlapping XLSX merged ranges")
                anchors[row, col] = r1, c1
                if (row, col) != (r1, c1) and raw.get(row, {}).get(col):
                    raise ValueError(f"non-anchor cell has a value in merged range {ref}")
    header_cols = set()
    for row in range(first, end + 1):
        header_cols.update(col for col, val in raw.get(row, {}).items() if val.strip())
    header_cols.update(col for row, col in anchors if first <= row <= end)
    columns, headers = [], []
    for col in sorted(header_cols):
        labels, previous = [], None
        for row in range(first, end + 1):
            origin = anchors.get((row, col), (row, col))
            if origin == previous:
                continue
            val = raw.get(origin[0], {}).get(origin[1], "")
            if isinstance(val, ET.Element):
                val = _value(val, strings, styles, budget)
                raw[origin[0]][origin[1]] = val
            if origin != (row, col):
                budget.consume(val)
            label = val.strip()
            if label:
                labels.append(label)
            previous = origin
        if labels:
            columns.append(col)
            headers.append(budget.consume(*_join_text(labels, " / ")))
    if not headers or len(set(headers)) != len(headers):
        raise ValueError("empty or ambiguous XLSX headers; select the header row and depth")
    active = set(columns)
    rows = []
    for number, values in raw.items():
        if number <= end:
            continue
        if any(col not in active and val.strip() for col, val in values.items()):
            raise ValueError(f"data outside named XLSX columns at row {number}")
        if (len(rows) + 1) * len(columns) > MAX_CELLS:
            raise ValueError("worksheet table exceeds 250,000 cells")
        cells = [values.get(col, "") for col in columns]
        rows.append((number, cells))
    selection = {"sheet": sheet, "part": part, "header_row": first, "header_depth": depth,
                 "columns": [column_name(col) for col in columns], "merged_ranges": used_ranges}
    return Worksheet(headers, rows, selection, budget)


def read_worksheet(data, *, sheet=None, header_row=None, header_depth=None, sample=False):
    first = 1 if header_row is None else header_row
    depth = 1 if header_depth is None else header_depth
    if type(first) is not int or type(depth) is not int or not (1 <= first <= MAX_ROW
            and 1 <= depth <= MAX_HEADER_DEPTH and first + depth - 1 <= MAX_ROW):
        raise ValueError("invalid XLSX header row or depth (depth must be 1–10)")
    if len(data) > MAX_ARCHIVE:
        raise ValueError("XLSX archive exceeds 32 MiB")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if (len(entries) > 2048 or len({e.filename for e in entries}) != len(entries)
                    or sum(e.file_size for e in entries) > MAX_UNPACKED):
                raise ValueError("duplicate XLSX members or package size limit exceeded")
            selected, part, rels = _worksheet(archive, sheet)
            shared = _single_part(rels, "sharedStrings")
            strings = ET.fromstring(_xml(archive, shared)).findall(MAIN + "si") if shared else []
            styles = _numeric_styles(archive, rels)
            budget = _TextBudget()
            rows, ranges = _sheet_rows(archive, part, strings, styles, first, depth, sample, budget)
            return _table(rows, ranges, selected, part, first, depth, strings, styles, budget)
    except (BadZipFile, DeflateError, EOFError, KeyError, ET.ParseError, RuntimeError, OverflowError) as error:
        raise ValueError(f"invalid or unsupported XLSX: {error}") from error
