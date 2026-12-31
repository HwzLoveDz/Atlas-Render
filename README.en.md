# Atlas Render

[中文](README.md) · **English** · Windows x64 · 0.3.0

**Render a PCB from an assembly STEP without installing Blender separately or downloading an AI model.**

Export an assembly STEP from EasyEDA Pro, KiCad, Altium Designer or another compatible tool. Atlas Render creates a product image and an editable Blender scene on your computer. Add matching Gerbers and assembly data to show traces, silkscreen and solder joints.

<p align="center">
<a href="docs/images/showcase/knob.png"><img src="docs/images/showcase/knob.jpg" width="22%" alt="Haptic knob"></a><a href="docs/images/showcase/assembly.png"><img src="docs/images/showcase/assembly.jpg" width="22%" alt="Underside assembly"></a><a href="docs/images/showcase/bottom.png"><img src="docs/images/showcase/bottom.jpg" width="27%" alt="PCB bottom"></a><a href="docs/images/showcase/top.png"><img src="docs/images/showcase/top.jpg" width="27%" alt="PCB top"></a>
</p>

<p align="center"><sub>FOC_Pocket2 · Haptic knob, underside assembly, PCB bottom and top</sub></p>

**[Try the slider in your browser](https://hwzlovedz.github.io/Atlas-Render/workflow.html#en)** · [Board gallery](#inspect-the-board-in-a-browser) · [AI workflow](#optional-ai-workflow) · [One-minute video, silent](docs/quickstart.mp4)

## Render the sample board

1. On GitHub, choose **Code → Download ZIP** and extract the entire archive to a short local path. To browse the FOC_Pocket2 gallery offline, double-click **Demo.cmd** and select **EN**. No Python required.
2. Install 64-bit [Python 3.11](https://www.python.org/downloads/release/python-3119/) with Tcl/Tk. Double-click **Start.cmd**, choose a data source under **外观** (Appearance), then click **开始渲染** (Render).
   - **联网查询** (Online lookup, default) checks the cache before looking up LCSC product photos and TI marking reports. For matched parts, open **Check part references** in the gallery to follow available manufacturer links or search DigiKey and Mouser.
   - **仅用本地** (Local only) disables online part lookup. A notice above the image explains that some component markings are illustrative. Expand **How to check** to see how to switch modes.
3. Click **看画册** (Gallery) and zoom in on the solder at J2 on the underside. Open **结果目录** (Results) for `actual.png` and `scene.blend`. You only need the Blender desktop app to edit the scene yourself.

The first render downloads about 399 MiB of dependencies automatically. Allow at least 3 GiB for installation plus room for outputs. No EDA account required. [Offline setup](docs/TESTING.md) · [Gerbers but no STEP?](docs/gerber.en.md)

## Choose a mode

Reproduce all three bottom views with the bundled files. The STEP assembly, camera and lighting stay the same. Compare the lettering on the breakaway tab, then zoom in on the leads at J2.

| Basic · 基础 | Enhanced · 增强 | Fine · 精细 |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine-2880.png) |
| Assembly STEP | Add a Gerber ZIP with drills | Add a BOM and placement list (CPL) |
| Outline, connector orientation and component shapes | Copper patterns, mask openings and silkscreen | Placement checks and 3D solder shaped by leads, stencil and exposed copper |

[Full Fine render · 2880 × 2160](docs/images/pocket2/fine-2880.png) · [Marking and contact examples](samples/FOC_Pocket2/parts.json)

Fine adds material details automatically and keeps the original meshes in a hidden Blender collection. The optional `--parts` file lets you override markings, materials and dimensions.

Open **Inspect solder and vias** in a new Fine gallery to locate terminals, through-hole joints and vias in pads. Without a BOM and CPL, opt in to `--infer-assembly` for a visual preview. Fitted and unpopulated parts remain unconfirmed. [Inspect solder, apply known finishes and run the test coupon](docs/SOLDER.md#english).

## Inspect the board in a browser

Double-click **Demo.cmd** and select **EN**. The gallery opens on the Fine bottom view. Press **→** for the top view. Choose **Inspect solder and vias** to step through the joints and vias in pads. Press **Esc** to return.

[![FOC_Pocket2 top view in Fine mode with 21 fitted parts, R3 unpopulated and 150 simulated joints](docs/images/gallery-en.png)](docs/images/pocket2/top-fine-2880.png)

**Full resolution · 2880 × 2160**　[Bottom · J2 and U3](docs/images/pocket2/fine-2880.png)　·　[Top · STM32G473](docs/images/pocket2/top-fine-2880.png)

The Fine top view used local component data. Some component markings are illustrative. This view also used additional top-side files from the same revision. The bundled fabrication and placement data cover the bottom side, so you can reproduce all three bottom views and a Basic top view.

After a render, open `index.html` in the results folder for the image, scene and reports. Keep that folder together when moving it. To share only the PNG, use `share.zip`. Text metadata is stripped, but markings on the board remain visible.

## Optional AI workflow

Point an assistant that can read local files and run commands to the [Atlas Render skill](skills/atlas-render/SKILL.md) and your project folder.

> Use Atlas Render on this folder. Check the files first, then show me the underside.

For FOC_Pocket2, the assistant can select Fine once it finds the assembly STEP, Gerbers, BOM and component placement list (CPL). It can then run `--check` to verify the 50 fitted references on the bottom before calling Atlas Render.

[![J2 leads on FOC_Pocket2 with Enhanced on the left and Fine on the right](docs/images/workflow-en.png)](https://hwzlovedz.github.io/Atlas-Render/workflow.html#en)

**[Open the interactive example](https://hwzlovedz.github.io/Atlas-Render/workflow.html#en)**, select **J2 leads** and drag the divider to inspect the solder. Switch to **U3 marking** and **R7 pads** to check the `CLG` marking and the two bare pads. For offline use, open `docs/workflow.html` and select **EN**. The demo switches between existing images without running commands.

## Render your own PCB

Choose **使用自己的板** (Use your own board), load files from one revision and run **仅检查** (Check only) before rendering. Keep the board and components separate in the assembly STEP. All three modes have been tested on EasyEDA Pro and KiCad 10 samples. An Altium Designer sample has also been tested in Basic and Enhanced. For [KiCad](https://docs.kicad.org/10.0/en/cli/cli.html), keep the component models and avoid fusing shapes. In [Altium Designer](https://www.altium.com/documentation/altium-designer/design-tools-interfacing/mechanical-data-import-export), turn off **Export as Single Part**. Use the same origin for all exports. See [tested files and limitations](docs/STEP-MODES.md#其他-eda-的导出示例).

- **Component details** — An optional BOM helps identify connector shells and contacts, switches, LEDs and inductors. The renderer places markings on component bodies and checks up to 20 distinct uncached LCSC numbers per run. Board files stay local. A web-enabled assistant can compare manufacturer marking guides with distributor photos for the exact order code and package. [How markings are chosen](docs/STEP-MODES.md#器件外观)
- **Unfitted parts** — An optional BOM hides parts marked DNP. Fine checks the BOM against the component placement list (CPL).
- **Board side** — Use top-view coordinates for both sides without mirroring.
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

`--check` validates inputs without online lookup. The default `--appearance auto` selects Online lookup. Use `--offline` for Local only or `--appearance source` to disable automatic finishes and markings. For a CPU preview, use `--device CPU --quality proof`. Pass a fresh directory to `--out` or let the renderer create one under `renders`.

Solder, colors and markings are illustrative. Check electrical behavior and assembly tolerances separately.

[Gerber guide](docs/gerber.en.md) · [Simplified vs native STEP](docs/model-comparison.md) · [Testing and troubleshooting](docs/TESTING.md)

## License

Code and ARC 36 use [GPL-3.0-only](LICENSE). See [sample scope](samples/FOC_Pocket2/README.md) and [third-party dependencies](THIRD_PARTY.md).
