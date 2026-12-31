# EffectCraft AI Connector

Drives [EffectCraft](https://github.com/storytold/effectcraft) from Python with `effectcraft-cli`: builds a project from
commands, brings a PSD into it as live text and shape layers, and renders videos and stills with a transparent background.
EffectCraft's own PhotoCraft import turns text and shapes into pixels; here they stay editable and can be animated.

## Requirements

- Windows with EffectCraft (0.27.0 tried), [PhotoCraft](https://github.com/storytold/photocraft) for PSDs, and
  [uv](https://docs.astral.sh/uv/)
- the project [photocraft-ai-connector](../photocraft-ai-connector) in the folder beside this one
- the fonts of the PSD
- `ffmpeg` and `ffprobe` on the `PATH` for the video tests only

## Setup

```bat
install.bat
```

| Environment variable | Meaning | Default |
|---|---|---|
| `EFFECTCRAFT_CLI` | path of `effectcraft-cli.exe` | `C:\Program Files\ArtCraft\EffectCraft\effectcraft-cli.exe` |
| `PHOTOCRAFT_CLI` | path of `photocraft-cli.exe` | `C:\Program Files\PhotoCraft\photocraft-cli.exe` |

## Use from another Python project

There is no command line. Add both packages:

```toml
[project]
dependencies = ["effectcraft-ai-connector"]

[tool.uv.sources]
effectcraft-ai-connector = { path = "../effectcraft-ai-connector", editable = true }
photocraft-ai-connector = { path = "../photocraft-ai-connector", editable = true }
```

```python
from effectcraft_connector.client import Project, frame, render
from effectcraft_connector.psd import add_psd

project = Project(1080, 1920, seconds=10)
add_psd(project, "run.psd", {"Distance": {"wght": 900, "wdth": 115}})

# The line "Route" draws itself, and the text "Distance" counts with it.
project.cmd("layer.addShapeItem", layer="Route", kind="trim")
project.cmd("prop.addKey", layer="Route", path="contents/trim/end", time=0, value=0)
project.cmd("prop.addKey", layer="Route", path="contents/trim/end", time=9.6, value=100)
project.cmd("prop.setExpression", layer="Distance", path="text/sourceText", expression=EXPRESSION)

project.save("run.ecproj")
render("run.ecproj", "run.webm")
frame("run.ecproj", project.last_frame, "run-end.png")
```

| Name | What it does |
|---|---|
| `client.Project(width, height, seconds, fps=30)` | a new project with one transparent composition, `Main` |
| `Project.cmd(command, /, **params)` | adds one engine command; `effectcraft-cli commands --filter <text>` lists them |
| `Project.save(ecproj)` | runs the commands, writes the `.ecproj`, returns the commands' results in order |
| `Project.last_frame` | time of the last frame in seconds |
| `client.render(ecproj, out)` | video with alpha: `.webm` (VP9) or `.mov` (ProRes 4444) |
| `client.frame(ecproj, seconds, png)` | one transparent PNG in full size |
| `client.variable_fonts()` | `{font family: is it a variable font}` for every font EffectCraft has |
| `psd.add_psd(project, psd, axes)` | rebuilds the visible layers of a PSD on top of the composition |

Every expected failure is a `photocraft_connector.errors.ConnectorError`.

### One key drives several layers

An expression on a text layer can read the trim of another layer, so one pair of keys drives the line and every counter:

```js
(thisComp.layer("Route").content("Trim Paths 1").end.value / 100 * 0.67).toFixed(2).replace(".", ",") + " km"
```

`Trim Paths 1` is the name EffectCraft gives the first `trim` item of a layer. `figureWidth: "tabular"` in `layer.setText`
gives all digits the same width, so that the text after them stands still.

### What `add_psd` brings over

- One line of point text, left aligned, in one style. A saved PSD loses the axes of a variable font, so `axes` must have
  them by layer name; without them such a layer is an error.
- Shapes with open and closed subpaths, a fill and a centred stroke in one colour each. The anchor is in the middle of the
  shape, so a layer can be scaled around it.
- Position, name, order, opacity, and one drop shadow as an editable layer style.
- Hidden layers are left out. Everything else is an error that names the layer: pixel, fill and group layers, masks,
  blend modes, tracking, gradients, dashes, subtracted subpaths, other effects, a drop shadow that uses the global light.

A finished run overlay (1080x1920) differs from its PNG by 0.74 of 255 on average and by 105 at most, on white. The
difference is in the smoothing of edges and in the falloff of the shadow.

## Limits of EffectCraft 0.27.0

Observed on 2026-12-26; check the installed version before relying on one.

- **References to earlier results** (`"$1.layer"`) work in `engine.batch` only, not between the commands of a project.
  Use layer names, or `"#1"` for the top layer. In `engine.batch` a text that is exactly `"$5"` is taken for a reference.
- **`shape.newPath` without `layer`** adds the path to the selected shape layer. Call `edit.deselectAll` first.
- **Order:** a new layer lands above the selected one, not on top of all.
- **Names:** a new layer whose name is taken gets another one (`A 2`). `layer.rename` can give two layers one name.
- **`layer.newText` does not know `variations`**; send them with `layer.setText`. New text is centred on its position.
- **Unknown fonts, styles and axes are accepted** and drawn in another font. The PostScript name of a variable font counts
  as unknown.
- **Choices in `prop.set` are numbers**, not names. `effectcraft-cli get ... --json` lists them under `options`.
- **Expressions that fail** are kept and the text shows its plain value. `Project.save` looks for them in the first and the
  last frame only.
- **At `time = duration` the picture is empty.** The last frame is at `Project.last_frame`.
- **`trim` on several subpaths** trims all of them at once. Set `contents/trim/mode` to 1 to draw one after the other (2026-12-31).
- **Subpaths that overlap** and turn in opposite directions make a hole; in PhotoCraft they are joined. `add_psd` turns them.
- **A video leaves an empty `.effectcraft-cleanup-*` folder** beside it. `client.render` writes through a temporary folder.
- **WebM alpha** is only seen by ffmpeg with `-c:v libvpx-vp9` before `-i`. Its colours are off by a few steps of 255.

## Development

```bat
tools\run_tests.bat
tools\run_integration_tests.bat
uv run ruff check
uv run ruff format --check
uv run mypy src
```

Tests that need EffectCraft or PhotoCraft are in `tests/integration` and are skipped when a program is not installed.
