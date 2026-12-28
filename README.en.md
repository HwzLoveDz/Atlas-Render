# Atlas Render　·　0.2.0

[中文](README.md) · **English**

Render a PCB assembly in Blender Cycles, starting with a STEP file. Add fabrication and assembly data to recover copper, silkscreen, pad openings and package details. Rendering runs locally. Open the saved Blender scene to adjust materials, lights and camera.

[60 s visual guide](docs/quickstart.mp4) · [Camera & inputs](docs/STEP-MODES.md) · [Tests](docs/TESTING.md)

| Native assembly · top | Fabrication + placement · bottom |
|---|---|
| ![Top](docs/images/pocket2/top.png) | ![Bottom](docs/images/pocket2/fine.png) |

## First run · Windows x64

Extract the entire repository to a short local path. Use 64-bit [Python 3.11](https://www.python.org/downloads/release/python-3119/) with Tcl/Tk and at least 3 GiB free. No separate Blender install or EDA login required.

1. Open **Start.cmd**. The Chinese desktop launcher preloads **FOC_Pocket2 · F + J5** with its breakaway tab. It shows reference images until you click **开始渲染** (Render).
2. Allow about 399 MiB for the initial dependency download. Progress and ETA are estimates. Online dependency installation retries once. See [offline installation](docs/TESTING.md).
3. Click **结果目录** (Output) for `actual.png`, `scene.blend` and `share.zip`. The ZIP contains only the PNG, stripped of text metadata. Visible board markings remain.
4. Click **使用自己的板** (Own board), select a mode and load your files. Click **仅检查** (Validate) before rendering. Supply bottom placements in top-view coordinates without mirroring.

This is the original EasyEDA Pro STEP assembly with its breakaway tab. R7 is present in the export and omitted at render time using the BOM. [Sample notes](samples/FOC_Pocket2/README.md)

### Choose a face and camera

Set **板面** (face), **方位** (azimuth, −360…360°) and **仰角** (elevation, 10…90°). Leave both angles blank for the original camera. Custom views use 0° and 60° for unspecified angles. The sample contains only bottom CAM and placement data. Use Basic for its top. For your own top, supply GTL/GTS/GTP/GTO, GKO and metric drills. Use the matching CPL in top coordinates.

```powershell
.\atlas.cmd step samples/FOC_Pocket2/board.step --side top --azimuth -25 --elevation 55 --dnp-bom samples/FOC_Pocket2/bom.csv
```

## Choose a mode by the files you have

One **FOC_Pocket2** with its breakaway tab, viewed from below with the same camera and lights. Click to enlarge. Compare the tab lettering, copper traces, package markings and solder joints.

| Basic | Enhanced | Fine |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine.png) |
| Assembly STEP | Basic + Gerber ZIP with drills | Enhanced + BOM and CPL, optional parts JSON |
| Check board shape, socket orientation and component bodies | Restore bottom copper, mask openings and silkscreen from CAM | Check references and unpopulated parts, refine materials and solder |

### Simplified vs native assembly

| RC1 · illustrative | 0.2 · native STEP |
|---|---|
| ![Previous](docs/images/pocket2/previous.png) | ![Native](docs/images/pocket2/fine.png) |

Compare the J6 opening, J2 pins and power module in the Fine previews. Framing adapts slightly to the assembly bounds. Markings and solder are illustrative. Basic and Enhanced accept an optional --dnp-bom to hide explicitly unpopulated parts. Without it they keep the exported population. Fine uses --bom with --cpl. The mask follows the board plane while routed walls keep the laminate finish.

### Run the included board in PowerShell

