"""Read original numeric tokens and locate visible annotation labels in captured inputs."""

import json
import sys


def main():
    payload = json.load(sys.stdin)
    if payload["format"] == "toml":
        try:
            import tomllib
        except ImportError:
            try:
                import tomli as tomllib
            except ImportError:
                return 78
        config = tomllib.loads(payload["config"], parse_float=str)
    else:
        config = json.loads(payload["config"], parse_float=str, parse_int=str)

    from drawing_labels import binding_box, read_drawing, resolve_labels
    root, sheet, _, _ = read_drawing(payload["svg"])
    labels, contexts = resolve_labels(root)
    resolved = []
    for (dimension, view), nodes in labels.items():
        if len(nodes) != 1 or not view:
            continue
        label = nodes[0]
        binding = {
            "dimension_id": dimension, "view": view,
            "feature_id": label.get("data-feature-id"),
            "svg_element_id": label.get("id"),
            "svg_annotation_id": label.get("data-annotation-id"),
            "bbox": None,
        }
        box = binding_box(binding, labels, contexts, sheet)
        if box is not None:
            binding["bbox"] = [box.x, box.y, box.x + box.w, box.y + box.h]
        resolved.append(binding)
    nominals = []
    for item in config.get("quality", {}).get("critical_dimensions", []):
        value = item.get("target_mm")
        nominals.append(str(value) if isinstance(value, (int, str)) and not isinstance(value, bool) else None)
    json.dump({"nominals": nominals, "labels": resolved}, sys.stdout, allow_nan=False)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, TypeError, ValueError) as error:
        sys.exit(str(error))
