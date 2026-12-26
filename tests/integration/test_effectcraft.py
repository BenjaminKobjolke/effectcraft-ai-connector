"""Builds and renders with the installed EffectCraft; skipped where it is missing."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from photocraft_connector.errors import ConnectorError
from PIL import Image

from effectcraft_connector import client
from effectcraft_connector.client import CLI, Project, frame, render, variable_fonts

pytestmark = pytest.mark.skipif(not CLI.is_file(), reason="EffectCraft not installed")

TRIM_END = "contents/trim/end"
# The working way for a text to follow the drawing of a line; README.md quotes it.
COUNTER = (
    '(thisComp.layer("Route").content("Trim Paths 1").end.value / 100 * 0.67).toFixed(2).replace(".", ",") + " km"'
)


def animated(seconds: float = 1.5) -> Project:
    """A line that draws itself from left to right, and a counter that follows it."""
    project = Project(320, 240, seconds)
    line = [[40, 100], [280, 100]]
    project.cmd(
        "shape.newPath", vertices=line, closed=False, fill=False, stroke="#a8ff00", strokeWidth=18, name="Route"
    )
    project.cmd("layer.addShapeItem", layer="Route", kind="trim")
    for time, value in ((0, 0), (project.last_frame, 100)):
        project.cmd("prop.addKey", layer="Route", path=TRIM_END, time=time, value=value)
    project.cmd("layer.newText", text="0,67 km", name="Distance", position=[40, 200], font="Roboto", justify="left")
    project.cmd("prop.setExpression", layer="Distance", path="text/sourceText", expression=COUNTER)
    return project


def evaluated(ecproj: Path, time: float) -> str:
    args = ["get", client.COMP, "Distance", "text/sourceText", "--time", str(time), "--project", str(ecproj)]
    return str(client._effectcraft(args)["evaluated"])


def alpha(png: Path, x: int, y: int) -> int:
    with Image.open(png) as image:
        return int(image.convert("RGBA").getchannel("A").getpixel((x, y)))  # type: ignore[arg-type]


def test_line_and_counter_follow_one_key(tmp_path: Path) -> None:
    project = animated()
    project.save(tmp_path / "a.ecproj")
    assert evaluated(tmp_path / "a.ecproj", 0) == "0,00 km"
    assert evaluated(tmp_path / "a.ecproj", project.last_frame) == "0,67 km"
    frame(tmp_path / "a.ecproj", project.last_frame / 2, tmp_path / "half.png")
    frame(tmp_path / "a.ecproj", project.last_frame, tmp_path / "end.png")
    assert [alpha(tmp_path / "half.png", x, 100) for x in (60, 250)] == [255, 0]
    assert [alpha(tmp_path / "end.png", x, 100) for x in (60, 250)] == [255, 255]
    with Image.open(tmp_path / "half.png") as half, Image.open(tmp_path / "end.png") as end:
        text = (0, 150, 320, 240)
        assert half.size == end.size == (320, 240)
        assert half.crop(text).tobytes() != end.crop(text).tobytes()


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg not installed")
@pytest.mark.parametrize(("suffix", "decoder"), [(".webm", ["-c:v", "libvpx-vp9"]), (".mov", [])])
def test_video(tmp_path: Path, suffix: str, decoder: list[str]) -> None:
    animated().save(tmp_path / "a.ecproj")
    video, png = tmp_path / f"a{suffix}", tmp_path / "decoded.png"
    render(tmp_path / "a.ecproj", video)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a.ecproj", video.name]
    entries = "stream=width,height,r_frame_rate,nb_read_frames:format=duration"
    probe = ["ffprobe", "-v", "error", "-count_frames", "-show_entries", entries, "-of", "json", str(video)]
    found = json.loads(subprocess.run(probe, capture_output=True, text=True, check=True).stdout)
    stream = {"width": 320, "height": 240, "r_frame_rate": "30/1", "nb_read_frames": "45"}
    assert found["streams"] == [stream]
    assert float(found["format"]["duration"]) == 1.5
    last = ["-vf", "select=eq(n\\,44)", "-frames:v", "1", "-pix_fmt", "rgba", str(png)]
    subprocess.run(["ffmpeg", "-v", "error", *decoder, "-i", str(video), *last], check=True)
    assert (alpha(png, 2, 2), alpha(png, 160, 100)) == (0, 255)


def test_failed_command_names_itself_and_the_wrong_parameter(tmp_path: Path) -> None:
    project = Project(64, 64, 1)
    project.cmd("layer.newText", text="a", bogus=1)
    with pytest.raises(ConnectorError, match=r"layer\.newText.*`bogus`"):
        project.save(tmp_path / "a.ecproj")
    assert not (tmp_path / "a.ecproj").exists()


@pytest.mark.parametrize("expression", ["not an expression (", "nosuch.value", 'time > 0.5 ? nosuch.value : "ok"'])
def test_failed_expression(tmp_path: Path, expression: str) -> None:
    project = Project(64, 64, 1)
    project.cmd("layer.newText", text="a", name="Time")
    project.cmd("prop.setExpression", layer="Time", path="text/sourceText", expression=expression)
    with pytest.raises(ConnectorError, match="'Time'"):
        project.save(tmp_path / "a.ecproj")


def test_results_come_back_in_order(tmp_path: Path) -> None:
    project = Project(64, 64, 1)
    project.cmd("layer.newText", text="$5", name="Price")
    project.cmd("edit.deselectAll")
    text, nothing = project.save(tmp_path / "a.ecproj")
    assert "layer" in text and nothing is None


def test_variable_fonts() -> None:
    assert variable_fonts()["Inter"] is False
