---
name: atlas-render
description: Render a PCB or PCBA from Gerber, drill and placement data with the standalone Atlas Render CLI. Use for bare-board, fitted, DNP, custom component, top or bottom, studio and macro visualization, reproducible .blend scenes, or offline review. Covers PCB 渲染、裸板、贴装预览、器件特写、阻焊配色和正反面对比.
---

# Atlas Render

Work from a local Atlas Render checkout. When this file is in the project, its root is two directories above this skill. If copied elsewhere, locate the checkout containing `atlas.cmd` and `install.py` first. Do not resolve relative paths against an unrelated electronics project.

## Establish the inputs

1. Identify one board revision, one face and its population variant. Read the Gerber ZIP by member name and keep the original PCB, BOM, CPL and model files unchanged. See [the job format](../../docs/INPUTS.md). Use separate jobs for two faces.
2. Confirm board size, thickness, solder mask and finish. Record visual estimates in `notes`. For assembled jobs, check the pick list against the intended population. Resolve omissions, shared lands, hand wiring, DNP and solder-only sites explicitly. If the evidence supports only a bare board, label it accordingly.
3. Cross-check a connector, a known pin and an asymmetric mounting feature. On the reverse face, choose `xy_frame` and `angle_frame` independently. Use one conversion per axis convention. Do not infer polarity from fit alone.
4. Use reviewed part geometry. Check connector mouth, hold-downs, contact height, pin order, package size and orientation. Distinguish approximate parametric parts and supplier models.

## Run in the checkout

Use Windows x64 and 64-bit Python 3.11. Run `.\atlas.cmd doctor` or `.\Install.cmd` if missing. Add `--step` to both commands for STEP assets. Install only into the checkout. Use an unused output directory for every attempt. Use a limited CPU thread count when other GPU work is active. Record the command, process IDs and logs, and wait for completion.

```powershell
.\atlas.cmd example --out .\renders\example
.\atlas.cmd prepare .\renders\example\top.json --out .\renders\mesh
.\atlas.cmd render .\renders\example\top.json --out .\renders\preview --device CPU --threads 4 --views hero flat '@J1'
.\atlas.cmd render .\renders\example\top.json --out .\renders\final --quality final --views hero flat '@J1'
.\atlas.cmd verify .\renders\final --job .\renders\example\top.json --standard
```

Adapt the filenames and references. `demo --side all` runs the included original ARC 36 coupon. Do not use its example measurements for a different board. For a virtual mask-color study specify `--palette` and name the variant in the delivery. If `--look` was supplied, also pass it to verification.

## Inspect and deliver

- Inspect the orthographic view for clipping, vias, readable silk, alignment, empty sites, solder and underside orientation. Inspect a macro for seating, terminals, fillets and plausible scale. Check the perspective view at native size. Rerun from corrected source descriptions when a check fails.
- Verify the saved result with the original job. Review `images/render.json`, `geometry/board.json`, `run.json` and warnings. A preview or a scene-only check does not qualify as final photography. Final requires PNGs at least 2880 × 2160 and at least 48 maximum adaptive samples.
- Link the local review page, PNGs, matching scene and checks. List material or population assumptions. Rendering does not certify electrical function, manufacturability, assembly tolerances or actual color. Leave all external publication to the user unless separately requested.
