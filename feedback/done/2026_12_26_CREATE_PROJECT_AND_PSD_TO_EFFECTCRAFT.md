# Create the project: drive EffectCraft from Python, starting from a PSD

Written 2026-12-26 from graphics-helper.

- Plan behind it: `D:\GIT\BenjaminKobjolke\graphics-helper\claude-plans\what-would-it-take-smooth-glacier-of-74d279fa-fb31-4202-8469-c8eb22cecd96.md`
  (section "1. New package" is this file; section 2 is done in graphics-helper afterwards).
- Model for structure, tooling and style: `D:\GIT\BenjaminKobjolke\photocraft-ai-connector`.

## Why

graphics-helper makes a transparent overlay of a run as a layered PSD (route line, date, distance,
time, best pace, finish flag). It shall become an animation of a given length: the line draws itself
and the numbers count up. The result is a transparent video for the Concat editor.

EffectCraft 0.27.0 can do that and has a command line. Its own PhotoCraft import turns text and shapes
into pixels, so a PSD's layers have to be rebuilt as live text and shape layers. This package does
those two things: drive EffectCraft, and bring a PSD into it. What is specific to a run (the
counting, the line, the flag) stays in graphics-helper.

This folder is empty apart from `feedback/` and is not a git repository yet.

## 1. Create the project

1. Same scaffolding and checks as photocraft-ai-connector: uv, hatchling, ruff, mypy strict, pytest,
   `install.bat`, `update.bat`, `tools\run_tests.bat`, `tools\run_integration_tests.bat`, the changed-files analyzer.
   Python `>=3.11,<3.13`. Leave out `start.bat` and `[project.scripts]`: there is no command line yet.
2. `git init`. No GitHub repository.
3. `/coding-rules:apply` with the same rule set as photocraft-ai-connector.
4. Layout:

   ```
   pyproject.toml             name "effectcraft-ai-connector", packages = ["src/effectcraft_connector"],
                              dependency photocraft-ai-connector, [tool.uv.sources] path "../photocraft-ai-connector", editable
   src/effectcraft_connector/
     settings.py              path of effectcraft-cli.exe, env override EFFECTCRAFT_CLI, default
                              C:\Program Files\ArtCraft\EffectCraft\effectcraft-cli.exe
     client.py
     psd.py
   tests/                     unit tests; tests/integration skipped when EffectCraft or PhotoCraft is not installed
   ```

5. Reuse from photocraft-ai-connector instead of writing again: `errors.ConnectorError`, `client.execute`,
   `client.call`, `client.run`. Do not change that repo.
6. `README.md` and `CLAUDE.md`: what the package is, what other projects import, and the limits found.
7. `.claude/related-projects.md` (gitignored): `- Frontend (graphics-helper, its graphic-run skill animates run
   overlays): D:\GIT\BenjaminKobjolke\graphics-helper`

## 2. What graphics-helper will import

Keep these names, or say in the follow-up what they became.

| Name | What it does |
|---|---|
| `client.Project(width, height, seconds, fps=30)` | a new project with one transparent composition |
| `Project.cmd(command, /, **params)` | adds one engine command, like `Doc.cmd` in photocraft-ai-connector |
| `Project.save(ecproj)` | runs the commands, writes the `.ecproj`, returns the commands' results in order |
| `client.render(ecproj, out)` | writes a video with alpha; the format follows the suffix: `.webm` (VP9), `.mov` (ProRes 4444) |
| `client.frame(ecproj, seconds, png)` | writes one transparent PNG in full size |
| `psd.add_psd(project, psd, axes)` | rebuilds the PSD's visible layers in `project`, see below |

