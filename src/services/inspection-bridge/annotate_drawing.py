"""Render an offline overlay from the same captured drawing and reviewed specification."""

import json
import sys
import textwrap
import unicodedata
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages/incoming-inspection/src"))
from incoming_inspection.diff import _validated_indexes
from drawing_labels import binding_box, read_drawing, resolve_labels
from svg_common import svg_tag

COLORS = {"red": "#ad2635", "amber": "#9a5207", "green": "#226741"}
PANEL_WIDTH = 102


def clean(value):
    return "".join(c if c in "\t\n\r" or 32 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD
                   or 0x10000 <= ord(c) <= 0x10FFFF else "�" for c in str(value))


def element(parent, tag, attributes, text=None):
    node = ET.SubElement(parent, svg_tag(tag), {key: clean(val) for key, val in attributes.items()})
    if text is not None:
        node.text = clean(text)
    return node


def outcome(row):
    status = row["computed_result"]
    if status == "out_of_tolerance":
        return "red", "NG"
    if "supplier_result_mismatch" in row["reasons"]:
        return "red", "DISCREPANCY"
    if status == "missing":
        return "amber", "MISSING"
    if status == "cannot_evaluate":
        return "amber", "UNDETERMINED"
    return "green", "PASS"


def draw_outline(layer, box, colors, number, scale, sheet):
    for index, color in enumerate(c for c in colors if c != "green"):
        pad = (0.65 + index * 0.8) * scale
        attrs = {"data-inspection-outline": color, "x": box.x - pad, "y": box.y - pad,
                 "width": box.w + 2 * pad, "height": box.h + 2 * pad, "rx": .5 * scale,
                 "fill": "none", "stroke": COLORS[color], "stroke-width": .4 * scale}
        if color == "amber":
            attrs["stroke-dasharray"] = f"{1.3 * scale:g} {.7 * scale:g}"
        element(layer, "rect", attrs)
    radius = 2.6 * scale
    x = max(sheet[0] + radius, min(sheet[0] + sheet[2] - radius, box.x + box.w + 3.5 * scale))
    y = max(sheet[1] + radius, min(sheet[1] + sheet[3] - radius, box.y - 2 * scale))
    element(layer, "circle", {"cx": x, "cy": y, "r": radius, "fill": COLORS[colors[0]]})
    element(layer, "text", {"x": x, "y": y + .85 * scale, "font-size": 2.55 * scale,
                            "text-anchor": "middle", "fill": "#fff"}, number)
    if "green" in colors:
        cx = x - 5.7 * scale if x + 7 * scale > sheet[0] + sheet[2] else x + 4 * scale
        element(layer, "path", {"data-inspection-check": number,
                "d": f"M {cx:g} {y:g} l {1.1*scale:g} {1.2*scale:g} {2.1*scale:g} {-2.8*scale:g}",
                "fill": "none", "stroke": COLORS["green"], "stroke-width": .75 * scale,
                "stroke-linecap": "round", "stroke-linejoin": "round"})


def draw_overlay(svg, bridge, review, highlight_pass):
    original, box, width, height = read_drawing(svg)
    labels, contexts = resolve_labels(original)
    root = ET.Element(svg_tag("svg"), {"role": "img"})
    element(root, "title", {}, f"Inspection overlay · {bridge['part']} · {bridge['revision']}")
    viewport = {"width": f"{width:g}", "height": f"{height:g}", "x": "0", "y": "0"}
    original.attrib.update(viewport)
    root.append(original)
    layer = element(root, "svg", {**viewport, "viewBox": original.get("viewBox"), "font-family": "sans-serif",
                                  "preserveAspectRatio": original.get("preserveAspectRatio", "xMidYMid meet")})
    scale = max(box[2] / width, box[3] / height)
    panel = element(root, "g", {"transform": f"translate({width:g},0)", "font-family": "monospace"})
    background = element(panel, "rect", {"width": PANEL_WIDTH, "fill": "#f4f6f8"})
    y = 9

    def panel_text(text, *, color="#253142", bold=False, indent=5):
        nonlocal y
        text = clean(text)
        width = 23 if any(unicodedata.east_asian_width(c) in {"W", "F"} for c in text) else 46
        for line in textwrap.wrap(text, width=width, break_long_words=True) or [""]:
            element(panel, "text", {"x": indent, "y": y, "font-size": 3.1, "fill": color,
                                    "font-weight": "bold" if bold else "normal"}, line)
            y += 4.6

    panel_text("Inspection results", bold=True)
    panel_text(f"{bridge['part']} · Rev {bridge['revision']}")
    panel_text(f"{review['identity']['supplier']} · Lot {review['identity']['lot']}")
    y += 2
    results = defaultdict(list)
    for row in review["results"]:
        results[row["characteristic"]].append(row)
    locations = {}
    for number, characteristic in enumerate(bridge["characteristics"], 1):
        key = characteristic["id"]
        bound = binding_box(characteristic["binding"], labels, contexts, box)
        rows = [(row, *outcome(row)) for row in results[key]]
        visible = [(row, color, label) for row, color, label in rows if highlight_pass or color != "green" or not bound]
        if not visible:
            locations[key] = f"{characteristic['binding']['view']} · {characteristic['binding']['dimension_id']} (pass hidden)"
            continue
        locations[key] = f"Drawing marker {number}" if bound else "No verified SVG location"
        if bound:
            colors = [color for color in COLORS if any(item[1] == color for item in visible)]
            draw_outline(layer, bound, colors, number, scale, box)
        panel_text(f"{number} · {key}" if bound else f"Unmapped · {key}", bold=True)
        for row, color, label in visible:
            value = f" · {row['measured_mm']} mm" if row["measured_mm"] is not None else ""
            panel_text(f"{label} · {row['sample']}{value}", color=COLORS[color], indent=7)
        y += 1.5
    for row in review["unmatched_rows"]:
        panel_text(f"Unmatched row {row['row']} · {row['characteristic']} · {row['sample']}", color=COLORS["amber"])
    for dim in bridge["unresolved_dimensions"]:
        panel_text(f"Outside specification · {dim['id']} · {dim['reason']}", color=COLORS["amber"])
    if not highlight_pass:
        panel_text("Passing samples are listed in report.html.")
    full_height = max(height, y + 5)
    full_width = width + PANEL_WIDTH
    background.set("height", f"{full_height:g}")
    root.attrib.update({"width": f"{full_width:g}mm", "height": f"{full_height:g}mm",
                        "viewBox": f"0 0 {full_width:g} {full_height:g}"})
    return ET.tostring(root, encoding="unicode"), locations


