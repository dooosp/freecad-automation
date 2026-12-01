"""Regenerate the archived top-face reference with FreeCAD's Python, Part and Pillow."""

import argparse
import hashlib
import json
import math
import sys
import tomllib
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages/vision-inspection/src"
sys.path.insert(0, str(PACKAGE))
from manufacturing_vision_studio.canonical_png import encode_png


def render(step):
    import FreeCAD as App
    import Part

    config_bytes = (ROOT / "configs/examples/quality_pass_bracket.toml").read_bytes()
    recipe = tomllib.loads(config_bytes.decode())
    shape = Part.read(str(step))
    if not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("Expected one valid bracket solid")
    z = shape.BoundBox.ZMax
    faces = [f for f in shape.Faces if abs(f.BoundBox.ZMin - z) < 1e-5]
    if len(faces) != 1 or len(faces[0].Wires) != 3:
        raise ValueError("Expected one upper planar face with two aperture wires")
    face = faces[0]
    scale, margin = 2, 16
    width, height = 352, 232

    def pixel(x, y):
        return round(margin + scale * x), round(height - margin - scale * y)

    image = Image.new("RGB", (width, height), (31, 41, 50))
    draw = ImageDraw.Draw(image)
    draw.polygon(
        [pixel(p.x, p.y) for p in face.OuterWire.discretize(Deflection=0.05)],
        fill=(165, 178, 185),
        outline=(219, 230, 235),
    )
    features = []
    for wire in face.Wires:
        if wire.isSame(face.OuterWire):
            continue
        (edge,) = wire.Edges
        rim = edge.Curve
        if not isinstance(rim, Part.Circle):
            raise ValueError("Expected a circular upper aperture")
        (cylinder,) = [
            f.Surface
            for f in shape.Faces
            if isinstance(f.Surface, Part.Cylinder)
            and math.dist(
                (f.Surface.Center.x, f.Surface.Center.y), (rim.Center.x, rim.Center.y)
            )
            < 1e-5
        ]
        (spec,) = [
            s
            for s in recipe["shapes"]
            if s["type"] == "cylinder"
            and math.isclose(s["radius"], cylinder.Radius)
            and math.dist(s["position"][:2], (rim.Center.x, rim.Center.y)) < 1e-5
        ]
        center = pixel(rim.Center.x, rim.Center.y)
        radius = round(rim.Radius * scale)
        cx, cy = center
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius), fill=(55, 70, 79)
        )
        bore = round(cylinder.Radius * scale)
        draw.ellipse((cx - bore, cy - bore, cx + bore, cy + bore), fill=(31, 41, 50))
        pad = (
            radius + 3
        )  # Three pixels of adjacent face around the measured aperture rim.
        features.append(
            {
                "feature_id": spec["id"],
                "feature_type": "hole",
                "display_name": spec["id"].replace("_", " ").title(),
                "normalized_region": {
                    "x_min": (cx - pad) / width,
                    "y_min": (cy - pad) / height,
                    "x_max": (cx + pad + 1) / width,
                    "y_max": (cy + pad + 1) / height,
                },
            }
        )
    png = encode_png(image, mode="RGB")
    source = step.resolve()
    locator = (
        source.relative_to(ROOT).as_posix()
        if source.is_relative_to(ROOT)
        else source.name
    )
    profile = {
        "profile": "quality-pass-bracket-top/v1",
        "part_id": recipe["name"],
        "view": "top planar face, orthographic +Z, image +Y down",
        "cad_to_pixel": [[scale, 0, margin], [0, -scale, height - margin], [0, 0, 1]],
        "width_px": width,
        "height_px": height,
        "units": "mm",
        "cad_fixture": locator,
        "step_sha256": hashlib.sha256(step.read_bytes()).hexdigest(),
        "archived_recipe_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "recipe": {
            key: recipe[key]
            for key in ("config_version", "name", "shapes", "operations")
        },
        "features": sorted(features, key=lambda f: f["feature_id"]),
        "reference_sha256": hashlib.sha256(png).hexdigest(),
    }
    print(
        "FreeCAD",
        ".".join(App.Version()[:3]),
        "rendered",
        len(features),
        "measured apertures",
    )
    return {
        "reference.png": png,
        "profile.json": (json.dumps(profile, indent=2) + "\n").encode(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument(
        "--step",
        type=Path,
        default=ROOT
        / "docs/examples/quality-pass-bracket/cad/quality_pass_bracket.step",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PACKAGE / "manufacturing_vision_studio/cad_fixture",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="verify the archived STEP, view and PNG byte-for-byte",
    )
    mode.add_argument(
        "--check-view",
        action="store_true",
        help="compare a freshly exported STEP's projected image and measured hole regions to the archive",
    )
    args = parser.parse_args()
    for name, data in render(args.step).items():
        path = args.output / name
        if args.check_view and name == "profile.json":
            generated, archived = json.loads(data), json.loads(path.read_bytes())
            print(
                "Input STEP",
                generated["step_sha256"],
                "archived STEP",
                archived["step_sha256"],
            )
            for identity in ("cad_fixture", "step_sha256"):
                del generated[identity], archived[identity]
            if generated != archived:
                raise SystemExit(
                    "Projected top-face geometry or aperture regions differ"
                )
        elif args.check or args.check_view:
            if path.read_bytes() != data:
                raise SystemExit(f"Archived CAD reference differs: {name}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        print(name, hashlib.sha256(data).hexdigest())
