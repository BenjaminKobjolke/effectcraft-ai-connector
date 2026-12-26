"""`add_psd` with made-up answers of PhotoCraft: which commands it adds, and what it refuses."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from photocraft_connector import client as photocraft
from photocraft_connector.errors import ConnectorError

from effectcraft_connector import psd
from effectcraft_connector.client import Project

COLOR = {"alpha": 1.0, "c": [1.0, 0.5, 0.0, 0.0], "mode": "Rgb"}
SHADOW = {
    "DropShadow": {
        "angle": 90.0,
        "anti_alias": False,
        "color": COLOR,
        "common": {"blend": "LinearBurn", "enabled": True, "opacity": 0.9},
        "contour": "Linear",
        "distance": 2.0,
        "knocks_out": True,
        "noise": 0.0,
        "size": 22.0,
        "spread": 0.25,
        "use_global_light": False,
    }
}
LAYER = {"blend": "Normal", "clipped": False, "fill": 1.0, "hasMask": False, "hasVectorMask": False, "visible": True}


def knot(x: float, y: float) -> dict[str, Any]:
    return {"anchor": [x, y], "in": [x - 1, y], "out": [x + 1, y], "smooth": True}


def square(*corners: tuple[float, float], closed: bool = True) -> dict[str, Any]:
    return {"closed": closed, "op": "combine", "knots": [knot(x, y) for x, y in corners]}


def shape(name: str = "Shape", **layer: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    path = {"fillRule": "nonzero", "inverted": False, "subpaths": [square((0, 0), (10, 0), (10, 10), (0, 10))]}
    info = {"bounds": [0, 0, 10, 10], "fill": "#ff0000", "stroke": None, "path": path}
    return {**LAYER, "id": 1, "kind": "Shape", "name": name, "opacity": 1.0, **layer}, info


def text(name: str = "Text", family: str = "Roboto", **layer: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    style = {
        **psd.PLAIN_STYLE,
        "color": COLOR,
        "font_family": family,
        "postscript_name": f"{family}-Bold",
        "size_pt": 60.0,
    }
    info = {
        "lines": [{}],
        "orientation": "Horizontal",
        "paragraphs": [{"style": dict(psd.PLAIN_PARAGRAPH)}],
        "pxPerPt": 2.0,
        "runs": [{"style": style}],
        "shape": "Point",
        "text": "$5",
        "transform": [1.0, 0.0, 0.0, 1.0, 84.0, 1408.0],
        "warp": None,
    }
    return {**LAYER, "id": 2, "kind": "Type", "name": name, "opacity": 1.0, **layer}, info


def commands(
    monkeypatch: pytest.MonkeyPatch, *layers: tuple[dict[str, Any], dict[str, Any]], axes: Any = None
) -> list[tuple[str, dict[str, Any]]]:
    """What `add_psd` adds for these layers, topmost first."""
    layers = copy.deepcopy(layers)
    monkeypatch.setattr(photocraft, "call", lambda args: json.dumps({"layers": [layer for layer, _ in layers]}))
    monkeypatch.setattr(photocraft, "run", lambda args: [info for layer, info in layers if layer["visible"]])
    monkeypatch.setattr(psd, "variable_fonts", lambda: {"Roboto": False, "Acumin": True})
    project = Project(64, 64, 1)
    psd.add_psd(project, Path("a.psd"), axes or {})
    return [(step["command"], step["params"]) for step in project.commands[1:]]


def values(found: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    return {params["path"]: params["value"] for command, params in found if command == "prop.set"}


def test_bottom_layer_comes_first_and_hidden_ones_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    hidden = shape("Hidden", visible=False, blend="Screen")
    found = commands(monkeypatch, text("Top"), hidden, shape("Bottom"))
    assert found[0] == ("edit.deselectAll", {})
    assert [params["name"] for command, params in found if command == "layer.rename"] == ["Bottom", "Top"]


def test_only_hidden_layers(monkeypatch: pytest.MonkeyPatch) -> None:
    assert commands(monkeypatch, shape(visible=False)) == [("edit.deselectAll", {})]


def test_text(monkeypatch: pytest.MonkeyPatch) -> None:
    found = commands(monkeypatch, text())
    assert ("layer.newText", {"text": "$5", "position": [84.0, 1408.0]}) in found
    style = next(params for command, params in found if command == "layer.setText")
    assert style == {
        "layer": "#1",
        "font": "Roboto-Bold",
        "size": 120.0,
        "fill": [1.0, 0.5, 0.0],
        "justify": "left",
    }


def test_variable_font_needs_axes(monkeypatch: pytest.MonkeyPatch) -> None:
    found = commands(monkeypatch, text("Time", "Acumin"), axes={"Time": {"wght": 700}})
    style = next(params for command, params in found if command == "layer.setText")
    assert (style["font"], style["variations"]) == ("Acumin", {"wght": 700})
    with pytest.raises(ConnectorError, match='"Time".*axes'):
        commands(monkeypatch, text("Time", "Acumin"))


def test_missing_font(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConnectorError, match='"Time".*Nowhere'):
        commands(monkeypatch, text("Time", "Nowhere"))


def test_shape_with_stroke(monkeypatch: pytest.MonkeyPatch) -> None:
    layer, info = shape(opacity=0.5)
    info["stroke"] = {**psd.PLAIN_STROKE, "cap": "round", "fill": "#a8ff00", "join": "bevel", "miterLimit": 100.0}
    info["stroke"] |= {"opacity": 80.0, "width": 18.0}
    found = values(commands(monkeypatch, (layer, info)))
    stroke = "contents/group/contents/stroke"
    assert {found[f"{stroke}/{key}"] for key in ("color", "width", "opacity")} == {"#a8ff00", 18.0, 80.0}
    assert (found[f"{stroke}/cap"], found[f"{stroke}/join"]) == (1, 2)
    assert found["contents/group/contents/fill/color"] == "#ff0000"
    assert found["transform/anchor"] == found["transform/position"] == [5.0, 5.0]
    assert found["transform/opacity"] == 50.0
    path = found["contents/group/contents/path/path"]["v"]
    assert path["closed"] and path["vertices"][1] == [10, 0]
    assert path["in_tangents"][1] == [-1, 0] and path["out_tangents"][1] == [1, 0]


def test_subpaths_that_turn_the_other_way_do_not_cut_a_hole(monkeypatch: pytest.MonkeyPatch) -> None:
    layer, info = shape()
    info["path"]["subpaths"].append(square((2, 2), (2, 8), (8, 8), (8, 2)))
    found = values(commands(monkeypatch, (layer, info)))
    assert "contents/group/contents/path#2/path" in found
    assert found["contents/group/contents/path#2/direction"] == psd.REVERSED
    assert "contents/group/contents/path/direction" not in found


def test_drop_shadow(monkeypatch: pytest.MonkeyPatch) -> None:
    found = values(commands(monkeypatch, shape(effects={"enabled": True, "data": [SHADOW]})))
    assert {key.rsplit("/", 1)[1]: value for key, value in found.items() if key.startswith("layerStyles")} == {
        "blendMode": 5,
        "color": [1.0, 0.5, 0.0],
        "opacity": 90.0,
        "useGlobalLight": False,
        "angle": 90.0,
        "distance": 2.0,
        "spread": 25.0,
        "size": 22.0,
        "noise": 0.0,
        "knocksOut": True,
    }


def test_switched_off_effects_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    glow = {"OuterGlow": {"common": {"enabled": False}}}
    for effects in ({"enabled": False, "data": [SHADOW]}, {"enabled": True, "data": [glow]}):
        assert "layer.style.dropShadow" not in dict(commands(monkeypatch, shape(effects=effects)))


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "Pixel"},
        {"blend": "Screen"},
        {"fill": 0.5},
        {"clipped": True},
        {"hasMask": True},
        {"effects": {"enabled": True, "data": [{"OuterGlow": {"common": {"enabled": True}}}]}},
        {"effects": {"enabled": True, "data": [SHADOW, SHADOW]}},
        {"effects": {"enabled": True, "data": [{"DropShadow": {**SHADOW["DropShadow"], "contour": "Ring"}}]}},
    ],
)
def test_refused_layers_are_named(monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]) -> None:
    with pytest.raises(ConnectorError, match='"Odd"'):
        commands(monkeypatch, shape("Odd", **change))


@pytest.mark.parametrize(
    "change",
    [
        {"shape": "Box"},
        {"orientation": "Vertical"},
        {"warp": {"style": "Arc"}},
        {"lines": [{}, {}]},
        {"transform": [2.0, 0.0, 0.0, 2.0, 0.0, 0.0]},
        {"paragraphs": [{"style": {**psd.PLAIN_PARAGRAPH, "align": "Center"}}]},
        {"runs": [{"style": {"size_pt": 1.0}}, {"style": {"size_pt": 2.0}}]},
    ],
)
def test_refused_text_forms_are_named(monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]) -> None:
    layer, info = text("Odd")
    with pytest.raises(ConnectorError, match='"Odd"'):
        commands(monkeypatch, (layer, {**info, **change}))


def test_refused_text_style(monkeypatch: pytest.MonkeyPatch) -> None:
    layer, info = text("Odd")
    info["runs"][0]["style"]["tracking"] = 50.0
    with pytest.raises(ConnectorError, match='"Odd".*tracking'):
        commands(monkeypatch, (layer, info))


@pytest.mark.parametrize(
    ("part", "change"),
    [
        ("info", {"fill": {"gradient": {}}}),
        ("path", {"fillRule": "evenodd"}),
        ("path", {"inverted": True}),
        ("stroke", {"align": "outside"}),
        ("stroke", {"dashes": [2.0]}),
        ("stroke", {"fill": {"pattern": "x"}}),
    ],
)
def test_refused_shapes_are_named(monkeypatch: pytest.MonkeyPatch, part: str, change: dict[str, Any]) -> None:
    layer, info = shape("Odd")
    stroke = {**psd.PLAIN_STROKE, "cap": "butt", "fill": "#ffffff", "join": "miter", "miterLimit": 4.0}
    info["stroke"] = {**stroke, "opacity": 100.0, "width": 1.0}
    (info if part == "info" else info[part]).update(change)
    with pytest.raises(ConnectorError, match='"Odd"'):
        commands(monkeypatch, (layer, info))
