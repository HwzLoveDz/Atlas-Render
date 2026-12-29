"""Run with the studio interpreter after rendering the three README examples."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import bpy
from mathutils import Vector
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


def check_printed_package(scene, dressed, dg):
    assert "U3 index" in scene.objects and "U3 print bar" in scene.objects
    assert {o.data.body for o in scene.objects if o.type == "FONT"} == {
        "CLG6",
        "6A17",
        "24",
        "32",
        "74",
    }
    assert (
        abs(
            next(
                o.rotation_euler.z for o in scene.objects if o.type == "FONT" and o.data.body == "24"
            )
        )
        < 1e-6
    )
    check_index(scene, dressed, dg)


def check_index(scene, dressed, dg):
    assert abs(scene.objects["U3 index"].dimensions.z - 0.044) < 0.002
    # The cavity must be open to the camera, not covered by an old lid.
    bowl = scene.objects["U3 index"]
    casing = next(
        o for o in dressed.objects if o.get("package_ref") == "U3" and o.get("role") == "epoxy"
    )
    pt = Vector((bowl.data.vertices[-1].co.x, bowl.data.vertices[-1].co.y, 2))
    axis = Vector((0, 0, -1))
    high = world_tree(casing, dg).ray_cast(pt, axis)[0]
    low = world_tree(bowl, dg).ray_cast(pt, axis)[0]
    assert low is not None and (high is None or high.z < low.z)


root = Path(__file__).resolve().parents[1]
sample = root / "samples/FOC_Pocket2"
source = (sample / "board.step").read_bytes()
assert b"PRODUCT('R7~" in source
if len(sys.argv) not in (4, 5):
    raise SystemExit("Pass Basic, Enhanced, automatic Fine and optionally Fine with --parts.")
fine_variants = set()
for key, arg in zip(("basic", "enhanced", "fine", "fine"), sys.argv[1:]):
    label = key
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
        plain = "parts.json" not in inputs["files"]
        label = "fine-auto" if plain else "fine-with-parts"
        assert label not in fine_variants, "Supply one automatic and one custom Fine result"
        fine_variants.add(label)
        files = {"board.step", "fab.zip", "bom", "cpl"}
        if not plain:
            files.add("parts.json")
        assert set(inputs["files"]) == files
        for field in files:
            name = field + ".csv" if field in ("bom", "cpl") else field
            assert inputs["files"][field] == hashlib.sha256((sample / name).read_bytes()).hexdigest()
        assert report["dnp"] == ["R7"] and report["cpl_count"] == 50
        flow = report["reflow"]
        assert flow == inputs["reflow"] and flow["bare_dnp"] == {"R7": 2}
        assert flow["apertures"] == 145 and flow["fitted_windows"] == 143
        assert flow["joint_count"] == report["illustrative_joints"] == 143
        assert len(flow["joints_by_ref"]) == 50 and not flow["missing"]
        assert flow["flat_only"] == flow["unmatched_windows"] == 0
        assert not flow["warnings"] and not report["unprinted_marks"]
        assert report["plated_walls"] == 9 and report["tented_vias"] == 145
        assert inputs["via_mask"] == report["via_mask"] == {"covered": 145, "partial": 13, "open": 12}
        assert report["metal_lids"] == ["Y2"] and report["warm_contacts"] == ["J6"]
        assert report["module_bonds"] == {"U4": 2}
        assert set(report["standoff_mm"]) == set(flow["joints_by_ref"])
        assert 0 < min(report["standoff_mm"].values()) <= max(report["standoff_mm"].values()) < 0.11
        for ref, count in {
            "C37": 2,
            "C38": 2,
            "R24": 2,
            "D2": 3,
            "Y2": 4,
            "J2": 8,
            "J4": 8,
            "J6": 6,
            "U3": 17,
            "U4": 10,
        }.items():
            assert flow["joints_by_ref"][ref] == count, ref
    image = (folder / "actual.png").read_bytes()
    assert hashlib.sha256(image).hexdigest() == report["png"]
    with zipfile.ZipFile(folder / "share.zip") as share:
        assert share.namelist() == ["actual.png"] and share.read("actual.png") == image
    bpy.ops.wm.open_mainfile(filepath=str(folder / "scene.blend"), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    assert not [
        p for p in bpy.utils.blend_paths(absolute=True, packed=False) if p and not Path(p).is_file()
    ]
    assert scene.camera.data.lens == 82 and scene.render.filepath == "//actual.png"
    refs = {o.name.split(":")[0] for o in scene.objects}
    assert "R7" not in refs and {"J2", "J4", "J6", "U3", "Y2", "C38"} <= refs
    if key != "basic":
        # Query the saved geometry, not just the suppression receipt. Probe both
        # R7 pad centres in the viewed face, and a fitted R24 lead.
        dg = bpy.context.evaluated_depsgraph_get()
        for name in ("CAM gold", "CAM paste"):
            tree = BVHTree.FromObject(scene.objects[name], dg)
            for x, y in ((3.96, -5.32), (3.32, -4.67)):
                hit = tree.ray_cast(Vector((x, y, 2)), Vector((0, 0, -1)))[0]
                assert (hit is not None) == (name == "CAM gold"), (key, name, x, y)
            assert tree.ray_cast(Vector((-1.68, 3.075, 2)), Vector((0, 0, -1)))[0] is not None
    if key == "fine":
        joints = Counter(o["designator"] for o in scene.objects if "designator" in o)
        assert joints == flow["joints_by_ref"]
        # Assignment alone cannot detect a floating fillet. Check each saved
        # joint against metal belonging to its own component in world space.
        metals = {
            "nickel",
            "contact",
            "ni_sn",
            "ni_au",
            "electrode",
            "leadplate",
            "brushed",
            "stamped",
        }
        leads = {}
        for part in scene.objects:
            if (
                part.get("native_backup")
                or part.hide_render
                or any(c.hide_render for c in part.users_collection)
            ):
                continue
            if part.get("role") in metals and ":" in part.name:
                ref = part.name.split(":", 1)[0]
                leads.setdefault(ref, []).append(world_tree(part, dg))
        for obj in scene.objects:
            if "designator" in obj:
                joint = world_tree(obj, dg)
                assert any(joint.overlap(lead) for lead in leads[obj["designator"]]), obj.name
        assert (
            Counter(o["on_carrier"] for o in scene.objects if "on_carrier" in o)
            == report["module_bonds"]
        )
        connector = next(
            o for o in scene.objects if o.name.startswith("J6:") and o.get("role") == "stamped"
        )
        # The socket has four gold contacts, four gold tails and two tin anchors.
        assert report["connector_finishes"] == {"J6": connector["finish_profile"]}
        assert connector.data.materials[1].name.startswith("Anchor | Sn over Ni")
        assert connector.data.materials[2].name.startswith("Socket | Au over Ni")
        assert any(
            o.name.startswith("J6:")
            and o.active_material
            and o.active_material.name.startswith("Black PA")
            for o in scene.objects
        )
        warm = [f for f in connector.data.polygons if f.material_index == 2]
        anchors = [f for f in connector.data.polygons if f.material_index == 1]
        assert len(anchors) + len(warm) == len(connector.data.polygons)
        assert all(abs(f.center.y) < 2.5 for f in warm)
        assert anchors and all(abs(f.center.y) > 3 for f in anchors)
        for raised in (True, False):
            assert {round(f.center.y / 1.5 - 0.5) for f in warm if (f.center.z > 0.32) == raised} == {
                -2,
                -1,
                0,
                1,
            }
        assert scene.cycles.max_bounces == 8 and abs(scene.cycles.filter_width - 1.31) < 0.0001
        assert abs(scene.objects["Rake"].data.energy - 2370) < 1
        assert scene.objects["Plated through walls"]["plated_count"] == 9
        assert scene.objects["Tented via relief"]["covered_vias"] == 145
        assert scene.objects["Tented via relief"]["partial_vias"] == 13
        assert scene.objects["Y2 metal lid"].active_material.name.startswith("Kovar can")
        archive = bpy.data.collections["01 | Original STEP parts"]
        dressed = bpy.data.collections["02 | Package finish"]
        assert archive.hide_render and archive.hide_viewport
        assert not dressed.hide_render and not dressed.hide_viewport
        profiles = flow["profiles"]
        assert Counter(
            v["dimension_source"] for v in profiles.values() if "dimension_source" in v
        ) == {"step": 24, "profile": 18}
        assert set(report["refined_packages"]) == set(profiles)
        families = {"mlcc": 27, "thick-film": 15, "crystal": 1, "power-sip": 1}
        if plain:
            expected = {"D2": "74", "Q1": "24", "U3": "CLG"}
            fonts = [o for o in scene.objects if o.type == "FONT"]
            assert report["marks"] == inputs["printed_marks"] == expected
            assert (
                len(fonts) == len(expected)
                and {o["package_ref"]: o.data.body for o in fonts} == expected
            )
            assert all(o["mark_basis"] == "manufacturer" for o in fonts)
            assert (
                report.get("covered_generic_legend") == ["D2"] and "D2 legend fill" in scene.objects
            )
            assert "U3 index" in scene.objects and "U3 print bar" in scene.objects
            assert profiles["U3"]["mould_index"] == "NW"
            assert profiles["U3"]["index_source"] == "step-chamfer+silkscreen"
            assert "D2" not in profiles
            assert inputs["appearance"]["items"]["U3"]["omitted_fields"] == ["year", "lot"]
            families["qfn"] = 1
            check_index(scene, dressed, dg)
        else:
            families.update({"gullwing": 1, "qfn": 1})
            check_printed_package(scene, dressed, dg)
        assert Counter(p["family"] for p in profiles.values()) == families
        assert sum(p.get("contoured_toes", 0) for p in profiles.values()) == 84
        assert sum(p.get("clipped_toes", 0) for p in profiles.values()) > 0
        assert flow["formed_leads"] == {
            "D2": 3,
            "J2": 8,
            "J4": 8,
            "J6": 6,
            "U3": 16,
            "Y2": 4,
            "Q1": 3,
        }
        originals = {o.name.split(":")[0] for o in archive.objects}
        assert originals == set(profiles) | {"Board"}
        assert all(o.get("native_backup") and o.location.length < 1e-6 for o in archive.objects)
        assert {o.get("package_ref") for o in dressed.objects if "package_ref" in o} == set(profiles)
        assert (
            sum(o.get("role") == "nickel" and o.get("package_ref") == "C1" for o in dressed.objects)
            == 2
        )
        assert abs(profiles["R24"]["dimensions_mm"][2] - 0.35) < 1e-5
        assert abs(profiles["C2"]["dimensions_mm"][2] - 1.6) < 1e-5
        assert scene.objects["Routed laminate"].active_material.name.startswith("Routed FR4")
        assert scene.objects["Via drill walls"]["plated_count"] == 170
        assert report["substrate"] == inputs["substrate"]
        assert report["substrate"]["through_cutouts"] == 190
        assert abs(report["substrate"]["thickness_mm"] - 1.02) < 0.001
        for bond in (o for o in dressed.objects if o.get("on_carrier")):
            surface = world_tree(bond, dg)
            hits = Counter(
                o.get("role")
                for o in dressed.objects
                if o.get("package_ref") == bond["on_carrier"]
                and o.get("role") in {"leadplate", "electrode"}
                and surface.overlap(world_tree(o, dg))
            )
            assert hits == {"leadplate": 1, "electrode": 1}, hits
    (board,) = [o for o in scene.objects if o.name.startswith("Board:")]
    board.data.update()
    assert {f.material_index for f in board.data.polygons} == {0, 1}
    for face in board.data.polygons:
        expected = "Solder resist on FR4" if abs(face.center.z) < 1e-5 else "Routed FR4"
        assert board.data.materials[face.material_index].name.startswith(expected)
    print("PASS", label, report["resolution"], report["renderer"], report["mask_plane_mm2"])
