# Atlas Render

[中文](README.md) · **English**　|　Windows x64 · Python 3.11 · 0.3.0.dev0 development build

Turn a STEP assembly exported from EasyEDA Pro into a PCB product shot and an editable Blender scene on your computer. Add matching Gerbers and placement data to show traces, silkscreen and solder joints.

<p align="center">
<a href="docs/images/showcase/knob.png"><img src="docs/images/showcase/knob.jpg" width="22%" alt="Haptic knob"></a><a href="docs/images/showcase/assembly.png"><img src="docs/images/showcase/assembly.jpg" width="22%" alt="Underside assembly"></a><a href="docs/images/showcase/bottom.png"><img src="docs/images/showcase/bottom.jpg" width="27%" alt="PCB bottom"></a><a href="docs/images/showcase/top.png"><img src="docs/images/showcase/top.jpg" width="27%" alt="PCB top"></a>
</p>

<p align="center"><sub>FOC_Pocket2 design gallery · Haptic knob, underside assembly, PCB bottom and top. Click any image for full resolution.</sub></p>

[One-minute walkthrough in Chinese, silent](docs/quickstart.mp4) · [Gerbers but no STEP?](docs/gerber.en.md) · [Offline setup](docs/TESTING.md)

## Render the sample board

1. On GitHub, choose **Code → Download ZIP** and extract the entire archive to a short local path. Install 64-bit [Python 3.11](https://www.python.org/downloads/release/python-3119/) with Tcl/Tk. Allow at least 3 GiB for installation plus room for outputs.
2. Double-click **Start.cmd**. The Chinese launcher shows a reference image of FOC_Pocket2. Keep the defaults 精细 (Fine), 底面 (Bottom) and 预览 1120 (Preview). Click **开始渲染** (Render). Keep the window open while the first run downloads about 399 MiB of dependencies.
3. Click **结果目录** (Results). Open `actual.png` and look for the black J6 connector on the left and the white J4 on the right. Open `scene.blend` in Blender to adjust the lights, materials or camera.

Rendering requires no separate Blender installation, EDA account or AI model. The only file in `share.zip` is the image with text metadata removed. Check visible board markings before sharing.

## Choose a mode

These three renders use the bundled STEP assembly, the same bottom view and the same lights. Compare the lettering on the breakaway tab, then open the Fine image to inspect the leads on J2, the lid on Y2 and the two bare pads at R7. The opening gallery shows the design project. The three examples below can be reproduced from the bundled files.

| Basic · 基础 | Enhanced · 增强 | Fine · 精细 |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine-2880.png) |
| Assembly STEP | Add a Gerber ZIP with drills | Add a BOM and CPL, optionally a part appearance file |
| Outline, connector orientation and component shapes | Copper patterns, mask openings and silkscreen | Placement checks and 3D solder shaped by leads, stencil and exposed copper |

[Full Fine render · 2880 × 2160](docs/images/pocket2/fine-2880.png) · [Marking and contact examples](samples/FOC_Pocket2/parts.json)

Fine matches the STEP terminals to stencil apertures and exposed copper. It adds details such as wrapped end caps and curved fillets where the geometry fits, keeping the source meshes in a hidden Blender collection. The four engineering files work on their own. Omit `--parts` to skip the sample’s added markings and color overrides.

## Render your own PCB

Click **使用自己的板** (Use your own board), choose a mode and load files from one revision. Click **仅检查** (Check only). Render a preview to confirm orientation and population before selecting **正式 2880** (Final).

- **Unfitted parts** — Basic and Enhanced can hide parts marked DNP in an optional BOM. Without it, all parts in the STEP remain visible. Fine checks the BOM against the component placement list (CPL).
- **Board side** — Supply bottom coordinates in the original top-view frame without mirroring. The sample includes fabrication and placement data for the bottom only. Select Basic for its top view. All three modes work on either side of your own board with the matching files.
- **Camera** — Leave both angles blank for the preset. If you set only azimuth, elevation defaults to 60°. If you set only elevation, azimuth defaults to 0°.
- **Highlights** — If white connector edges disappear, change 高光 from 平衡 (Balanced) to 强保护 (Detail). [Compare exposure settings](docs/benchmark.md)

[Input and camera guide](docs/STEP-MODES.md) · [Spreadsheet templates](samples/templates) · [Sample files](samples/FOC_Pocket2/README.md)

## PowerShell

From the project root, install and check the environment, then pick one of the three `step` commands for Basic, Enhanced or Fine. All three use the sample BOM to hide R7.

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --parts "$p\parts.json" --quality final
```

To see the [top of the bundled board](docs/images/pocket2/top.png) in Basic mode, run this command after installation.

```powershell
.\atlas.cmd step samples/FOC_Pocket2/board.step --side top --azimuth -25 --elevation 55 --dnp-bom samples/FOC_Pocket2/bom.csv
```

Use `--check` to validate inputs only. Pass a new directory to `--out` or let the renderer create one under `renders`. If the GPU is busy, try `--device CPU --threads 4`.

## Optional AI workflow

Point a compatible assistant to the [Atlas Render skill](skills/atlas-render/SKILL.md) and your local files. For example:

> Check that the STEP and Gerbers in this folder match. Render a bottom-side Enhanced preview and keep the editable Blender scene.

Solder, colors and markings are illustrative. Check electrical behavior and assembly tolerances separately.

[Gerber guide and ARC 36 sample](docs/gerber.en.md) · [Simplified vs native STEP](docs/model-comparison.md) · [Testing and troubleshooting](docs/TESTING.md)

## License

Code and ARC 36 use [GPL-3.0-only](LICENSE). See [sample scope](samples/FOC_Pocket2/README.md) and [third-party dependencies](THIRD_PARTY.md).
