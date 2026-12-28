# Atlas Render

[中文](README.md) · **English**

Build a Blender scene from Gerber layers, drills and placement coordinates. Start with a board view, then frame a specific reference to inspect orientation, solder coverage or an unpopulated footprint.

![ARC 36 top view with green solder mask, gold finish and a six-contact socket](docs/images/arc36.png)

| J1 socket | U1 and nearby 0402 components |
|:---:|:---:|
| [![J1 macro](docs/images/socket.png)](docs/images/socket.png) | [![U1 macro](docs/images/controller.png)](docs/images/controller.png) |

All three images are native renders of [ARC 36](atlas_render/examples/arc36) at 1200 px wide with a 10-sample cap. The original 36 × 25.2 mm two-sided coupon exercises the renderer. Its routing is illustrative. Do not fabricate it.

## First run

V0.1 targets **Windows x64 with 64-bit CPython 3.11**. Extract the project to a short local path and double-click **Demo.cmd**. The first run installs the dependencies, then renders the top hero, plan view and J1 close-up. Open the printed `index.html` path directly from disk. No web server is needed.

For a collection with both faces and the bare PCB, use PowerShell.

```powershell
.\Install.cmd
.\atlas.cmd doctor
.\atlas.cmd demo --side all --out renders/first
```

A fresh online install downloads about 355 MiB of wheels. Geometry and Blender Cycles run in independent checkout-local environments, `.atlas/geo` and `.atlas/studio`. No desktop Blender installation, EDA account or global agent skill is required. Rendering and viewing are local. See [offline setup and testing](docs/TESTING.md).

- For STEP models run `.\Install.cmd --step`, then `.\atlas.cmd doctor --step`.
- If your GPU is busy, add `--device CPU --threads 4`. The default `AUTO` probes the available compute devices.
- Spaces and Chinese characters in paths are supported. Use a **new output directory** for each attempt. Existing results are never overwritten.

## Bring a board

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

## Inspect and verify

The offline `index.html` viewer has a shot selector, actual-pixel zoom and Chinese/English labels. Keep the folder structure when moving a gallery. The HTML links to the images. A successful run also produces the following files.

| Artifact | Contents |
|---|---|
| `images/*.png` | 4:3 PNG. Proof defaults to 1120 × 840 with an 8-sample cap. Final defaults to 2880 × 2160 with a 48-sample cap. |
| `images/board.blend` | Editable scene, lights and cameras. Images are rendered from the saved scene after reopening. |
| `geometry/board.json` and `board.npz` | Meshes, references, model basis, input fingerprints and land coverage checks. |
| `images/render.json` and `run.json` | Settings, actual compute device, checks and file hashes. |
| `build.log` | Local diagnostics. May include local paths. |

`verify` rereads the sources and checks CAM openings against tessellated surfaces, images, scene and run records. Try `.\atlas.cmd verify renders/first/top`. For custom renders supply the original `--job` and any `--look`. Hashes detect changes. They cannot establish that the original design was correct.

V0.1 renders one face per scene. It supports common passives, QFNs, crystals, inductors and local STEP, binary STL or NPZ geometry. Material appearance, solder volume and generic body shapes are approximations. Check actual color, fit and manufacturing separately. Only use trusted inputs.

## Status

V0.1 is a private preview. No public redistribution license has been granted. [Third-party dependencies](THIRD_PARTY.md) are installed separately.
