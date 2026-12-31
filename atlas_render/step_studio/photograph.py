"""One selected view, always built from source geometry."""

from pathlib import Path
import sys
import json
import hashlib
import time
import bpy
import numpy as np
from mathutils import Matrix, Vector

base = Path(__file__).resolve().parent
out = Path.cwd()


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def get(p):
    return json.loads(Path(p).read_bytes())


prepared = get("manifest.json")
mode = prepared["mode"]
fine = mode == "fine"
basic_only = mode == "basic"
t0 = time.monotonic()
for file, sha in prepared["files"].items():
    if digest(Path(file)) != sha:
        raise ValueError("Inputs changed")
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
assert not len(s.objects)
s.render.engine = "CYCLES"
s.render.resolution_x = 2880
s.render.resolution_y = 2160
s.render.resolution_percentage = 100
s.render.threads_mode = "FIXED"
s.render.threads = 6
s.unit_settings.system = "METRIC"
s.unit_settings.scale_length = 0.001
s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
s.cycles.samples = 56
s.cycles.seed = 3511
s.cycles.max_bounces = 8
s.cycles.diffuse_bounces = 2
s.cycles.glossy_bounces = 3
s.cycles.transmission_bounces = 6
s.cycles.sample_clamp_indirect = 3.5
s.cycles.filter_width = 1.31
s.cycles.adaptive_threshold = 0.0165
s.cycles.adaptive_min_samples = 12
s.cycles.use_denoising = True
s.cycles.denoiser = "OPENIMAGEDENOISE"
s.cycles.denoising_use_gpu = False
s.cycles.use_auto_tile = True
s.cycles.tile_size = 960
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGB"

sys.path.insert(0, str(base))
import capture

prefs = bpy.context.preferences.addons["cycles"].preferences
device = capture.choose_device(
    prefs, prepared["device"], capture.vram() if prepared["device"] != "CPU" else {}
)
s.cycles.device = "CPU" if device["backend"] == "CPU" else "GPU"
quality = capture.quality(prepared["quality"], device, mode)
device = capture.prefer_optix(
    prefs, device, prepared["device"], quality, prepared["quality"] == "auto"
)
if device["backend"] == "OPTIX" and getattr(prefs, "has_optixdenoiser_gpu_devices", lambda: False)():
    s.cycles.denoiser = "OPTIX"
    s.cycles.denoising_use_gpu = True
device["denoiser"] = s.cycles.denoiser
if quality == "proof":
    s.render.resolution_x = 1120
    s.render.resolution_y = 840
    s.cycles.samples = 8
    s.cycles.adaptive_min_samples = 4
elif quality == "ultra":
    s.render.resolution_x = 5760
    s.render.resolution_y = 4320
    s.cycles.tile_size = 720
