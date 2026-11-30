"""Coordinates and source-row provenance shared by XLSX producers and saved-review consumers."""

import re
from bisect import bisect_right
from pathlib import PurePosixPath


MAX_CELLS = 250_000
MAX_ROW = 1_048_576
MAX_COL = 16_384
MAX_HEADER_DEPTH = 10
A1 = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})\Z")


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


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_worksheet_rows(review, rows, required_fields, optional_fields):
    """Validate physical row references and restore explicit merged context for comparison."""
    source = review["source"]
    sheet = source.get("worksheet")
    path = review["inputs"]["measurements"]["path"]
    is_xlsx = path.lower().endswith(".xlsx")
    if not is_xlsx:
        if "worksheet" in source or review["supplier_source"] == "xlsx":
            raise ValueError("worksheet selection disagrees with the measurement snapshot")
        return rows
    if path != "inputs/measurements.xlsx" or not isinstance(sheet, dict) or review["supplier_source"] == "csv":
        raise ValueError("XLSX review lacks worksheet selection")
    start, depth, cols = sheet["header_row"], sheet["header_depth"], sheet["columns"]
    if (not _nonempty_text(sheet["sheet"]) or not _nonempty_text(sheet["part"])
            or PurePosixPath(sheet["part"]).is_absolute() or ".." in PurePosixPath(sheet["part"]).parts
            or type(start) is not int or type(depth) is not int or not 1 <= depth <= MAX_HEADER_DEPTH
            or not 1 <= start <= start + depth - 1 <= MAX_ROW
            or not isinstance(cols, list) or len(cols) != len(source["headers"])
            or not all(_nonempty_text(c) for c in cols)
            or any(n < start + depth or n > MAX_ROW for n in rows)):
        raise ValueError("invalid XLSX worksheet selection or row coordinates")
    positions = [coordinate(c + "1") for c in cols]
    numbers = [col for _, col in positions]
    if any(row != 1 for row, _ in positions) or numbers != sorted(set(numbers)):
        raise ValueError("invalid XLSX column coordinates")
    regions = sheet["merged_ranges"]
    if not isinstance(regions, list) or len(regions) > 10_000 or not all(_nonempty_text(ref) for ref in regions):
        raise ValueError("invalid XLSX merge evidence")
    mapping = sheet["mapped_columns"]
    if (not isinstance(mapping, dict) or not set(required_fields) <= set(mapping) <= set(required_fields + optional_fields)
            or not all(col in cols for col in mapping.values()) or len(set(mapping.values())) != len(mapping)
            or ("supplier" in mapping) != (review["supplier_source"] == "xlsx")):
        raise ValueError("invalid XLSX mapped column evidence")
    origins = merged_context(sheet, rows)
    effective = rows.copy()
    for record in source["rows"]:
        number = record["row"]
        values = list(rows[number])
        expected = {c: c + str(origins[number, c]) for c in mapping.values() if (number, c) in origins}
        if record.get("merged_from", {}) != expected:
            raise ValueError("unbound XLSX merged cell")
        for column in expected:
            donor = origins[number, column]
            index = cols.index(column)
            if donor not in rows or values[index] != "":
                raise ValueError("invalid XLSX merged cell reference")
            values[index] = rows[donor][index]
        effective[number] = tuple(values)
    return effective
