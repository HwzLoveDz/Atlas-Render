---
name: atlas-render
description: Render PCB product images and editable Blender scenes from an assembly STEP, optional Gerbers, BOM and CPL, or a bare or assembled Gerber job. Use for PCB 渲染、空贴、阻焊、正反面、器件特写和装配预览.
---

# Atlas Render

Work from a local Atlas Render checkout. When this file is in the project, its root is two directories above this skill. If copied elsewhere, locate the checkout containing `atlas.cmd` and `install.py` first. Do not resolve relative paths against an unrelated electronics project.

## Choose the workflow

Use Windows x64 and 64-bit Python 3.11. Run commands from the checkout. Keep input files unchanged. Confirm board revision, face, population and intended output quality. Use fresh output directories.

- An EasyEDA Pro assembly STEP with its original two-level names uses **step**. Add fabrication and placement files only when they match that assembly.
- A Gerber-based board without an assembly STEP uses **prepare / render** and a job JSON. A model for one component belongs in that job.
- For a requested preview, use proof quality. For a final image, inspect the preview first and rerun with `--quality final`. Report warnings and assumptions. Do not publish without a separate request.

## Assembly STEP

Run the installer after changing source files, even when the version is unchanged. Run the doctor, then select one sample command. Replace the sample paths with the user's inputs for a real job. See [input conventions](../../docs/STEP-MODES.md).

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --parts "$p\parts.json" --quality final
```

1. Basic needs only the STEP. Enhanced adds a Gerber ZIP with the selected face, outline and drills. In these two modes use `--dnp-bom` only when a BOM identifies unpopulated components. Otherwise preserve the STEP population.
2. Fine adds matching `--bom` and `--cpl`. Use `--parts` only for supplied marking or appearance information. When the inputs lack these details, omit this option and disclose the remaining visual assumptions. Do not invent markings or borrow the sample's values. Supply top-view coordinates even for the bottom face.
3. Default is bottom. Use `--side top` for top. The sample supports top in Basic only. Keep the preset camera unless requested, or set both `--azimuth` and `--elevation`. Try `--exposure detail` if bright edges disappear.
4. Append `--check` to the selected command first. Inspect `manifest.json`, including suppressed references. Resolve mismatches before rendering. Remove `--check` and use a fresh output directory for the image.
5. Inspect `actual.png` for orientation, clipping, readable silkscreen where supplied and empty sites. Compare `actual.json` with the manifest and requested mode. Reopen `scene.blend` when verifying editability. Final STEP output is 2880 × 2160 with a 56-sample cap. Link the PNG, scene and records. The image in `share.zip` still shows visible markings. The job-based verify command below does not apply to STEP.

6. For Fine, inspect `reflow.profiles`, `via_mask`, and any missing or unassigned windows. Confirm the native parts remain accessible in `01 | Original STEP parts` for components with an optical substitute. Use the four engineering inputs alone as a control when changing the part library. For the bundled final shot, run the [visual and geometry checks](../../docs/TESTING.md) as separate steps.

## Gerber job inputs

1. Identify one board revision, one face and its population variant. Read the Gerber ZIP by member name and keep the original PCB, BOM, CPL and model files unchanged. See [the job format](../../docs/INPUTS.md). Use separate jobs for two faces.
2. Confirm board size, thickness, solder mask and finish. Record visual estimates in `notes`. For assembled jobs, check the pick list against the intended population. Resolve omissions, shared lands, hand wiring, DNP and solder-only sites explicitly. If the evidence supports only a bare board, label it accordingly.
3. Cross-check a connector, a known pin and an asymmetric mounting feature. On the reverse face, choose `xy_frame` and `angle_frame` independently. Use one conversion per axis convention. Do not infer polarity from fit alone.
4. Use reviewed part geometry. Check connector mouth, hold-downs, contact height, pin order, package size and orientation. Distinguish approximate parametric parts and supplier models.

### Run a Gerber job

Use Windows x64 and 64-bit Python 3.11. Run `.\atlas.cmd doctor` or `.\Install.cmd` if missing. Add `--step` to both commands for STEP assets. Install only into the checkout. Use an unused output directory for every attempt. Use a limited CPU thread count when other GPU work is active. Record the command, process IDs and logs, and wait for completion.

```powershell
.\atlas.cmd example --out .\renders\example
.\atlas.cmd prepare .\renders\example\top.json --out .\renders\mesh
.\atlas.cmd render .\renders\example\top.json --out .\renders\preview --device CPU --threads 4 --views hero flat '@J1'
.\atlas.cmd render .\renders\example\top.json --out .\renders\final --quality final --views hero flat '@J1'
.\atlas.cmd verify .\renders\final --job .\renders\example\top.json --standard
```

Adapt the filenames and references. `demo --side all` runs the included original ARC 36 coupon. Do not use its example measurements for a different board. For a virtual mask-color study specify `--palette` and name the variant in the delivery. If `--look` was supplied, also pass it to verification.

### Inspect Gerber job outputs

- Inspect the orthographic view for clipping, vias, readable silk, alignment, empty sites, solder and underside orientation. Inspect a macro for seating, terminals, fillets and plausible scale. Check the perspective view at native size. Rerun from corrected source descriptions when a check fails.
- Verify the saved result with the original job. Review `images/render.json`, `geometry/board.json`, `run.json` and warnings. A preview or a scene-only check does not qualify as final photography. Final requires PNGs at least 2880 × 2160 and at least 48 maximum adaptive samples.
- Link the local review page, PNGs, matching scene and checks. List material or population assumptions. Rendering does not certify electrical function, manufacturability, assembly tolerances or actual color. Leave all external publication to the user unless separately requested.
