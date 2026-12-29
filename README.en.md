# Atlas Render

[中文](README.md) · **English**　|　Windows x64 · Python 3.11 · 0.3.0.dev0 development build

Turn an assembly STEP from EasyEDA Pro, KiCad or Altium Designer into a product image and an editable Blender scene on your computer. Compatible assemblies from other EDA tools work too. Add matching Gerbers and placement data to show traces, silkscreen and solder joints.

<p align="center">
<a href="docs/images/showcase/knob.png"><img src="docs/images/showcase/knob.jpg" width="22%" alt="Haptic knob"></a><a href="docs/images/showcase/assembly.png"><img src="docs/images/showcase/assembly.jpg" width="22%" alt="Underside assembly"></a><a href="docs/images/showcase/bottom.png"><img src="docs/images/showcase/bottom.jpg" width="27%" alt="PCB bottom"></a><a href="docs/images/showcase/top.png"><img src="docs/images/showcase/top.jpg" width="27%" alt="PCB top"></a>
</p>

<p align="center"><sub>FOC_Pocket2 design gallery · Haptic knob, underside assembly, PCB bottom and top. Click any image for full resolution.</sub></p>

[One-minute walkthrough in Chinese, silent](docs/quickstart.mp4) · [Gerbers but no STEP?](docs/gerber.en.md) · [Offline setup](docs/TESTING.md)

## Render the sample board

1. On GitHub, choose **Code → Download ZIP** and extract the entire archive to a short local path. Install 64-bit [Python 3.11](https://www.python.org/downloads/release/python-3119/) with Tcl/Tk. Allow at least 3 GiB for installation plus room for outputs.
2. Double-click **Start.cmd**. Keep 精细 (Fine), 自动选面 (Auto side) and 自动分辨率 (Auto resolution). Click **开始渲染** (Render). The first run downloads about 399 MiB of dependencies. Select 预览 1120 (Preview) for a quick framing check.
3. Click **结果目录** (Results). Open `actual.png` and look for the black J6 connector on the left and the white J4 on the right. Zoom in on U3 near the center to see the automatic `CLG` marking. Open `scene.blend` in Blender to adjust the lights, materials or camera.

Rendering requires no separate Blender installation, EDA account or AI model. The only file in `share.zip` is the image with text metadata removed. Check visible board markings before sharing.

## Choose a mode

These three renders use the bundled STEP assembly, the same bottom view and the same lights. Compare the lettering on the breakaway tab, then open the Fine image to inspect the leads on J2, the lid on Y2 and the two bare pads at R7. The opening gallery shows the design project. The three examples below can be reproduced from the bundled files.

| Basic · 基础 | Enhanced · 增强 | Fine · 精细 |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine-2880.png) |
| Assembly STEP | Add a Gerber ZIP with drills | Add a BOM and CPL, optionally a part appearance file |
| Outline, connector orientation and component shapes | Copper patterns, mask openings and silkscreen | Placement checks and 3D solder shaped by leads, stencil and exposed copper |

[Full Fine render · 2880 × 2160](docs/images/pocket2/fine-2880.png) · [Marking and contact examples](samples/FOC_Pocket2/parts.json)

Fine matches STEP terminals to stencil apertures and exposed copper. It adds wrapped end caps and curved fillets where the geometry fits. The original meshes stay in a hidden Blender collection. The four engineering files are enough for automatic finishes. The optional `--parts` file lets you override markings, materials and dimensions.

## Render your own PCB

Choose **使用自己的板** (Use your own board), load files from one revision and run **仅检查** (Check only) before rendering. Keep the board and components separate in the assembly STEP. All three modes have been tested on EasyEDA Pro and KiCad 10 samples. An Altium Designer sample has also been tested in Basic and Enhanced. For [KiCad](https://docs.kicad.org/10.0/en/cli/cli.html), keep the component models and avoid fusing shapes. In [Altium Designer](https://www.altium.com/documentation/altium-designer/design-tools-interfacing/mechanical-data-import-export), turn off **Export as Single Part**. Use the same origin for all exports. See [tested files and limitations](docs/STEP-MODES.md#其他-eda-的导出示例).

- **Component details** — An optional BOM helps identify connector shells and contacts, switches, LEDs and inductors. The renderer places markings on component bodies. Auto checks all valid local records first, then looks up missing details for up to 20 distinct LCSC part numbers per run, including product photos and TI marking reports. Board files stay local. Select 仅用本地 (Local only) to disable online lookup. [How markings are chosen](docs/STEP-MODES.md#器件外观)
- **Unfitted parts** — An optional BOM hides parts marked DNP. Fine checks the BOM against the component placement list (CPL).
- **Board side** — Supply both sides in the original top-view frame without mirroring. The sample includes fabrication and placement data for the bottom only. Select Basic for its top view.
- **Resolution** — Auto prefers a compatible discrete GPU. Fine targets 5760 × 4320 when enough VRAM is available. The other GPU default is 2880 × 2160. CPU defaults to 1120 × 840. You can override these settings.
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
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --quality final
```

To see the [top of the bundled board](docs/images/pocket2/top.png) in Basic mode, run this command after installation.

```powershell
.\atlas.cmd step samples/FOC_Pocket2/board.step --side top --azimuth -25 --elevation 55 --dnp-bom samples/FOC_Pocket2/bom.csv
```

`--check` validates inputs without online lookup. Use `--offline` for local component data or `--appearance source` to disable automatic finishes. For a CPU preview, use `--device CPU --quality proof`. Pass a fresh directory to `--out` or let the renderer create one under `renders`.

## Optional AI workflow

Give a compatible assistant the [Atlas Render skill](skills/atlas-render/SKILL.md) and a local folder containing your files.

> Render the PCB in this folder.

Solder, colors and markings are illustrative. Check electrical behavior and assembly tolerances separately.

[Gerber guide and ARC 36 sample](docs/gerber.en.md) · [Simplified vs native STEP](docs/model-comparison.md) · [Testing and troubleshooting](docs/TESTING.md)

## License

Code and ARC 36 use [GPL-3.0-only](LICENSE). See [sample scope](samples/FOC_Pocket2/README.md) and [third-party dependencies](THIRD_PARTY.md).
