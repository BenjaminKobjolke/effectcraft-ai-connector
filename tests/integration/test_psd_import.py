"""Rebuilds PSDs with the installed PhotoCraft and EffectCraft; skipped where one is missing."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from photocraft_connector import client as photocraft
from photocraft_connector.errors import ConnectorError
from PIL import Image, ImageChops

from effectcraft_connector import client
from effectcraft_connector.psd import add_psd

pytestmark = pytest.mark.skipif(
    not client.CLI.is_file() or not photocraft.CLI.is_file(), reason="EffectCraft or PhotoCraft not installed"
)

LABEL, BOLD = {"wght": 600, "wdth": 100}, {"wght": 700, "wdth": 100}
AXES = {
    "Date": LABEL,
    "Distance": {"wght": 900, "wdth": 115},
    "Time": BOLD,
    "Best Pace": BOLD,
    "Time Label": LABEL,
    "Best Pace Label": LABEL,
}
SQUARES = {
    "subpaths": [
        {"closed": True, "knots": [[20, 20], [180, 20], [180, 180], [20, 180]]},
        {"closed": True, "knots": [[60, 60], [60, 140], [140, 140], [140, 60]]},  # turns the other way
    ]
}


def still(psd: Path, axes: Mapping[str, Mapping[str, float]], out: Path) -> Path:
    with Image.open(psd.with_suffix(".png")) as image:
        project = client.Project(*image.size, 1)
    add_psd(project, psd, axes)
    project.save(out.with_suffix(".ecproj"))
    client.frame(out.with_suffix(".ecproj"), 0, out)
    return out


def difference(one: Path, other: Path) -> tuple[float, int]:
    """Mean and largest difference of a pixel, 0 to 255, on white: there both text and shadow show."""
    flat = []
    for path in (one, other):
        with Image.open(path) as image:
            ground = Image.new("RGBA", image.size, "white")
            ground.alpha_composite(image.convert("RGBA"))
            flat.append(ground.convert("RGB"))
    red, green, blue = ImageChops.difference(*flat).split()
    counts = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()
    mean = sum(value * count for value, count in enumerate(counts)) / sum(counts)
    largest = max(value for value, count in enumerate(counts) if count)
    print(f"difference on white: mean {mean:.2f}, largest {largest} of 255")
    return mean, largest


def layers(ecproj: Path) -> list[str]:
    done: Any = client._effectcraft(["info", "--project", str(ecproj)])
    return [layer["name"] for layer in done["activeComp"]["layers"]]


def test_run_overlay_looks_like_its_png(fixtures: Path, tmp_path: Path) -> None:
    out = still(fixtures / "run.psd", AXES, tmp_path / "run.png")
    mean, largest = difference(fixtures / "run.png", out)
    # Measured with EffectCraft 0.27.0: 0.74 and 105. The largest ones are single pixels at the edges of letters.
    assert mean < 1 and largest < 130
    names = ["Best Pace", "Best Pace Label", "Time", "Time Label", "Distance", "Date"]
    assert layers(out.with_suffix(".ecproj")) == [*names, "Finish Flag", "Finish Disc", "Route"]


def test_variable_font_without_axes(fixtures: Path) -> None:
    with pytest.raises(ConnectorError, match="variable font, so its axes"):
        add_psd(client.Project(1080, 1920, 1), fixtures / "run.psd", {})


def build(png: Path, *commands: tuple[str, dict[str, Any]]) -> Path:
    """A PSD made of these commands; the empty pixel layer of a new document is hidden."""
    doc = photocraft.Doc(200, 200)
    doc.cmd("layer.setProps", visible=False)
    for command, params in commands:
        doc.cmd(command, **params)
    doc.save(png)
    return png.with_suffix(".psd")


def test_shapes_strokes_opacity_and_same_names(tmp_path: Path) -> None:
    stroke = {"width": 6, "color": "#00ff00", "align": "center", "join": "round", "opacity": 60}
    text = {"x": 20, "y": 190, "text": "Hi $5", "font": "Roboto", "fontStyle": "Bold Italic", "size": 40}
    psd = build(
        tmp_path / "a.png",
        ("shape.create", {"kind": "path", "path": SQUARES, "fill": "#ff0000", "stroke": stroke, "name": "Same"}),
        ("layer.setProps", {"opacity": 0.5}),
        (
            "shape.create",
            {"kind": "ellipse", "rect": [70, 80, 60, 40], "fill": "#0000ff", "stroke": None, "name": "Same"},
        ),
        (
            "layer.layerStyle.dropShadow",
            {"color": "#000000", "distance": 8, "size": 0, "angle": 90, "useGlobalLight": False},
        ),
        ("type.create", {**text, "color": "#ffffff", "name": "Text"}),
    )
    out = still(psd, {}, tmp_path / "b.png")
    assert difference(tmp_path / "a.png", out)[0] < 1
    assert layers(out.with_suffix(".ecproj")) == ["Text", "Same", "Same"]


def test_open_path_keeps_its_direction_for_a_trim(tmp_path: Path) -> None:
    path = {"subpaths": [{"closed": False, "knots": [[180, 100], [20, 100]]}]}
    stroke = {"width": 10, "color": "#00ff00", "align": "center", "cap": "round"}
    psd = build(
        tmp_path / "a.png",
        ("shape.create", {"kind": "path", "path": path, "fill": None, "stroke": stroke, "name": "Route"}),
    )
    project = client.Project(200, 200, 1)
    add_psd(project, psd, {})
    project.cmd("layer.addShapeItem", layer="Route", kind="trim")
    project.cmd("prop.set", layer="Route", path="contents/trim/end", value=50)
    project.save(tmp_path / "a.ecproj")
    client.frame(tmp_path / "a.ecproj", 0, tmp_path / "half.png")
    with Image.open(tmp_path / "half.png") as image:
        box = image.convert("RGBA").getbbox()
    assert box is not None and 90 <= box[0] <= 97 and box[2] >= 184


@pytest.mark.parametrize(
    ("command", "params"),
    [
        ("layer.newFillLayer.solidColor", {"color": "#ff0000"}),
        ("type.create", {"x": 9, "y": 90, "text": "a\nb", "font": "Roboto", "size": 20}),
        ("type.create", {"x": 9, "y": 90, "box": [9, 9, 90, 90], "text": "a", "font": "Roboto", "size": 20}),
        ("shape.create", {"rect": [9, 9, 50, 50], "fill": {"gradient": {"stops": [[0, "#000000"], [1, "#ffffff"]]}}}),
    ],
)
def test_refused_layers(tmp_path: Path, command: str, params: dict[str, Any]) -> None:
    psd = build(tmp_path / "a.png", (command, params), ("layer.setProps", {"name": "Odd"}))
    with pytest.raises(ConnectorError, match='"Odd"'):
        add_psd(client.Project(200, 200, 1), psd, {})
