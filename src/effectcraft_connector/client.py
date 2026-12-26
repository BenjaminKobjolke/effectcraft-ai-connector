"""Build an EffectCraft project with effectcraft-cli and render it with a transparent background.

    project = Project(1080, 1920, seconds=10)
    project.cmd("layer.newText", text="Hello", name="Title", position=[80, 360], justify="left")
    project.save("title.ecproj")
    render("title.ecproj", "title.webm")

`effectcraft-cli commands --filter <text>` lists the commands with their parameters; README.md has the known limits.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from photocraft_connector.errors import ConnectorError

from effectcraft_connector.settings import Settings

CLI = Settings().effectcraft_cli
COMP = "Main"
ALPHA_FORMATS = {
    ".webm": ["webm", "--webm-codec", "vp9"],
    ".mov": ["prores", "--prores", "4444"],
}


def _effectcraft(args: list[str], steps: list[dict[str, Any]] | None = None) -> Any:
    """Run effectcraft-cli with `steps` on its stdin; returns its JSON answer.

    Not photocraft_connector's `execute`: that one closes stdin and keeps only the end of a message, while EffectCraft
    names the command and the wrong parameter at the start of a long one.
    """
    try:
        done = subprocess.run(
            [str(CLI), *args, "--json"],
            input=json.dumps(steps) if steps else "",
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except FileNotFoundError as error:
        raise ConnectorError(f"EffectCraft not found: {CLI}") from error
    if done.returncode:
        raise ConnectorError(done.stderr.strip() or f"effectcraft-cli {args[0]} failed: {done.stdout.strip()}")
    return json.loads(done.stdout)


def _export(args: list[str], out: str | Path) -> None:
    """Let EffectCraft write into a temporary folder: it leaves an empty `.effectcraft-cleanup-*` folder beside a video,
    and a file of an earlier run cannot be taken for a new one."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        made = Path(tmp) / f"out{out.suffix}"
        _effectcraft([*args, "--comp", COMP, "--out", str(made)])
        if not made.is_file():
            raise ConnectorError(f"EffectCraft did not write {out}")
        shutil.move(made, out)


def variable_fonts() -> dict[str, bool]:
    """Every font family EffectCraft can use, and whether it is a variable font."""
    families = _effectcraft(["exec", "text.fonts", "--empty"])["families"]
    return {family["family"]: family["variable"] for family in families}


class Project:
    """A new project with one transparent composition, and the commands that fill it. Name every layer."""

    def __init__(self, width: int, height: int, seconds: float, fps: float = 30) -> None:
        self.commands: list[dict[str, Any]] = []
        self.last_frame = seconds - 1 / fps
        self.cmd("comp.new", name=COMP, width=width, height=height, frameRate=fps, duration=seconds)

    def cmd(self, command: str, /, **params: Any) -> None:
        self.commands.append({"command": command, "params": params})

    def save(self, ecproj: str | Path) -> list[Any]:
        """Run the commands and write the project; the result of each command, in order.

        An expression that fails is an error. The project is written all the same, to look at it in EffectCraft.
        """
        ecproj = Path(ecproj)
        ecproj.parent.mkdir(parents=True, exist_ok=True)
        # shortcut: finds an expression that fails in the first or the last frame, add times when one fails in between.
        checks = [{"command": "expr.errors", "params": {"time": time}} for time in (0, self.last_frame)]
        args = ["run", "--commands", "-", "--empty", "--save-as", str(ecproj)]
        results = [step["result"] for step in _effectcraft(args, self.commands + checks)["result"]]
        for check in results[-len(checks) :]:
            if check["text"]:
                raise ConnectorError(f"Expression failed in {ecproj}: " + "; ".join(check["text"]))
        return results[1 : -len(checks)]


def render(ecproj: str | Path, out: str | Path) -> None:
    """Write a video with alpha; the suffix of `out` sets the format: .webm (VP9) or .mov (ProRes 4444)."""
    video = ALPHA_FORMATS.get(Path(out).suffix.lower())
    if not video:
        raise ConnectorError(f"{out}: a transparent video is one of {', '.join(ALPHA_FORMATS)}")
    _export(["render", str(ecproj), "--channels", "rgba", "--format", *video], out)


def frame(ecproj: str | Path, seconds: float, png: str | Path) -> None:
    """Write one transparent PNG in full size. The last frame is at `duration - 1 / fps`; at `duration` it is empty."""
    _export(["render-frame", str(ecproj), "--transparent", "--time", str(seconds)], png)