def render_html(filename, review, bridge, locations):
    def esc(value):
        return escape(clean(value))

    def row(values):
        return "<tr>" + "".join(f"<td>{esc(value)}</td>" for value in values) + "</tr>"

    sheet = review["source"].get("worksheet", {}).get("sheet")
    def source_ref(number):
        return f"{sheet} · {number}" if sheet else str(number)

    identity = review["identity"]
    records = []
    for item in review["results"]:
        value = item["measured_mm"]
        records.append(row([item["characteristic"], item["sample"], outcome(item)[1], item["computed_result"],
                            f"{value} mm" if value is not None else "—", ", ".join(item["reasons"]),
                            ", ".join(map(source_ref, item["source_rows"])) or "—", item["drawing_ref"], locations[item["characteristic"]]]))
    for item in review["unmatched_rows"]:
        records.append(row([item["characteristic"], item["sample"], "UNMATCHED", "—", "—",
                            ", ".join(item["reasons"]), source_ref(item["row"]), "—", "No verified SVG location"]))
    for item in bridge["unresolved_dimensions"]:
        records.append(row([item["id"], "—", "OUTSIDE SPECIFICATION", "—", "—", item["reason"], "—", item["name"], "—"]))
    heading = " · ".join(esc(identity[key]) for key in ("part", "revision", "lot", "supplier"))
    src = esc(quote(filename, safe=""))
    headers = ("Characteristic", "Sample", "Annotation", "Buyer result", "Measured", "Reasons", "Source row", "Drawing reference", "Location")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Inspection drawing · {heading}</title><style>
body{{font:16px/1.45 system-ui,sans-serif;color:#253142;margin:2rem auto;padding:0 1rem;max-width:90rem}}
figure{{margin:1.5rem 0}}img{{display:block;max-width:100%;height:auto;border:1px solid #aab3bc}}
.scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse}}th,td{{padding:.55rem;text-align:left;border-bottom:1px solid #c8d0d9;overflow-wrap:anywhere}}
th{{background:#edf1f4}}p,td{{font-variant-numeric:tabular-nums}}
</style><main><h1>Inspection drawing</h1><p>{heading}</p><figure><a href="{src}"><img src="{src}" alt="Annotated inspection drawing and sample markers"></a></figure>
<h2>Reviewed samples</h2><div class="scroll"><table><thead><tr>{''.join(f'<th scope="col">{h}</th>' for h in headers)}</tr></thead>
<tbody>{''.join(records)}</tbody></table></div><p>Requirements SHA-256 <code>{esc(bridge['requirements_sha256'])}</code></p></main></html>"""


def annotate(data):
    bridge, review = data["bridge"], data["review"]
    # Use the same identity, sample coverage, and exclusive source-row checks as incoming-inspection diff.
    _validated_indexes(review, "inspection", allow_worksheet=True)
    spec = {item["id"]: item for item in bridge["characteristics"]}
    for row in review["results"]:
        if any(row[field] != spec[row["characteristic"]][field] for field in ("drawing_ref", "unit", "lower", "upper")):
            raise ValueError("Review result does not match its characteristic and drawing reference.")
    svg, locations = draw_overlay(data["svg"], bridge, review, data["highlight_pass"])
    return {"svg": svg, "html": render_html(data["filename"], review, bridge, locations)}


if __name__ == "__main__":
    try:
        answer = annotate(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError, OverflowError, ET.ParseError) as error:
        answer = {"success": False, "error": str(error)}
    print(json.dumps(answer, ensure_ascii=True))
