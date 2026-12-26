import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from photocraft_connector.errors import ConnectorError

from effectcraft_connector import client
from effectcraft_connector.settings import Settings


class FakeCli:
    """Stands in for `subprocess.run`: keeps what was sent and answers like effectcraft-cli."""

    def __init__(self, errors: list[str] | None = None, code: int = 0, stderr: str = "", writes: bool = True) -> None:
        self.errors, self.code, self.stderr, self.writes = errors or [], code, stderr, writes
        self.args: list[str] = []
        self.steps: list[dict[str, Any]] = []

    def __call__(self, args: list[str], input: str, **_: Any) -> subprocess.CompletedProcess[str]:
        self.args, self.steps = args, json.loads(input or "[]")
        results = [
            {"command": step["command"], "result": {"text": self.errors} if step["command"] == "expr.errors" else n}
            for n, step in enumerate(self.steps)
        ]
        if self.writes:
            Path(args[args.index("--out" if "--out" in args else "--save-as") + 1]).write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess(args, self.code, json.dumps({"result": results}), self.stderr)


def use(monkeypatch: pytest.MonkeyPatch, cli: FakeCli) -> FakeCli:
    monkeypatch.setattr(subprocess, "run", cli)
    return cli


def test_settings_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EFFECTCRAFT_CLI", "C:/other/effectcraft-cli.exe")
    assert Settings().effectcraft_cli == Path("C:/other/effectcraft-cli.exe")
    monkeypatch.setenv("EFFECTCRAFT_CLI", "")
    assert Settings().effectcraft_cli.name == "effectcraft-cli.exe"


def test_save_sends_the_commands_and_returns_their_results(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cli = use(monkeypatch, FakeCli())
    project = client.Project(1080, 1920, 10)
    project.cmd("layer.newText", text="Ä „a“ $5")
    assert project.save(tmp_path / "new folder" / "a.ecproj") == [1]
    assert cli.steps[0] == {
        "command": "comp.new",
        "params": {"name": "Main", "width": 1080, "height": 1920, "frameRate": 30, "duration": 10},
    }
    assert cli.steps[1] == {"command": "layer.newText", "params": {"text": "Ä „a“ $5"}}
    assert [step["params"]["time"] for step in cli.steps[2:]] == [0, 10 - 1 / 30]
    assert project.save(tmp_path / "b.ecproj") == [1]  # a second save sends the same commands


def test_expression_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use(monkeypatch, FakeCli(errors=["ReferenceError: nosuch — layer 'Time'"]))
    with pytest.raises(ConnectorError, match="nosuch — layer 'Time'"):
        client.Project(64, 64, 1).save(tmp_path / "a.ecproj")


def test_failed_command_keeps_the_whole_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    message = "effectcraft-cli run: layer.newText: unknown parameter(s) `bogus`; accepted: " + "x" * 2000
    use(monkeypatch, FakeCli(code=1, stderr=message))
    with pytest.raises(ConnectorError) as error:
        client.Project(64, 64, 1).save(tmp_path / "a.ecproj")
    assert str(error.value) == message


def test_missing_effectcraft(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(client, "CLI", tmp_path / "none.exe")
    with pytest.raises(ConnectorError, match="EffectCraft not found"):
        client.variable_fonts()


@pytest.mark.parametrize(("name", "wanted"), [("a.webm", ["webm"]), ("a.MOV", ["prores", "--prores", "4444"])])
def test_render_format_follows_the_suffix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, wanted: list[str]
) -> None:
    cli = use(monkeypatch, FakeCli())
    out = tmp_path / "out" / name
    client.render("a.ecproj", out)
    start = cli.args.index("--format") + 1
    assert cli.args[start : start + len(wanted)] == wanted
    assert out.read_text(encoding="utf-8") == "new"


def test_render_refuses_another_format(tmp_path: Path) -> None:
    with pytest.raises(ConnectorError, match=r"\.webm, \.mov"):
        client.render("a.ecproj", tmp_path / "a.mp4")


def test_an_old_file_does_not_hide_that_nothing_was_written(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    out = tmp_path / "a.png"
    out.write_text("old", encoding="utf-8")
    use(monkeypatch, FakeCli(writes=False))
    with pytest.raises(ConnectorError, match="did not write"):
        client.frame("a.ecproj", 0, out)
    use(monkeypatch, FakeCli())
    client.frame("a.ecproj", 0, out)
    assert out.read_text(encoding="utf-8") == "new"