Every expected failure is a `ConnectorError`: EffectCraft not installed, a failed command (name the
command and keep EffectCraft's message), an expression that EffectCraft keeps but disables
(`expressionError`), an output file that was not written.

### `add_psd`

- Same stacking order, names, positions, sizes, colours and opacity as in the PSD, so that a still frame
  looks like the PSD's PNG export.
- **Type layers** become text layers. `axes` is `{layer name: {"wght": 600, "wdth": 100}}`: a saved PSD
  loses the axes of a variable font, so the caller supplies them. Point text, left aligned, one style per layer is
  enough.
- **Shape layers** become shape layers with their path, fill and stroke (width, colour, round caps and joins). Open
  and closed paths, several subpaths, and an ellipse are needed.
- **Drop shadow** is carried over as an editable layer style with all its values.
- Hidden layers are left out.
- Any other layer kind, effect or text form is a `ConnectorError` that names the layer. Nothing is dropped silently.

The PSD's data comes from `photocraft-cli info --compact --detail` (text runs, effects, bounds) and the command
`shape.info` (path, fill, stroke). `D:\GIT\BenjaminKobjolke\graphics-helper\docs\PHOTOCRAFT.md` describes the commands and their
limits. `photocraft-cli info` gives `bounds` as `[x, y, width, height]`, a command's result as
`[left, top, right, bottom]`, except `shape.info`, which gives `[x, y, w, h]`.

## 3. What is known about EffectCraft 0.27.0

Tried on this PC on 2026-12-26 in an in-memory session (`effectcraft-cli mcp --headless`), no files written:

- `comp.new` `{"name","width","height","frameRate","duration"}`.
- `shape.newPath` `{"vertices":[[x,y],...],"closed":false,"space":"comp","fill":false,"stroke":"#a8ff00","strokeWidth":18,"name":"Route"}`
  works with own points.
- `layer.addShapeItem` `{"layer":"Route","kind":"trim"}` returns `contents/trim`. Linear keys on `contents/trim/end` from 0 to
  100 make the line grow.
- `layer.newText`, then `layer.setText` with `font` `"Acumin Variable Concept"`, `size`, `fill`,
  `variations` `{"wght":900,"wdth":115}`: right width and look. `position` is the baseline, but new text came out centred on
  it: set `justify: "left"`.
- `layer.setText` has no `features`. Fixed-width digits are `figureWidth: "tabular"`; the font has them.
- An expression on `text/sourceText` that returns a string works; `evaluated` in the answer shows the result.
- `layer.style.dropShadow` `{"layers":["Route"]}` adds the style; its values are at `layerStyles/dropShadow/...`
  (`effectcraft-cli props <comp> <layer> --flat` lists the paths).
- A transparent 1080x1920 frame took 0.02 to 0.05 s and had alpha 0 in the corner.

From the help text and the upstream docs, **not tried yet**:

- `effectcraft-cli run --commands -` takes a JSON array of `{"command","params"}` on stdin, with
  `--empty` and `--save-as F`. This avoids the 32k limit of a Windows command line; a route has hundreds of points.
- A parameter that is exactly `"$N"` or `"$N.key"` takes the result of step N; documented for `batch`.
- `effectcraft-cli render --out x.webm --channels rgba` and `--format prores --prores 4444`;
  `render-frame --out x.png --transparent`.

Docs: <https://github.com/storytold/effectcraft/blob/main/docs/agents.md> and `docs/gaps.md`. EffectCraft calls itself alpha
software: pin down behaviour with integration tests rather than trusting the docs.

## 4. Done when

- A WebM and a MOV rendered by `client.render` have the exact length, frame rate and size, and real
  transparency: decode a frame with ffmpeg and check alpha 0 in a corner and 255 inside the line. For VP9, decode with
  `-c:v libvpx-vp9` before `-i`: ffmpeg's own decoder ignores the alpha.
- `add_psd` with a finished run overlay gives a still frame that matches its PNG closely. Use a copy of
  `D:\GIT\BenjaminKobjolke\graphics-helper\graphics\run-20261226-1223\run-20261226-1223.psd` and `.png` as fixtures. State
  the difference measured. Axes for it: `Date` 600/100, `Distance` 900/115, `Time` 700/100, `Best Pace` 700/100,
  `Time Label` 600/100, `Best Pace Label` 600/100 (`wght`/`wdth`).
- A test animates the `Route` layer with a trim item and a text layer with an expression, and two rendered
  frames differ as expected.
- One key drives several layers: check whether an expression on a text layer can read the trim value of
  another layer, and write the working expression into the README. If it cannot, say so.
- Tests, ruff, mypy and the changed-files analyzer are clean.

Then move this file to `feedback/done/` and write the follow-up to
`D:\GIT\BenjaminKobjolke\graphics-helper\feedback\`: final names and signatures, the working expression, and every
EffectCraft limit found. graphics-helper waits for this file to appear in `feedback/done/`.

## Not wanted

A command line, an MCP registration, Lottie, `.pcraft` import, raster layers, run-specific code.
