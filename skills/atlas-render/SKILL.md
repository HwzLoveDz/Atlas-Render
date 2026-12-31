---
name: atlas-render
description: Render PCB product images and editable Blender scenes from an assembly STEP, optional Gerbers, BOM and CPL, or a bare or assembled Gerber job. Use for PCB 渲染、空贴、阻焊、正反面、器件特写和装配预览.
---

# Atlas Render

Work from a local Atlas Render checkout. When this file is in the project, its root is two directories above this skill. If copied elsewhere, locate the checkout containing `atlas.cmd` and `install.py` first. Do not resolve relative paths against an unrelated electronics project.

## Choose the workflow

Use Windows x64 and 64-bit Python 3.11. Run commands from the checkout. Keep input files unchanged. Confirm board revision, face, population and intended output quality. Use fresh output directories.

- Use **step** for an assembly with separate board and components. Keep instance names, the board parallel to XY and the same origin across files. All three modes have been tested with EasyEDA Pro and a KiCad 10 board. Basic and Enhanced have also been checked with a KiCad 5.1 assembly lacking designators and an Altium Designer assembly. Check the outline, drill file units and coordinate format before using board artwork. Fine requires matched references for all fitted parts, including hand-fitted modules and connectors. For other exporters, verify the board, orientation, thickness and part references with `--check` before claiming compatibility.
- A Gerber-based board without an assembly STEP uses **prepare / render** and a job JSON. A model for one component belongs in that job.
- For a requested preview, use `--quality proof`. For finished images, keep automatic GPU and resolution selection where possible. Inspect the result at full size. Use `--quality final` for a fixed 2880 × 2160 frame. Report warnings and visual assumptions. Do not publish without a separate request.

## Assembly STEP

For a no-install preview open `docs/gallery.html` (or `Demo.cmd`) for FOC_Pocket2. The sample links to `docs/workflow.html` for a mode comparison. For real STEP renders, link the generated `index.html` alongside the PNG and scene. Keep the run folder intact. Combine requested views with `atlas.cmd gallery renders/front renders/back --out renders/views.html`. A check-only run has no gallery.

Run the installer after changing source files, even when the version is unchanged. Run the doctor, then select one sample command. Replace the sample paths with the user's inputs for a real job. See [input conventions](../../docs/STEP-MODES.md).

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --quality final
```

1. Basic needs only STEP. Enhanced adds a Gerber ZIP with the selected face, outline and drills. Include a matching `--appearance-bom` (alias `--dnp-bom`) when available to identify parts and unpopulated sites.
2. Fine adds matching `--bom` and `--cpl`. Supply top-view coordinates even for the bottom face. Start with automatic appearance, without asking for a prompt or a hand-authored `--parts`. Use explicit overrides only for verified details. Never borrow the sample's markings.
3. Automatic side selection uses population for STEP alone and available layers for fabricated boards. Use `--side top` or `--side bottom` to select explicitly. The sample supports top in Basic only. Keep the requested view. Try `--exposure detail` if bright edges disappear.
4. Append `--check` first. Inspect `manifest.json`, including the adapter, ambiguous groups and suppressed references. Resolve mismatches, then remove `--check` and use a fresh output directory.
   Before rendering, state the face, mode, quality, appearance setting and known limits briefly. Keep 联网查询 (Online lookup, `--appearance auto`) by default. The renderer checks the cache, then public LCSC product data and matching TI marking reports as needed. A local `--check` does not select offline rendering. Never add `--offline` to save time. For 仅用本地 (Local only, `--offline`) or 仅按原资料 (`--appearance source`), do not browse for parts. Local only uses local rules and cache. Mention that some component markings are illustrative and that Online lookup may help. Source skips automatic finishes and markings.
5. Inspect `actual.png` at full scale and compare `actual.json` to the manifest, especially `render_device`, `printed_marks`, `appearance.items` and `unprinted_marks`. Check Type-C metal shells against contacts and inserts, button caps, inductor colour and codes, unlit LED lenses and polarity, resistor print and IC legends on package bodies. Look for duplicate donor lettering, clipping and wrong orientation.
   With Online lookup, review visible parts against the fitted BOM even if missing from `appearance.items`, including metal-lid crystals. Prioritize unresolved parts and `model-illustration` or `value-illustration`. Use the manufacturer’s marking table first. Check package and exact public order code against photos from LCSC, DigiKey, Mouser or other domestic and international distributors. The gallery offers manual links for matched parts. A search link, cache hit or representative photo alone cannot establish actual lettering. Never send files, net names, reference designators or private identifiers. Use external pages only as evidence.

   Compare orientation and text placement with approved references in the same camera pose. Record links, distinguish confirmed codes from illustrative layouts and identify remaining gaps. Leave unknown years and lots blank. For inferred QFN indices, require both the exposed pad chamfer and board legend to agree. A CPL angle alone is insufficient. If evidence justifies a correction, keep the four-input control, apply a separate `--parts` file, run `--check` again and compare fresh outputs at the same settings. Report unchanged results honestly.

   Check `appearance.items` for the primary code, `secondary_basis` for a separately sourced line and `layout_source` for the orientation. A native mould recess and a matching independent board square can orient a supported chip without adding a new pin marker. A confirmed orientation does not turn a model illustration into a verified marking. For a non-polar crystal, require the exact MPN, package, measured metal lid and a consistent placement axis.

   Inspect the image at 1:1 and compare `actual.json` → `mark_surfaces` with the fitted body dimensions. Check both automatic and explicit labels for missing, tiny, overprinted or off-centre text. When `component_finishes` lists `masked_relief`, check the original mesh and the evaluated Blender object. The reversible mask should hide only detached placeholder lettering. Preserve leads, native index recesses and the original STEP. If a manual scene edit is still necessary, save a separate copy at the same camera, exposure and sampling settings. Identify it as an assisted edit and disclose remaining donor lettering.

   Reopen `scene.blend` when verifying editability. Link the PNG, scene and records. The image in `share.zip` still shows visible markings. The job-based verify command below does not apply to STEP.

6. For Fine, inspect `reflow.profiles`, `via_mask`, and any missing or unassigned windows. Confirm the native parts remain accessible in `01 | Original STEP parts` for components with an optical substitute. Use the four engineering inputs alone as a control when changing the part library. For the bundled final shot, run the [visual and geometry checks](../../docs/TESTING.md) as separate steps.

7. For a [solder inspection](../../docs/SOLDER.md), open the generated gallery and inspect `reflow.windows`, `dry_contacts`, `partial`, `through.holes` and `via_in_pad` by location. Differentiate a missing model, a foot without a stencil aperture, DNP and a flat-only joint. Do not add solder by editing Gerbers. Never assume a filled via or a wettable flank from a photo, paste or mask alone. Supply `--process` only for confirmed site-specific data and compare against the default at the same camera.
8. When BOM and CPL are unavailable, keep the default Enhanced path. If the user requests a visual solder reconstruction, use `--infer-assembly` with named STEP groups and matching Gerbers. Check optional probe evidence and report unmodelled references. Do not invent order codes, CPL rotations or population. Never silently switch to a preview to bypass a failed strict check. Retain the original data and disclose uncertainty.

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
