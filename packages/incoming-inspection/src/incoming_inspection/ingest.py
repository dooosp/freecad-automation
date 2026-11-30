"""Read buyer requirements and supplier measurement records."""

from __future__ import annotations

import csv
import io
import json
import re
from itertools import islice
from pathlib import Path

from .worksheet_evidence import merged_context
from .xlsx import MAX_ARCHIVE, read_worksheet
from decimal import Decimal, InvalidOperation


REQUIRED_FIELDS = (
    "part",
    "revision",
    "lot",
    "sample",
    "characteristic",
    "value",
)
OPTIONAL_FIELDS = ("unit", "supplier_result", "supplier")
VALUE_HEADER_UNIT = re.compile(r"[^()\[\]]+\((mm|inch|in)\)", re.IGNORECASE | re.ASCII)


def _decode(data: bytes, label: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"{label} must be UTF-8") from error


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"invalid JSON number {value!r}")


def _load_object(data: bytes, label: str) -> dict:
    raw = _decode(data, label)
    try:
        document = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_int=Decimal,
            parse_float=Decimal,
            parse_constant=_reject_constant,
        )
    except (ValueError, InvalidOperation, RecursionError) as error:
        raise ValueError(f"{label}: {error}") from error
    if not isinstance(document, dict):
        raise ValueError(f"{label} must be a JSON object")
    return document


def _required_text(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string")
    return value.strip()


def _optional_text(value, label: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise ValueError(f"{label} must be a string or null")


def _limit(value, label: str) -> str | None:
    if isinstance(value, Decimal):
        return str(value)
    return _optional_text(value, label)


def _nonempty_list(value, label: str) -> list:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} must be a nonempty array")
    return value


def load_requirements(data: bytes) -> dict:
    """Read the criteria, preserving missing bounds and unsupported units for review."""
    document = _load_object(data, "requirements")
    part = _required_text(document.get("part"), "requirements.part")
    revision = _required_text(document.get("revision"), "requirements.revision")
    characteristics = []
    seen = set()
    for index, entry in enumerate(
        _nonempty_list(document.get("characteristics"), "requirements.characteristics"), start=1
    ):
        label = f"requirements.characteristics[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{label} must be a JSON object")
        characteristic = _required_text(entry.get("id"), f"{label}.id")
        if characteristic in seen:
            raise ValueError(f"{label} has duplicate characteristic id {characteristic!r}")
        seen.add(characteristic)
        samples = [
            _required_text(sample, f"{label}.samples")
            for sample in _nonempty_list(entry.get("samples"), f"{label}.samples")
        ]
        if len(set(samples)) != len(samples):
            raise ValueError(f"{label} has a duplicate sample id")
        characteristics.append({
            "id": characteristic,
            "drawing_ref": _required_text(entry.get("drawing_ref"), f"{label}.drawing_ref"),
            "unit": _optional_text(entry.get("unit"), f"{label}.unit"),
            "lower": _limit(entry.get("lower"), f"{label}.lower"),
            "upper": _limit(entry.get("upper"), f"{label}.upper"),
            "samples": samples,
        })
    return {"part": part, "revision": revision, "characteristics": characteristics}


def _load_mapping(data: bytes) -> dict:
    mapping = _load_object(data, "mapping")
    for field, header in mapping.items():
        if field not in REQUIRED_FIELDS and field not in OPTIONAL_FIELDS:
            raise ValueError(f"unknown mapping field {field!r}")
        _required_text(header, f"mapping.{field}")
    for field in REQUIRED_FIELDS:
        if field not in mapping:
            raise ValueError(f"missing mapping field {field!r}")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("mapping targets the same CSV column from multiple fields")
    return mapping


def _headers(headings, label):
    if not headings or any(not heading.strip() for heading in headings):
        raise ValueError(f"{label} must have a header with no empty column names")
    if len(set(headings)) != len(headings):
        raise ValueError(f"duplicate {label} header")


def _header_unit(mapping):
    if "unit" in mapping:
        return None
    match = VALUE_HEADER_UNIT.fullmatch(mapping["value"].strip())
    if match is None:
        raise ValueError("missing mapping field 'unit': the value header must end in (mm), (inch) or (in)")
    return match[1].lower()


def validate_mapping_headers(data, headings, label="CSV"):
    mapping = _load_mapping(data)
    _headers(headings, label)
    for field, heading in mapping.items():
        if heading not in headings:
            raise ValueError(f"mapped {label} column {heading!r} for {field!r} is missing")
    _header_unit(mapping)
    return mapping