print(
    "Cycles",
    device["backend"],
    device["name"],
    s.render.resolution_x,
    "×",
    s.render.resolution_y,
    flush=True,
)
w = bpy.data.worlds.new("World")
w.use_nodes = True
s.world = w
w.node_tree.nodes["Background"].inputs[0].default_value = (0.885, 0.92, 1, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = 0.091


def mesh(name, v, f, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.validate()
    me.update()
    obj = bpy.data.objects.new(name, me)
    s.collection.objects.link(obj)
    me.materials.append(mat)
    return obj


def basic(key, rgb):
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    m.diffuse_color = (*rgb, 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*rgb, 1)
    return m


desc = get("raw.json")
data = np.load("raw.npz")
info = {"via": [], "bounds": {}, "pads": []} if basic_only else get("films.json")
if not basic_only:
    films = np.load("films.npz")
report = dict(
    mode=mode,
    blender=bpy.app.version_string,
    inputs=prepared,
    marks={},
    render_device=device,
    resolved_quality=quality,
)
lo = np.min([p["lo"] for p in desc["parts"]], axis=0)
hi = np.max([p["hi"] for p in desc["parts"]], axis=0)
center = Vector((-(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, 0))
span = max(hi[0] - lo[0], (hi[1] - lo[1]) * 4 / 3)
# Calibrate to the full assembly, including the projecting connector,
# rather than the smaller PCB outline. Keep the studio fixed across modes.
scale = float((round(span, 3) or span) / 35.675)
studio_offset = Vector((4.70, 0, 0))


sys.path.insert(0, str(base))
import surface
import finishes

sys.path.insert(0, str(base.parent / "engine"))
import shaders
import render

render.bpy = bpy
render.shaders = shaders
render.Vector = Vector
mat = shaders.materials(prepared.get("palette", "green"), "enig")
plan = get("appearance.json")
decorate = plan["setting"] != "source"
if decorate:
    finishes.materials(mat, shaders)
groups = {}
for part in desc["parts"]:
    groups.setdefault(part["names"][1].split("~")[0], []).append(part)
origin = list(center + studio_offset * scale)
z_min = -float(hi[2])
# Use a higher grazing light to keep routed walls legible without making
# the laminate outshine the solder. Job-based scenes keep their own rig.
rake = ("Rake", (-5, -30, 13), (-5, 1, 0), 23, 4, 2370, (0.97, 0.985, 1.0))
lights = [rake if row[0] == "Rake" else row for row in shaders.LIGHTS]
render.studio(
    s,
    dict(origin=origin, scale=scale, floor_z=z_min - 0.07),
    list(center),
    float(span),
    z_min,
    lights=lights,
)
s.view_settings.exposure = -0.175
details = get("finish.json")
families = {}
for part in desc["parts"]:
    families.setdefault(part["names"][1].split("~")[0], []).append(details["roles"][part["key"]])
if fine:
    refs = info["refs"]
    surface.matte_housing(mat["lcp"])
    plated = {
        ref for ref, item in refs.items() if item["mpn"].upper().replace("-", "") == "5040500491"
    }
    if plated:
        surface.plated_polyamide(mat, shaders)
        report["connector_finishes"] = {}
    assert set(info["bounds"]) == set(refs) and not set(info["dnp"]).intersection(refs)
    report.update(
        cpl_count=len(refs),
        dnp=info["dnp"],
        origin_offsets_mm={k: v["offset"] for k, v in refs.items() if v["offset"] > 0.06},
    )
h = hashlib.sha256()
profiles = surface.edge_profiles(desc["parts"], details["roles"], data, refs) if fine else {}
refined = info["reflow"].get("profiles", {}) if fine else {}
report["rolled_chips"] = sorted(profiles.keys() - refined.keys())
substitute_board = fine and "substrate" in info
if refined or substitute_board:
    archive = bpy.data.collections.new("01 | Original STEP parts")
    archive.hide_viewport = archive.hide_render = True
    finish = bpy.data.collections.new("02 | Package finish")
    for collection in [archive, finish]:
        s.collection.children.link(collection)
for p in desc["parts"]:
    ref = p["names"][1].split("~")[0]
    k = p["key"]
    c = p["rgb"] or [0.45, 0.45, 0.45]
    col = "".join("%02x" % round(x * 255) for x in c)
    name = ref + ":" + col + ":" + k
    v = data[k + "v"] * np.array([-1, 1, -1], dtype="f4")
    f = data[k + "f"]
    h.update(name.encode())
    h.update(v.tobytes())
    h.update(f.tobytes())
    role = surface.package_role(
        ref, details["roles"][k], col, refs.get(ref, {}) if fine else {}, families[ref]
    )
    if not fine and details["roles"][k].endswith("_print"):
        role = "step_print"
    spec = plan["items"].get(ref, {})
    if decorate and ref != "Board" and ref not in refined:
        role = finishes.classify(p, spec, role, groups[ref], details.get("faces", {}).get(ref))
    verts, ix = np.unique(v.round(6), axis=0, return_inverse=True)
    ob = mesh(name, verts.tolist(), ix.reshape(-1)[f].tolist(), mat.get(role) or basic(name, c))
    ob["role"] = role
    if ref == "Board":
        # Same assembly plane as layers.py. Never colour bevels or routed walls.
        ob.data.materials.append(mat["maskdeep"])
        area = 0.0
        for face in ob.data.polygons:
            if abs(face.normal.z) > 0.99999 and all(
                abs(ob.data.vertices[i].co.z) < 1e-5 for i in face.vertices
            ):
                face.material_index = 1
                area += face.area
        report["mask_plane_mm2"] = report.get("mask_plane_mm2", 0.0) + area
        ob.data.update()
        if fine and not substitute_board and area > 0:
            ob.shape_key_add(name="STEP original")
            key = ob.shape_key_add(name="Mask surface")
            for pt in key.data:
                if abs(pt.co.z) < 1e-5:
                    pt.co.z -= 0.008
            key.value = 1.0
    if (substitute_board and ref == "Board") or (
        fine and ref in refined and role not in refined[ref].get("retain", [])
    ):
        # Archive unmodified source, preserving both the audit trail and the
        # ability to swap the two collections in the Outliner.
        ob["native_backup"] = True
        if ref in refs:
            ob["mpn"] = refs[ref]["mpn"]
        archive.objects.link(ob)
        s.collection.objects.unlink(ob)
        continue
    if fine and ref in refs:
        ob["mpn"] = refs[ref]["mpn"]
        ob.location.z = details["lifts"].get(ref, 0.0)
        if ref in profiles and role == "resblack" and "alumina" not in families[ref]:
            # Fine: add the visible substrate without inventing a separate body.
            if details["roles"][k] == "passive_print":
                ob.data.materials[0] = mat["alumina"]
            else:
                ob.data.materials[0] = surface.resistor_body(mat)
        if ref in plated and role == "lcp":
            ob.data.materials[0] = mat["polyamide"]
        elif role == "interposer":
            ob.data.materials.append(mat["microgreen"])
            for face in ob.data.polygons:
                if face.normal.z > 0.96:
                    face.material_index = 1
        elif (
            role == "stamped"
            and ref.upper().startswith(("J", "CN"))
            and not spec.get("family") == "usb-c"
        ):
            # Retainers and formed contact feet can share a STEP colour.
            tinted = surface.contact_finish(
                ob,
                verts,
                ref in info.get("warm_contacts", []) or ref in plated,
                mat,
                plated=ref in plated,
            )
            if "finish_profile" in ob:
                report["connector_finishes"][ref] = ob["finish_profile"]
            if tinted:
                report.setdefault("warm_contacts", []).append(ref)
    if spec and ref not in refined:
        finishes.apply(ob, verts, p, ref, role, mat, details.get("faces", {}), report, surface, plan)
    if ref in profiles and surface.roll_passive(ob, verts, profiles[ref]):
        report.setdefault("rounded_groups", []).append(k)
    elif ref != "Board":
        surface.soften(
            ob, role, np.ptp(v, axis=0), fine, refs[ref]["package"] if fine and ref in refs else ""
        )
if fine:
    if substitute_board:
        surface.substrate(info["substrate"], films, mesh, mat, finish)
        surface.barrels(
            info["drill_walls"], info["substrate"]["thickness_mm"], mat, mesh, through_vias=True
        )
        report["substrate"] = info["substrate"]
    report["module_bonds"] = {}
    live = set()
    for name, role, v, f, smooth, bevel, threshold in details.get("bodies", []):
        ref, label = name.split(".", 1)
        if ref not in refined:
            raise ValueError("Unmatched package " + ref)
        live.add(ref)
        name = ref + " metal lid" if label == "cap" and role == "brushed" else ref + ": " + label
        if label == "index" and role == "dot":
            name = ref + " index"
        piece = mesh(name, v, f, mat[role])
        piece["role"] = role
        piece["mpn"] = refs[ref]["mpn"]
        piece["package_ref"] = ref
        finish.objects.link(piece)
        s.collection.objects.unlink(piece)
        surface.edges(piece, smooth, bevel, threshold, role)
        if role == "modulejoint":
            piece["on_carrier"] = ref
            report["module_bonds"][ref] = report["module_bonds"].get(ref, 0) + 1
    if live != set(refined):
        raise ValueError("Incomplete package finish")
    report["refined_packages"] = sorted(live)
if report.get("mask_plane_mm2", 0) <= 0:
    raise ValueError("未找到所选板面，请检查 STEP 导出原点")
report["raw"] = h.hexdigest()
hf = hashlib.sha256()
for k, role in (
    []
    if basic_only
    else [("copper", "resin"), ("gold", "gold"), ("silk", "ink"), ("paste", "wetting")]
):
    v, f = films[k + "v"], films[k + "f"]
    hf.update(v.tobytes())
    hf.update(f.tobytes())
    ob = mesh("CAM " + k, v.tolist(), f.tolist(), mat[role])
    if fine and len(f):
        surface.film(ob, k)
if fine and "plugv" in films:
    for key in ("plugv", "plugf"):
        hf.update(films[key].tobytes())
    mesh(
        "Non-conductive via plugs", films["plugv"].tolist(), films["plugf"].tolist(), mat["resinpit"]
    )
report["artwork"] = hf.hexdigest()
count = 0
for ref, v, f in details["joints"]:
    if not basic_only and not fine:
        cx, cy = np.asarray(v[:20])[:, :2].mean(axis=0) * np.array([-1, 1])
        if not any(
            p[0] - 0.03 <= cx <= p[2] + 0.03 and p[1] - 0.03 <= cy <= p[3] + 0.03
            for p in info["pads"]
        ):
            continue
    joint = mesh(ref + " visual solder", v, f, mat["solder"])
    joint.data.shade_smooth()
    if fine:
        joint.data.set_sharp_from_angle(angle=np.deg2rad(72 if ref in profiles else 54))
    joint["designator"] = ref
    count += 1
report["illustrative_joints"] = count
if fine:
    pins = details.get("through", [])
    if len(pins) != info["reflow"]["through"]["joint_count"]:
        raise ValueError("Through-hole fillet count does not match the preparation record")
    for ref, v, f in pins:
        cap = mesh(ref + " through solder", v, f, mat["solder"])
        cap.data.shade_smooth()
        cap.data.set_sharp_from_angle(angle=np.deg2rad(54))
        cap["through_ref"] = ref
    report["through_joints"] = len(pins)
if not basic_only:
    surface.dimples(info["via_mask"], films, mat, mesh)
    report["via_mask"] = info["via_mask"]
if fine:
    thickness = max(p["hi"][2] for p in desc["parts"] if p["names"][1].startswith("Board~"))
    surface.barrels(info["barrels"], thickness, mat, mesh)
    report["plated_walls"] = len(info["barrels"])
    report["tented_vias"] = info["via_mask"]["covered"]
    report["standoff_mm"] = details["lifts"]
    report["reflow"] = info["reflow"]
    if count != info["reflow"]["joint_count"]:
        raise ValueError("Rendered joint count does not match the preparation record")
    for ref, v, f in details.get("module_bonds", []):
        bond = mesh(ref + " interposer bond", v, f, mat["modulejoint"])
        bond.data.shade_smooth()
        bond["on_carrier"] = ref
        report["module_bonds"][ref] = 1 + report["module_bonds"].get(ref, 0)
if decorate:
    finishes.led_interiors(details, desc, plan, mat, mesh, report, surface)
if fine or plan["marks"]:
    details.setdefault("lifts", {})
    details.setdefault("faces", {})
    info.setdefault("reflow", {})
    info.setdefault("refs", {})
    for ref, item in plan["items"].items():
        info["refs"].setdefault(ref, {"package": item["package"]})
    info.update(marks=plan["marks"], print_style=plan["styles"], finish_items=plan["items"])
    surface.finish_tops(details, info, mat, mesh, report)
cam = bpy.data.cameras.new("82mm")
cam.lens = 82
cam.sensor_width = 36
cam.sensor_fit = "HORIZONTAL"
o = bpy.data.objects.new("Atlas camera", cam)
s.collection.objects.link(o)
s.camera = o
o.matrix_world = Matrix(
    (
        (0.935957074, 0.283527911, -0.208797321, -24.59446907),
        (-0.347486556, 0.839564025, -0.417594701, -39.39893723),
        (0.056898978, 0.463404953, 0.884317994, 83.66833496),
        (0, 0, 0, 1),
    )
)
o.location = center + scale * (o.location + studio_offset)
if prepared.get("azimuth") is not None or prepared.get("elevation") is not None:
    import math

    az = math.radians(prepared["azimuth"] or 0)
    el = math.radians(prepared["elevation"] or 60)
    normal = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    right = Vector((math.cos(az), math.sin(az), 0))
    up = normal.cross(right)
    rot = Matrix((right, up, normal)).transposed().to_4x4()
    # Fit each solid's bounds in the perspective frustum, including protruding plugs.
    dist = 0
    for part in desc["parts"]:
        import itertools

        for x, y, z in itertools.product(*zip(part["lo"], part["hi"])):
            pt = Vector((-x, y, -z)) - center
            radius = max(abs(pt.dot(right)), abs(pt.dot(up)) * 4 / 3)
            dist = max(dist, pt.dot(normal) + radius * cam.lens / 18 * 1.09)
    rot.translation = center + normal * dist
    o.matrix_world = rot
    cam.clip_end = max(1000, dist * 3)
else:
    # Preserve the calibrated hero shot. Only pull back if physical vertices
    # (including tall modules) would cross the safety margin.
    bpy.context.view_layer.update()
    transform = o.matrix_world.copy()
    offset = transform.translation - center
    normal = transform.to_3x3().col[2].normalized()
    aim = transform.translation - normal * offset.dot(normal)
    needed = capture.fit_distance(
        data, desc["parts"], np.asarray(aim), np.asarray(transform), cam.lens
    )
    delta = max(0.0, needed - offset.dot(normal))
    if delta > 0.001:
        transform.translation += normal * delta
        o.matrix_world = transform
    report["camera_retreat_mm"] = round(float(delta), 4)
    cam.clip_end = max(1000, (offset.length + delta) * 3)
cam.dof.use_dof = True
focus = center + Vector((-0.30 * scale, -0.21 * scale, 0.68))
cam.dof.focus_distance = (focus - o.location).length
cam.dof.aperture_fstop = 0.104
cam.dof.aperture_blades = 9
bpy.context.view_layer.update()
if fine:
    # Project after auto-fit, with the actual aspect, tilt and sensor settings.
    projection = o.calc_matrix_camera(
        bpy.context.evaluated_depsgraph_get(), x=s.render.resolution_x, y=s.render.resolution_y
    )
    report["review_projection"] = [list(row) for row in projection @ o.matrix_world.inverted()]
report.update(
    camera=[list(k) for k in o.matrix_world],
    lens=cam.lens,
    lights=[(x.name, x.data.energy) for x in s.objects if x.type == "LIGHT"],
    exposure=s.view_settings.exposure,
    build_s=round(time.monotonic() - t0, 2),
)
import exposure

profile = prepared.get("exposure", "balanced")
try:
    if profile != "off":
        report["meter"] = exposure.protect(s, profile, prepared.get("ev_bias", 0.0))
        report["exposure"] = s.view_settings.exposure
    else:
        report["meter"] = {"profile": "off"}
    s.render.filepath = "//actual.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "scene.blend"), compress=True)
    s.render.filepath = str(out / "actual.png")
    bpy.ops.render.render(write_still=True)
except RuntimeError as exc:
    retry = capture.retry_choice(device, prepared["device"], prepared["quality"], quality, exc)
    if retry:
        (out / "retry.json").write_text(json.dumps([device["backend"], *retry]), encoding="utf-8")
    raise
render.drop_text_chunks(out / "actual.png")
report.update(
    renderer=s.cycles.device + " Cycles",
    resolution=[s.render.resolution_x, s.render.resolution_y],
    samples=s.cycles.samples,
    png=digest(out / "actual.png"),
    total_s=round(time.monotonic() - t0, 2),
)
(out / "actual.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
