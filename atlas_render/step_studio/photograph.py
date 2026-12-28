"""One bottom view, always built from source geometry."""

from pathlib import Path
import re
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
s.cycles.seed = 17
s.cycles.max_bounces = 5
s.cycles.use_denoising = True
s.cycles.denoiser = "OPENIMAGEDENOISE"
s.cycles.denoising_use_gpu = False
s.cycles.use_auto_tile = True
s.cycles.tile_size = 960
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGB"

if prepared["quality"] == "proof":
    s.render.resolution_x = 1120
    s.render.resolution_y = 840
    s.cycles.samples = 8
s.cycles.device = "CPU"
if prepared["device"] != "CPU":
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "CUDA"
        prefs.refresh_devices()
        for dev in prefs.devices:
            dev.use = dev.type == "CUDA"
        if any(dev.use for dev in prefs.devices):
            s.cycles.device = "GPU"
    except (TypeError, RuntimeError):
        pass
    if prepared["device"] == "CUDA" and s.cycles.device != "GPU":
        raise RuntimeError("CUDA unavailable")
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
report = dict(mode=mode, blender=bpy.app.version_string, inputs=prepared, marks={})
lo = np.min([p["lo"] for p in desc["parts"]], axis=0)
hi = np.max([p["hi"] for p in desc["parts"]], axis=0)
center = Vector((-(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, 0))
span = max(hi[0] - lo[0], (hi[1] - lo[1]) * 4 / 3)
scale = float(span / 35.4)


def rgb(s):
    s = str(s).strip().lstrip("#")
    if not re.fullmatch("[0-9a-fA-F]{6}", s):
        raise ValueError(s)

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return [lin(int(s[i : i + 2], 16) / 255) for i in (0, 2, 4)]


def paint(key, c, metal, rough):
    mat = basic(key, rgb(c))
    bs = mat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Metallic"].default_value = float(metal)
    bs.inputs["Roughness"].default_value = float(rough)
    return mat


sys.path.insert(0, str(base.parent / "engine"))
import shaders
import render

render.bpy = bpy
render.shaders = shaders
render.Vector = Vector
mat = shaders.materials(prepared.get("palette","green"), "enig")
origin = list(center + Vector((5 * scale, 0, 0)))
z_min = -float(hi[2])
render.studio(
    s, dict(origin=origin, scale=scale, floor_z=z_min - 0.08), list(center), float(span), z_min
)
s.view_settings.exposure = 0.28
bw = 0.019 if fine else 0.013
details = get("finish.json")
marks = info["marks"].copy() if fine else {}
if fine:
    refs = info["refs"]
    assert set(info["bounds"]) == set(refs) and not set(info["dnp"]).intersection(refs)
    report.update(
        cpl_count=len(refs),
        dnp=info["dnp"],
        origin_offsets_mm={k: v["offset"] for k, v in refs.items() if v["offset"] > 0.06},
    )
h = hashlib.sha256()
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
    role = details["roles"][k]
    if fine and ref in refs:
        pack = refs[ref]["package"]
        if "QFN" in pack and role == "leadplate":
            role = "stamped"
        if "USIP" in pack and col == "868686":
            role = "magcore"
        if role.startswith("ceramic"):
            role = {
                "0402": "ceramic1",
                "0603": "ceramic3",
                "0805": "ceramic3",
                "1206": "ceramic2",
                "1210": "ceramic4",
            }.get(pack, role)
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
    if fine and ref in refs:
        ob["mpn"] = refs[ref]["mpn"]
    if bw > 0 and ref != "Board":
        ob.data.shade_smooth()
        ob.data.set_sharp_from_angle(angle=0.75)
        mod = ob.modifiers.new("Edge highlights", "BEVEL")
        mod.width = bw
        mod.segments = 3
        mod.limit_method = "ANGLE"
        mod.angle_limit = 0.78
        mod.harden_normals = True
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
    mesh("CAM " + k, v.tolist(), f.tolist(), mat.get(role) or basic(k, [0.4] * 3))
report["artwork"] = hf.hexdigest()
if details:
    count = 0
    for ref, v, f in details["joints"]:
        verts = np.asarray(v)
        cx, cy = verts[:20, :2].mean(axis=0) * np.array([-1, 1])
        pad = next(
            (
                p
                for p in info["pads"]
                if p[0] - 0.03 <= cx <= p[2] + 0.03 and p[1] - 0.03 <= cy <= p[3] + 0.03
            ),
            None,
        )
        if pad is None and not basic_only:
            continue
        if fine:
            if ref not in refs:
                continue
            for row in range(6):
                ring = verts[row * 20 : row * 20 + 20]
                target = np.array([-(pad[0] + pad[2]) / 2, (pad[1] + pad[3]) / 2])
                delta = np.clip(target - verts[:20, :2].mean(axis=0), -0.11, 0.11)
                ring[:, :2] += delta * (1 - row / 5)
                ring[:, 2] = 0.011 + ring[:, 2] * 1.35
        joint = mesh(ref + " visual solder", verts.tolist(), f, mat["solder"])
        joint.data.shade_smooth()
        count += 1
    report["illustrative_joints"] = count
    # Small relief for tented vias only where drill data explicitly identifies vias.
    vv = []
    ff = []
    for x, y, d in info["via"]:
        start = len(vv)
        vv.append((-x, y, 0.006))
        for j in range(20):
            a = j * np.pi / 10
            vv.append((-x + 0.54 * d * np.cos(a), y + 0.54 * d * np.sin(a), 0.011))
            ff.append((start, start + j + 1, start + (j + 1) % 20 + 1))
    if vv:
        mesh("Tented via relief", vv, ff, mat["resinpit"])
if marks:
    import math

    ink = paint("Device ink", "b6b1a5", 0.11, 0.57)
    for ref, txt in marks.items():
        if ref not in refs:
            continue
        spec = refs[ref]
        x, y = spec["xy"]
        lo, hi = info["bounds"][ref]
        # Some STEP bodies have raised generic package legends. A thin opaque print bed
        # on the existing moulding hides those letters without moving pins or editing CAD.
        if "SOT-323" in spec["package"]:
            z = -lo[2] + 0.002
            v = [
                (-x + dx, y + dy, z)
                for dx, dy in [(-0.51, -0.85), (0.51, -0.85), (0.51, 0.85), (-0.51, 0.85)]
            ]
            mesh(
                ref + " overprint",
                v,
                [(0, 1, 2, 3)],
                mat.get("epoxy") or mat.get("chip") or paint("Package print", "1b1c1e", 0, 0.55),
            )
            report.setdefault("covered_generic_legend", []).append(ref)
        curve = bpy.data.curves.new(ref + " mark", "FONT")
        curve.body = txt
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        ob = bpy.data.objects.new(ref + " manufacturer code (illustrative)", curve)
        s.collection.objects.link(ob)
        ob.location = (-x, y, -lo[2] + 0.004)
        ob.rotation_euler[2] = 0 if "QFN" in spec["package"] else -math.radians(spec["deg"] + 90)
        curve.size = min(0.5, (hi[0] - lo[0]) * 0.23)
        curve.materials.append(ink)
        report["marks"][ref] = txt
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
o.location = center + scale * (o.location + Vector((5, 0, 0)))
if prepared.get("azimuth") is not None or prepared.get("elevation") is not None:
    import math
    az = math.radians(prepared["azimuth"] or 0)
    el = math.radians(prepared["elevation"] or 60)
    normal = Vector((math.sin(az)*math.cos(el), -math.cos(az)*math.cos(el), math.sin(el)))
    right = Vector((math.cos(az), math.sin(az), 0))
    up = normal.cross(right)
    rot = Matrix((right, up, normal)).transposed().to_4x4()
    # Fit each solid's bounds in the perspective frustum, including protruding plugs.
    dist = 0
    for part in desc["parts"]:
        import itertools
        for x,y,z in itertools.product(*zip(part["lo"], part["hi"])):
            pt = Vector((-x,y,-z)) - center
            radius = max(abs(pt.dot(right)), abs(pt.dot(up))*4/3)
            dist = max(dist, pt.dot(normal) + radius * cam.lens / 18 * 1.09)
    rot.translation = center + normal * dist
    o.matrix_world = rot
    cam.clip_end = max(1000, dist * 3)
cam.dof.use_dof = True
cam.dof.focus_distance = (center + Vector((0, -0.21, 0.68)) - o.location).length
cam.dof.aperture_fstop = 0.104
cam.dof.aperture_blades = 9
bpy.context.view_layer.update()
report.update(
    camera=[list(k) for k in o.matrix_world],
    lens=cam.lens,
    lights=[(x.name, x.data.energy) for x in s.objects if x.type == "LIGHT"],
    exposure=s.view_settings.exposure,
    build_s=round(time.monotonic() - t0, 2),
)
import exposure

profile = prepared.get("exposure", "balanced")
if profile != "off":
    report["meter"] = exposure.protect(s, profile, prepared.get("ev_bias", 0.0))
    report["exposure"] = s.view_settings.exposure
else:
    report["meter"] = {"profile": "off"}
s.render.filepath = "//actual.png"
bpy.ops.wm.save_as_mainfile(filepath=str(out / "scene.blend"), compress=True)
s.render.filepath = str(out / "actual.png")
bpy.ops.render.render(write_still=True)
render.drop_text_chunks(out / "actual.png")
report.update(
    renderer=s.cycles.device + " Cycles",
    resolution=[s.render.resolution_x, s.render.resolution_y],
    samples=s.cycles.samples,
    png=digest(out / "actual.png"),
    total_s=round(time.monotonic() - t0, 2),
)
(out / "actual.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
