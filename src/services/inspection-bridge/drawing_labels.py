"""Find visible FreeCAD dimension labels and their bounds in the source sheet viewBox."""

import math
from collections import defaultdict
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from _report_drawing_sheet import validate_drawing_svg
from svg_common import elem_bbox_approx, local_tag, svg_contexts, svg_tag


UNITS_MM = {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": 25.4 / 96, "": 25.4 / 96}
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"


def length_mm(value, fallback):
    match = re.fullmatch(r"(" + NUMBER + r")(mm|cm|in|pt|pc|px)?", (value or str(fallback)).strip())
    if not match:
        raise ValueError("The SVG needs a finite absolute sheet size.")
    size = float(match[1]) * UNITS_MM[match[2] or ""]
    if not math.isfinite(size) or size <= 0:
        raise ValueError("Invalid SVG physical sheet size.")
    return size


def read_drawing(svg):
    root = ET.fromstring(validate_drawing_svg(svg))
    if root.tag != svg_tag("svg"):
        raise ValueError("The drawing needs the SVG namespace.")
    for node in root.iter():
        name = local_tag(node).lower()
        if (name in {"animate", "animatetransform", "animatemotion", "animatecolor", "set", "discard"}
                or any(k.rsplit("}", 1)[-1].lower().startswith("on") for k in node.attrib)):
            raise ValueError("The annotated drawing must contain only static SVG content.")
    values = re.split(r"[\s,]+", root.get("viewBox", "").strip())
    if len(values) != 4 or any(not re.fullmatch(NUMBER, v) for v in values):
        raise ValueError("The drawing needs an explicit four-number SVG viewBox.")
    box = [float(v) for v in values]
    if not all(math.isfinite(v) for v in box) or min(box[2:]) <= 0:
        raise ValueError("Invalid SVG viewBox.")
    return root, box, length_mm(root.get("width"), box[2]), length_mm(root.get("height"), box[3])


def resolve_labels(root):
    """Index annotated, visible text in the coordinate system of the source viewBox."""
    parents = {child: parent for parent in root.iter() for child in parent}
    labels = defaultdict(list)
    # This reader implements the CAD generator's presentation attributes and affine transforms.
    # A stylesheet may change visibility, text metrics, or positions through arbitrary selectors.
    if any("".join(style.itertext()).strip() for style in root.iter(svg_tag("style"))):
        return labels, {}
    try:
        contexts = svg_contexts(root)
    except (ValueError, OverflowError):
        # Keep the original sheet visible, but omit geometry whose page transform cannot be reproduced.
        return labels, {}
    for label in root.iter(svg_tag("text")):
        dimension = label.get("data-dim-id")
        # Plain text runs share their parent's placement. Per-run coordinates or styling
        # need a text layout engine and cannot use the parent's bounding box.
        positioned_runs = any(child.tag != svg_tag("tspan") or child.attrib
                              for child in label.iter() if child is not label)
        if (not dimension or label.get("data-annotation-role", "label") != "label" or positioned_runs
                or not all(re.fullmatch(NUMBER, label.get(axis, "")) for axis in ("x", "y"))):
            continue
        view = None
        node = label
        fill = None
        while node is not None:
            style = {k.strip().lower(): v.strip().lower().removesuffix("!important").strip()
                     for k, v in (rule.split(":", 1) for rule in node.get("style", "").split(";") if ":" in rule)}
            props = {**node.attrib, **style}
            if fill is None and props.get("fill", "inherit") != "inherit":
                fill = props["fill"]
            if (local_tag(node) in {"defs", "symbol", "clipPath", "mask", "pattern"}
                    or (node is not root and local_tag(node) == "svg")
                    or props.get("display", "inline") != "inline"
                    or props.get("visibility", "visible") != "visible"
                    or any(not positive_opacity(props.get(key, "1")) for key in ("opacity", "fill-opacity"))
                    or any(k in props for k in ("clip-path", "mask", "filter", "textLength", "dx", "dy",
                           "rotate", "writing-mode", "baseline-shift", "dominant-baseline", "alignment-baseline",
                           "letter-spacing", "word-spacing", "transform-origin"))
                    or any(k in style for k in ("font", "transform", "x", "y"))):
                break
            if view is None:
                if node.get("id", "").startswith("drawing-view-"):
                    view = node.get("id")[len("drawing-view-"):]
                else:
                    view = next((token[len("dimensions-"):] for token in node.get("class", "").split()
                                 if token.startswith("dimensions-")), node.get("data-view"))
            if node is root:
                if fill is None or re.fullmatch(r"#[\da-fA-F]{6}|#[\da-fA-F]{3}|black|white", fill):
                    labels[(dimension, view)].append(label)
                break
            node = parents.get(node)
    return labels, contexts


def positive_opacity(value):
    number = value.strip().removesuffix("%")
    return bool(re.fullmatch(NUMBER, number) and float(number) > 0)


def binding_box(binding, labels, contexts, sheet):
    if binding is None:
        return None
    matches = [label for label in labels.get((binding["dimension_id"], binding["view"]), [])
               if (not binding["svg_element_id"] or label.get("id") == binding["svg_element_id"])
               and (not binding["svg_annotation_id"] or label.get("data-annotation-id") == binding["svg_annotation_id"])
               and (not label.get("data-feature-id") or label.get("data-feature-id") == binding["feature_id"])]
    if len(matches) != 1:
        return None
    try:
        box = elem_bbox_approx(matches[0], contexts)
    except (ValueError, OverflowError):
        return None
    if not box or not all(math.isfinite(v) for v in (box.x, box.y, box.w, box.h)) or min(box.w, box.h) <= 0:
        return None
    x, y = box.center()
    if not (sheet[0] <= x <= sheet[0] + sheet[2] and sheet[1] <= y <= sheet[1] + sheet[3]):
        return None
    # A separately supplied sheet-space rectangle must still identify this exact label.
    recorded = binding["bbox"]
    if recorded is not None:
        x1, y1, x2, y2 = recorded
        if not (x1 <= x <= x2 and y1 <= y <= y2 and x1 < x2 and y1 < y2):
            return None
    return box
