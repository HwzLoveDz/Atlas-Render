"""Run with the studio interpreter after rendering the three README examples."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import bpy

root = Path(__file__).resolve().parents[1]
sample = root / "samples/FOC_Pocket2"
source = (sample / "board.step").read_bytes()
assert b"PRODUCT('R7~" in source
if len(sys.argv) != 4:
    raise SystemExit("Pass basic, enhanced and fine output directories, in that order.")
for key, arg in zip(("basic", "enhanced", "fine"), sys.argv[1:]):
    folder = Path(arg).resolve()
    report = json.loads((folder / "actual.json").read_bytes())
    inputs = json.loads((folder / "manifest.json").read_bytes())
    assert inputs == report["inputs"] and report["mode"] == key
    assert inputs["files"]["board.step"] == hashlib.sha256(source).hexdigest()
    assert inputs["suppressed"] == ["R7"]
    assert inputs["source_groups"] - inputs["step_groups"] == 3
    assert 604 < report["mask_plane_mm2"] < 606
    if key == "basic":
        first = report
    else:
        for field in ("camera", "lights", "raw", "lens"):
            assert report[field] == first[field], field
    if key == "fine":
        assert report["dnp"] == ["R7"] and report["cpl_count"] == 50
    image = (folder / "actual.png").read_bytes()
    assert hashlib.sha256(image).hexdigest() == report["png"]
    with zipfile.ZipFile(folder / "share.zip") as share:
        assert share.namelist() == ["actual.png"] and share.read("actual.png") == image
    bpy.ops.wm.open_mainfile(filepath=str(folder / "scene.blend"), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    assert scene.camera.data.lens == 82 and scene.render.filepath == "//actual.png"
    refs = {o.name.split(":")[0] for o in scene.objects}
    assert "R7" not in refs and {"J2", "J4", "J6", "U3", "Y2", "C38"} <= refs
    board, = [o for o in scene.objects if o.name.startswith("Board:")]
    board.data.update()
    assert {f.material_index for f in board.data.polygons} == {0, 1}
    for face in board.data.polygons:
        expected = "Solder resist on FR4" if abs(face.center.z) < 1e-5 else "Routed FR4"
        assert board.data.materials[face.material_index].name.startswith(expected)
    print("PASS", key, report["resolution"], report["renderer"], report["mask_plane_mm2"])
