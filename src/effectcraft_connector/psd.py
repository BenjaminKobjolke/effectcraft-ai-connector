"""Bring a PSD into an EffectCraft project as live text and shape layers.

EffectCraft's own import turns text and shapes into pixels. Here every visible layer is rebuilt from what PhotoCraft
reads in the PSD. What cannot be rebuilt is a `ConnectorError` with the layer's name, never left out silently.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from photocraft_connector import client as photocraft
from photocraft_connector.errors import ConnectorError

from effectcraft_connector.client import Project, variable_fonts

Json = dict[str, Any]

# A new layer lands above the selected one and becomes the selected one, so with nothing selected it is the top layer.
TOP = "#1"
GROUP = "contents/group"
ITEMS = f"{GROUP}/contents"
SHADOW = "layerStyles/dropShadow"
DETAILS = {"Shape": "shape.info", "Type": "type.info"}

# EffectCraft takes these choices as numbers. BLENDS has PhotoCraft's names in the order of EffectCraft's list.
CAPS = {"butt": 0, "round": 1, "square": 2}
JOINS = {"miter": 0, "round": 1, "bevel": 2}
BLENDS = (
    "Normal Dissolve Darken Multiply ColorBurn LinearBurn DarkerColor Lighten Screen ColorDodge LinearDodge "
    "LighterColor Overlay SoftLight HardLight VividLight LinearLight PinLight HardMix Difference Exclusion Subtract "
    "Divide Hue Saturation Color Luminosity"
).split()
REVERSED = 1

# Whatever differs from these values would be lost, so it is refused.
PLAIN_LAYER = {"blend": "Normal", "clipped": False, "fill": 1.0, "hasMask": False, "hasVectorMask": False}
PLAIN_SHADOW = {"anti_alias": False, "contour": "Linear", "use_global_light": False}
PLAIN_PATH = {"fillRule": "nonzero", "inverted": False}
PLAIN_STROKE: Json = {"align": "center", "dashes": []}
PLAIN_TEXT = {"orientation": "Horizontal", "shape": "Point", "warp": None}
PLAIN_PARAGRAPH = {"align": "Left", "first_line_indent_pt": 0.0, "start_indent_pt": 0.0}
PLAIN_STYLE: Json = {
    "baseline": "Normal",
    "baseline_shift_pt": 0.0,
    "caps": "Normal",
    "digits": "AsTyped",
    "discretionary_ligatures": False,
    "faux_bold": False,
    "faux_italic": False,
    "features": [],
    "horizontal_scale": 1.0,
    "kern": 0.0,
    "kerning": "Metrics",
    "ligatures": True,
    "rotate_roman": False,
    "strikethrough": False,
    "tracking": 0.0,
    "underline": False,
    "vertical_scale": 1.0,
}


def add_psd(project: Project, psd: str | Path, axes: Mapping[str, Mapping[str, float]]) -> None:
    """Rebuild the visible layers of `psd` on top of the project's composition, with their names and stacking order.

    `axes` is `{layer name: {"wght": 600, "wdth": 100}}`: a saved PSD loses the axes of a variable font.
    """
    info = json.loads(photocraft.call(["info", "--compact", "--detail", str(psd)]))
    layers = [layer for layer in info["layers"] if layer["visible"]]
    args: list[str] = []
    for layer in layers:
        if layer["kind"] not in DETAILS:
            raise _refused(layer["name"], f"a {layer['kind']} layer")
        _require_plain(layer["name"], layer, PLAIN_LAYER)
        args += ["--cmd", DETAILS[layer["kind"]], "--params", json.dumps({"layer": layer["id"]})]
    details = photocraft.run(["run", str(psd), *args]) if layers else []
    fonts = variable_fonts() if any(layer["kind"] == "Type" for layer in layers) else {}
    project.cmd("edit.deselectAll")
    for layer, detail in reversed(list(zip(layers, details, strict=True))):
        name = layer["name"]
        if layer["kind"] == "Shape":
            _add_shape(project, name, detail)
        else:
            _add_text(project, name, detail, fonts, axes.get(name))
        # Only a rename keeps a name that another layer has already.
        project.cmd("layer.rename", layer=TOP, name=name)
        _set(project, "transform/opacity", layer["opacity"] * 100)
        _add_effects(project, name, layer.get("effects"))


def _refused(name: str, what: str) -> ConnectorError:
    return ConnectorError(f'Layer "{name}" cannot be brought into EffectCraft: {what}')


def _require_plain(name: str, values: Json, plain: Json) -> None:
    for key, value in plain.items():
        if values.get(key) != value:
            raise _refused(name, f"{key} is {values.get(key)!r}")


def _rgb(name: str, color: Json) -> list[float]:
    _require_plain(name, color, {"mode": "Rgb", "alpha": 1.0})
    return list(color["c"][:3])


def _flat(name: str, paint: Any) -> str:
    if not isinstance(paint, str):
        raise _refused(name, "a fill or stroke that is not one colour")
    return paint


def _set(project: Project, path: str, value: Any) -> None:
    project.cmd("prop.set", layer=TOP, path=path, value=value)


def _add_text(
    project: Project, name: str, info: Json, fonts: Mapping[str, bool], axes: Mapping[str, float] | None
) -> None:
    _require_plain(name, info, PLAIN_TEXT)
    for paragraph in info["paragraphs"]:
        _require_plain(name, paragraph["style"], PLAIN_PARAGRAPH)
    *matrix, x, y = info["transform"]
    if matrix != [1, 0, 0, 1]:
        raise _refused(name, "scaled or rotated text")
    styles = [run["style"] for run in info["runs"]]
    if len(info["lines"]) != 1 or not styles or any(style != styles[0] for style in styles):
        raise _refused(name, "text that is not one line in one style")
    style = styles[0]
    _require_plain(name, style, PLAIN_STYLE)
    # EffectCraft takes any font name and draws an unknown one in another font, without an error.
    family = style["font_family"]
    if family not in fonts:
        raise _refused(name, f"EffectCraft does not have the font {family}")
    if fonts[family] and not axes:
        raise _refused(name, f"{family} is a variable font, so its axes are needed")
    # The PostScript name picks the face; a variable font is only found by its family.
    font = {"font": family, "variations": dict(axes or {})} if fonts[family] else {"font": style["postscript_name"]}
    project.cmd("layer.newText", text=info["text"], position=[x, y])
    size, fill = style["size_pt"] * info["pxPerPt"], _rgb(name, style["color"])
    project.cmd("layer.setText", layer=TOP, size=size, fill=fill, justify="left", **font)


def _add_shape(project: Project, name: str, info: Json) -> None:
    subpaths, fill, stroke = info["path"]["subpaths"], info["fill"], info["stroke"]
    _require_plain(name, info["path"], PLAIN_PATH)
    project.cmd("layer.newShape", kind="none", name=name)
    # Path points stay in the PSD's pixels; the anchor in the middle lets the layer be scaled and turned around it.
    left, top, width, height = info["bounds"]
    for path in ("transform/anchor", "transform/position"):
        _set(project, path, [left + width / 2, top + height / 2])
    project.cmd("layer.addShapeItem", layer=TOP, kind="group")
    for number, subpath in enumerate(subpaths, 1):
        _require_plain(name, subpath, {"op": "combine"})
        project.cmd("layer.addShapeItem", layer=TOP, kind="path", group=GROUP)
        path = f"{ITEMS}/path" + (f"#{number}" if number > 1 else "")
        _set(project, f"{path}/path", _path(subpath))
        # PhotoCraft joins overlapping subpaths; EffectCraft cuts a hole where they turn in opposite directions.
        if fill is not None and len(subpaths) > 1 and _area(subpath) < 0:
            _set(project, f"{path}/direction", REVERSED)
    if stroke is not None:  # before the fill: the first item is drawn on top
        _require_plain(name, stroke, PLAIN_STROKE)
        project.cmd("layer.addShapeItem", layer=TOP, kind="stroke", group=GROUP)
        values = {
            "color": _flat(name, stroke["fill"]),
            "width": stroke["width"],
            "opacity": stroke["opacity"],
            "cap": CAPS[stroke["cap"]],
            "join": JOINS[stroke["join"]],
            "miter": stroke["miterLimit"],
        }
        for key, value in values.items():
            _set(project, f"{ITEMS}/stroke/{key}", value)
    if fill is not None:
        project.cmd("layer.addShapeItem", layer=TOP, kind="fill", group=GROUP)
        _set(project, f"{ITEMS}/fill/color", _flat(name, fill))


def _path(subpath: Json) -> Json:
    """The subpath as EffectCraft stores it: handles are relative to their point."""

    def handles(side: str) -> list[list[float]]:
        return [[a - b for a, b in zip(knot[side], knot["anchor"], strict=True)] for knot in subpath["knots"]]

    return {
        "t": "Path",
        "v": {
            "closed": subpath["closed"],
            "vertices": [knot["anchor"] for knot in subpath["knots"]],
            "in_tangents": handles("in"),
            "out_tangents": handles("out"),
        },
    }


def _area(subpath: Json) -> float:
    """Signed area of the polygon through points and handles: its sign is the direction the subpath turns."""
    points = [knot[side] for knot in subpath["knots"] for side in ("in", "anchor", "out")]
    return float(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True)))


def _add_effects(project: Project, name: str, effects: Json | None) -> None:
    if not effects or not effects["enabled"]:
        return
    active = [(kind, values) for effect in effects["data"] for kind, values in effect.items()]
    active = [(kind, values) for kind, values in active if values.get("common", {}).get("enabled", True)]
    if not active:
        return
    kind, shadow = active[0]
    if len(active) > 1 or kind != "DropShadow":
        raise _refused(name, "effects other than one drop shadow: " + ", ".join(kind for kind, _ in active))
    _require_plain(name, shadow, PLAIN_SHADOW)
    blend = shadow["common"]["blend"]
    if blend not in BLENDS:
        raise _refused(name, f"a drop shadow with the blend mode {blend}")
    project.cmd("layer.style.dropShadow", layers=[TOP])
    values = {
        "blendMode": BLENDS.index(blend),
        "color": _rgb(name, shadow["color"]),
        "opacity": shadow["common"]["opacity"] * 100,
        "useGlobalLight": False,
        "angle": shadow["angle"],
        "distance": shadow["distance"],
        "spread": shadow["spread"] * 100,
        "size": shadow["size"],
        "noise": shadow["noise"] * 100,
        "knocksOut": shadow["knocks_out"],
    }
    for key, value in values.items():
        _set(project, f"{SHADOW}/{key}", value)