def _mapped_row(number, raw, interpreted, indexes, unit):
    mapped = {field: interpreted[index].strip() for field, index in indexes.items()}
    return {"row": number, "cells": raw, "supplier": None, "supplier_result": None,
            "unit": unit, **mapped}


def load_measurements(data: bytes, mapping_data: bytes) -> tuple[list[str], list[dict], str]:
    """Return the original CSV contract including logical (nonempty) record numbers."""
    reader = csv.reader(io.StringIO(_decode(data, "measurements"), newline=""), strict=True)
    try:
        headings = next(reader, [])
    except csv.Error as error:
        raise ValueError(f"invalid CSV header: {error}") from error
    mapping = validate_mapping_headers(mapping_data, headings)
    indexes = {field: headings.index(name) for field, name in mapping.items()}
    unit = _header_unit(mapping)
    rows = []
    try:
        for cells in reader:
            if not cells:
                continue
            number = len(rows) + 1
            if len(cells) != len(headings):
                raise ValueError(f"CSV row {number} has {len(cells)} fields, expected {len(headings)}")
            rows.append(_mapped_row(number, cells, cells, indexes, unit))
    except csv.Error as error:
        raise ValueError(f"invalid CSV row {len(rows) + 1}: {error}") from error
    return headings, rows, "csv" if "supplier" in mapping else "operator"


def load_workbook_measurements(data, mapping_data, **selection):
    table = read_worksheet(data, **selection)
    mapping = validate_mapping_headers(mapping_data, table.headers, "XLSX")
    indexes = {field: table.headers.index(name) for field, name in mapping.items()}
    source = dict(table.rows)
    cols = table.selection["columns"]
    table.selection["mapped_columns"] = {field: cols[index] for field, index in indexes.items()}
    origins = merged_context(table.selection, source)
    unit = _header_unit(mapping)
    rows = []
    for number, raw in table.rows:
        values = raw.copy()
        inherited = {}
        for field, index in indexes.items():
            column = cols[index]
            donor = origins.get((number, column))
            if donor is not None:
                if donor not in source:
                    raise ValueError(f"missing merged anchor for {field} at worksheet row {number}")
                values[index] = table.budget.consume(source[donor][index])
                inherited[column] = column + str(donor)
        row = _mapped_row(number, raw, values, indexes, unit)
        if inherited:
            row["merged_from"] = inherited
        rows.append(row)
    return table.headers, rows, "xlsx" if "supplier" in mapping else "operator", table.selection


def is_workbook(path, *, sheet=None, header_row=None, header_depth=None):
    suffix = Path(path).suffix.lower()
    if suffix == ".xlsx":
        return True
    if suffix in {".xls", ".xlsb", ".xlsm", ".xlt", ".xltm", ".xltx", ".xlam",
                  ".ods", ".ots", ".fods", ".numbers", ".gnumeric"}:
        raise ValueError(f"unsupported spreadsheet format {suffix}; export to CSV or .xlsx")
    if any(option is not None for option in (sheet, header_row, header_depth)):
        raise ValueError("sheet and header options are only available for .xlsx")
    return False


def read_workbook_bytes(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE:
        raise ValueError("XLSX archive exceeds 32 MiB")
    return data


def load_mapping_sample(path, *, sheet=None, header_row=None, header_depth=None):
    """Read one bounded sample and bind it to the effective input layout selected by the reader."""
    options = dict(sheet=sheet, header_row=header_row, header_depth=header_depth)
    if is_workbook(path, **options):
        table = read_worksheet(read_workbook_bytes(path), sample=True, **options)
        selected = {k: table.selection[k] for k in ("sheet", "header_row", "header_depth")}
        return {"format": "xlsx", **selected, "headers": table.headers}, [cells for _, cells in table.rows]
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            headings = next(reader, [])
            _headers(headings, "CSV")
            sample = list(islice((row for row in reader if row), 9))
            if any(len(cells) != len(headings) for cells in sample):
                raise ValueError("invalid CSV row width in mapping sample")
            source = {"format": "csv", "sheet": None, "header_row": 1, "header_depth": 1, "headers": headings}
            return source, sample
    except (UnicodeError, csv.Error) as error:
        raise ValueError(f"invalid UTF-8 CSV sample: {error}") from error


def load_measurement_sample(path, *, sheet=None, header_row=None, header_depth=None):
    """Return the effective headers and up to nine data rows."""
    source, rows = load_mapping_sample(path, sheet=sheet, header_row=header_row, header_depth=header_depth)
    return source["headers"], rows
