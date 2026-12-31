"""Reopen saved Fine scenes with the studio Python. No changes are saved."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree


def world_tree(obj, graph):
    """Include bevels and shape keys when checking the saved metal surfaces."""
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        return BVHTree.FromPolygons(
            [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices],
            [tuple(face.vertices) for face in mesh.polygons],
            epsilon=0.00025,
        )
    finally:
        evaluated.to_mesh_clear()


def verify(folder, case):
    report = json.loads((folder / "actual.json").read_bytes())
    info = json.loads((folder / "manifest.json").read_bytes())
    assert info == report["inputs"] and info["mode"] == "fine"
    flow = report["reflow"]
    assert flow == info["reflow"]
    image = (folder / "actual.png").read_bytes()
    assert hashlib.sha256(image).hexdigest() == report["png"]
    with ZipFile(folder / "share.zip") as share:
        assert share.namelist() == ["actual.png"] and share.read("actual.png") == image
    bpy.ops.wm.open_mainfile(filepath=str(folder / "scene.blend"), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    assert not [
        p for p in bpy.utils.blend_paths(absolute=True, packed=False) if p and not Path(p).is_file()
    ]
    metals = {
        "nickel",
        "contact",
        "stamped",
        "leadplate",
        "electrode",
        "brushed",
        "seal",
        "terminal",
        "ni_sn",
        "ni_au",
    }
    leads = defaultdict(list)
    joints = []
    for obj in scene.objects:
        if (
            obj.get("native_backup")
            or obj.hide_render
            or any(c.hide_render for c in obj.users_collection)
        ):
            continue
        if obj.get("role") in metals and ":" in obj.name:
            leads[obj.name.split(":")[0]].append(world_tree(obj, dg))
        if "designator" in obj or "through_ref" in obj:
            joints.append(obj)
    assert Counter(o["designator"] for o in joints if "designator" in o) == flow["joints_by_ref"]
    assert (
        Counter(o["through_ref"] for o in joints if "through_ref" in o)
        == flow["through"]["joints_by_ref"]
    )
    assert report["through_joints"] == flow["through"]["joint_count"]
    assert len(flow["windows"]) == flow["apertures"]
    assert sorted(w["joint"] for w in flow["windows"] if "joint" in w) == list(
        range(flow["joint_count"])
    )
    gold = world_tree(scene.objects["CAM gold"], dg)
    paste = world_tree(scene.objects["CAM paste"], dg)
    gaps = []
    for obj in joints:
        ref = obj.get("designator") or obj["through_ref"]
        joint = world_tree(obj, dg)
        if not any(joint.overlap(tree) for tree in leads[ref]):
            gaps.append(obj.name + " / terminal")
        if "through_ref" in obj:
            if not joint.overlap(gold):
                gaps.append(obj.name + " / annulus")
        elif not joint.overlap(paste):
            gaps.append(obj.name + " / solder film")
    print(folder.name, len(joints), "gaps", len(gaps), gaps[:32], flush=True)
    assert not gaps
    if "review_projection" in report:
        matrix = Matrix(report["review_projection"])
        for row in flow["windows"] + flow["dry_contacts"] + flow["through"]["holes"]:
            x, y = row["xy_mm"]
            p = Vector((x if info["side"] == "top" else -x, y, row.get("contact_z_mm", 0.0425)))
            hit = world_to_camera_view(scene, scene.camera, p)
            a, b, _, w = matrix @ p.to_4d()
            assert abs((1 + a / w) * 0.5 - hit.x) < 1.0e-5 and abs((1 + b / w) * 0.5 - hit.y) < 1.0e-5
    if case == "coupon":
        assert flow["apertures"] == 87 and flow["joint_count"] == 85
        assert not flow["warnings"] and not flow["partial"] and not flow["missing"]
        assert flow["through"]["joints_by_ref"] == {"SW2": 2, "J1": 2}
        assert flow["bare_dnp"] == {"R3": 2}
        assert flow["joints_by_ref"]["SW1"] == 4
        assert sum(w.get("profile") == "contour" and "SW1" in w["refs"] for w in flow["windows"]) == 2
        assert (
            sum(
                w.get("profile") == "bottom-termination" and "U2" in w["refs"]
                for w in flow["windows"]
            )
            == 20
        )
        capped = info.get("via_finishes", [])
        if capped:
            assert len(capped) == 2 and info["via_mask"]["copper-capped"] == 1
            assert sum(w.get("profile") == "wettable-flank" for w in flow["windows"]) == 6
        for x, filled in [(33.085, False), (36.915, bool(capped))]:
            for tree in (gold, paste):
                assert (
                    tree.ray_cast(Vector((x, 14.4, 3)), Vector((0, 0, -1)))[0] is not None
                ) == filled
        for x in (34.5, 35.9):
            for tree, expected in [(gold, True), (paste, False)]:
                assert (
                    tree.ray_cast(Vector((x, 30.26, 3)), Vector((0, 0, -1)))[0] is not None
                ) == expected
    elif case == "fault":
        assert info["assembly_inference"]["unmodelled"] == ["U7"]
        assert not info["dnp"] and not flow["bare_dnp"]
        assert sum(w["reason"] == "no-step-model" for w in flow["windows"]) == 6
        assert flow["partial"] == ["SW1"] and flow["dry_contacts"][0]["reason"] == "no-stencil"
        assert "U7" not in leads and flow["joints_by_ref"]["SW1"] == 3
    print("PASS", case, folder.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("coupon", "fault", "board"))
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    for directory in args.folders:
        verify(directory.resolve(), args.case)