Install once from the project root and choose one of the three step commands. The third uses optional markings and final quality.

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --parts "$p\parts.json" --quality final
```

Use `--check` to validate only, `--out renders/my-shot` for a new directory or `--palette black` to change the mask. Chinese and English CSV headers and single-sheet XLSX are supported. [Schema (Chinese)](docs/STEP-MODES.md) · [English templates](samples/templates)

## Auto exposure and highlight protection

Historical A/B images below use the older December 7 board. The bundled F + J5 assembly is a separate revision.

**Before on the left, after on the right.** In this DeepSeek Fine crop, the facets on the white J2 shell and contact edges are easier to see. The black J6 housing and its small triangle also get darker.

[![FOC_Pocket2 · j2-j6](docs/images/pocket2/j2-j6.png)](docs/images/pocket2/j2-j6.png)

`step`, `demo` and `render` default to `--exposure balanced`. Cycles meters a low-sample probe, adjusts exposure and compresses bright highlights with compositor nodes. Try `--exposure detail` for scenes with many white connectors. Use `--ev-bias 0.1` for a slight lift (±0.5 EV range, subject to the protection limit). Use `--exposure off` with zero bias to disable both adjustments.

### Two models, four paired renders

Each pair holds geometry, materials, the 82 mm camera and lighting fixed in the previous Atlas scene. Qwen3 4B and DeepSeek R1 Distill Qwen 7B used previous frame statistics to select a profile and bias. Blender Cycles rendered at 2880 × 2160 with a 56-sample cap. Each static sheet shows Qwen above DeepSeek.

| Enhanced · before → after | Fine · before → after |
|:---:|:---:|
| [![FOC_Pocket2 · exposure-enhanced](docs/images/pocket2/exposure-enhanced.png)](docs/images/pocket2/exposure-enhanced.png) | [![FOC_Pocket2 · exposure-fine](docs/images/pocket2/exposure-fine.png)](docs/images/pocket2/exposure-fine.png) |

| Near-white pixels | Enhanced | Fine |
|---|---:|---:|
| Qwen3 4B | 0.018744% → 0.000225% | 1.058385% → 0.002668% |
| DeepSeek R1 Distill Qwen 7B | 0.002910% → 0.000016% | 7.768068% → 0.001865% |

All three 8-bit RGB channels must reach 245 or higher to count. This includes white plastic and silkscreen. The percentage measures bright area in these four scenes. Inspect the crops to assess detail. The historical comparisons are static images.

## Try the included sample without STEP

Build a Blender scene from Gerber layers, drills and placement coordinates. Start with a board view, then frame a specific reference.

![ARC 36 top view with green solder mask, gold finish and a six-contact socket](docs/images/arc36.png)

| J1 socket | U1 and nearby 0402 components |
|:---:|:---:|
| [![J1 macro](docs/images/socket.png)](docs/images/socket.png) | [![U1 macro](docs/images/controller.png)](docs/images/controller.png) |

All three images are native renders of [ARC 36](atlas_render/examples/arc36) at 1200 px wide with a 10-sample cap. The original 36 × 25.2 mm two-sided coupon exercises the renderer. Its routing is illustrative. Do not fabricate it.

### Run ARC 36

V0.2.0 targets **Windows x64 with 64-bit CPython 3.11**. Extract the project to a short local path and double-click **Demo.cmd**. The first run installs the dependencies, then renders the top hero, plan view and J1 close-up. Open the printed `index.html` path directly from disk. No web server is needed.

For a collection with both faces and the bare PCB, use PowerShell.

```powershell
.\Install.cmd
.\atlas.cmd doctor
.\atlas.cmd demo --side all --out renders/first
```

An install without STEP downloads about 355 MiB of wheels. Geometry and Blender Cycles run in independent checkout-local environments, `.atlas/geo` and `.atlas/studio`. No desktop Blender installation, EDA account or global agent skill is required. Rendering and viewing are local. See [offline setup and testing](docs/TESTING.md).

- For STEP models run `.\Install.cmd --step`, then `.\atlas.cmd doctor --step`.
- If your GPU is busy, add `--device CPU --threads 4`. The default `AUTO` probes the available compute devices.
- Spaces and Chinese characters in paths are supported. Use a **new output directory** for each attempt. Existing results are never overwritten.

## Use your Gerber and placements

Export an editable example first. Follow the [input guide](docs/INPUTS.md) to replace the sample data. Confirm the board revision, face, datum, population and reference designators before rendering.

```powershell
.\atlas.cmd example --out renders/my-board
.\atlas.cmd prepare renders/my-board/top.json --out renders/check
.\atlas.cmd render renders/my-board/top.json --out renders/review --views hero flat '@J1' '@U1'
.\atlas.cmd render renders/my-board/top.json --out renders/print --quality final --views hero flat '@J1'
.\atlas.cmd verify renders/print --job renders/my-board/top.json --standard
.\atlas.cmd gallery renders/review renders/print --out renders/contact.html
```

| Review goal | How |
|---|---|
| Placement and pads | Start with the orthographic `flat` shot. Use separate jobs for the two faces and specify XY and angle conventions independently. |
| Assembly variants | Declare `dnp` for exposed lands and `tinned_only` for solder without a body. These sets and the fitted list must be disjoint. |
| Component details | Use a real reference such as `'@J1'` or `'@U1'`. Supply checked component geometry where dimensional fidelity matters. |
| Alternate colors | Render a separate variant with e.g. `--palette black`. The source job stays unchanged. |
| Editable scene only | `--scene-only` saves and reopens a scene without rendering PNGs. |
| Automation | `--strict` treats warnings as failures. An optional [project skill](skills/atlas-render/SKILL.md) is included. |

## Inspect and verify demo and render outputs

The offline `index.html` viewer has a shot selector, actual-pixel zoom and Chinese/English labels. Keep the folder structure when moving a gallery. The HTML links to the images. A successful run also produces the following files.

| Artifact | Contents |
|---|---|
| `images/*.png` | 4:3 PNG. Proof defaults to 1120 × 840 with an 8-sample cap. Final defaults to 2880 × 2160 with a 48-sample cap. |
| `images/board.blend` | Editable scene, lights and cameras. Images are rendered from the saved scene after reopening. |
| `geometry/board.json` and `board.npz` | Meshes, references, model basis, input fingerprints and land coverage checks. |
| `images/render.json` and `run.json` | Settings, actual compute device, checks and file hashes. |
| `build.log` | Local diagnostics. May include local paths. |

`verify` rereads the sources and checks CAM openings against tessellated surfaces, images, scene and run records. Try `.\atlas.cmd verify renders/first/top`. For custom renders supply the original `--job` and any `--look`. Hashes detect changes. They cannot establish that the original design was correct.

V0.2.0 renders one face per scene. It supports common passives, QFNs, crystals, inductors and local STEP, binary STL or NPZ geometry. Material appearance, solder volume and generic body shapes are approximations. Check actual color, fit and manufacturing separately. Only use trusted inputs.

## License and status

Code and ARC 36 use [GPL-3.0-only](LICENSE). See [sample scope](samples/FOC_Pocket2/README.md) and [dependencies](THIRD_PARTY.md).
