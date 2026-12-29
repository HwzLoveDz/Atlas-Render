"""Build a self-contained Cycles scene and render one or more board views. Run only in a fresh background process."""

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="Prepared board.json with adjacent board.npz")
    p.add_argument("--out", required=True, type=Path, help="A new output directory")
    p.add_argument("--look", type=Path, help="Optional photographic setup / legacy mesh metadata")
    p.add_argument("--palette", choices=["green", "blue", "black", "red", "purple", "white"])
    p.add_argument(
        "--views", nargs="+", default=["hero", "flat"], help="hero flat @REF or saved shot keys"
    )
    p.add_argument("--width", type=int, default=2880)
    p.add_argument("--samples", type=int, default=48)
    p.add_argument(
        "--device",
        type=str.upper,
        default="AUTO",
        choices=["AUTO", "CUDA", "CPU", "OPTIX", "METAL", "HIP", "ONEAPI"],
    )
    p.add_argument(
        "--exposure",
        choices=["balanced", "detail", "off"],
        default="balanced",
        help="Meter the Cycles frame and protect highlights, or preserve previous settings",
    )
    p.add_argument(
        "--ev-bias", type=float, default=0.0, help="Fine exposure trim in EV (-0.5 to +0.5)"
    )
    p.add_argument("--threads", type=int, default=10)
    p.add_argument("--scene-only", action="store_true")
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else None)
    if args.width < 128 or args.width % 4 or args.samples <= 0 or args.threads <= 0:
        p.error("Specify 4:3 width divisible by 4, valid samples and threads")
    if args.out.exists():
        p.error("Use a new --out directory")
    if len(args.views) != len({s.casefold().lstrip("@") for s in args.views}):
        p.error("Choose unique shots")
    if not all(re.fullmatch(r"@?[\w+-]{1,39}", k) for k in args.views):
        p.error("Use simple shot names, no paths")
    if any(
        re.fullmatch(r"(?i)(?:aux|prn|nul|con|com[1-9]|lpt[1-9])", key.lstrip("@"))
        for key in args.views
    ):
        p.error("Use a non-reserved filename for the view")
    return args


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def drop_text_chunks(path):
    """Remove Blender scene names, timestamps and other text; preserve raw pixel chunks."""
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Unexpected output format")
    pos = 8
    blocks = [data[:pos]]
    while pos + 12 <= len(data):
        end = pos + int.from_bytes(data[pos : pos + 4], "big") + 12
        tag = data[pos + 4 : pos + 8]
        if end > len(data):
            raise ValueError("Truncated PNG")
        if tag not in (b"tEXt", b"iTXt", b"zTXt", b"tIME", b"eXIf"):
            blocks.append(data[pos:end])
        pos = end
        if tag == b"IEND" and pos == len(data):
            path.write_bytes(b"".join(blocks))
            return
    raise ValueError("Missing PNG terminator")


def select_device(scene, want):
    if want != "CPU":
        pref = bpy.context.preferences.addons["cycles"].preferences
        for backend in ["CUDA", "METAL", "HIP", "ONEAPI"] if want == "AUTO" else [want]:
            try:
                pref.compute_device_type = backend
                pref.refresh_devices()
                cards = [dev.name for dev in pref.devices if dev.type == backend]
                if not cards:
                    continue
                for dev in pref.devices:
                    dev.use = dev.type == backend
                scene.cycles.device = "GPU"
                return backend + " " + ", ".join(cards)
            except (TypeError, RuntimeError, ValueError, AttributeError):
                continue
        if want != "AUTO":
            raise RuntimeError("Requested backend unavailable: " + want)
    scene.cycles.device = "CPU"
    return "CPU"


def configure(s, a):
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 0.001
    s.unit_settings.length_unit = "MILLIMETERS"
    s.render.engine = "CYCLES"
    s.render.resolution_percentage = 100
    s.render.resolution_x = a.width
    s.render.resolution_y = a.width * 3 // 4
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGB"
    s.render.image_settings.color_depth = "8"
    s.render.film_transparent = False
    s.render.use_stamp = False
    if hasattr(s.render, "use_file_extension"):
        s.render.use_file_extension = True
    s.render.use_persistent_data = False
    s.render.threads_mode = "FIXED"
    s.render.threads = a.threads
    s.cycles.use_auto_tile = True
    s.cycles.tile_size = 960
    s.cycles.samples = a.samples
    s.cycles.max_bounces = 5
    s.cycles.diffuse_bounces = 2
    s.cycles.glossy_bounces = 3
    s.cycles.sample_clamp_indirect = 3.5
    s.cycles.use_denoising = True
    s.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(s.cycles, "denoising_use_gpu"):
        s.cycles.denoising_use_gpu = False
    s.cycles.use_adaptive_sampling = True
    s.cycles.adaptive_threshold = 0.024
    s.cycles.adaptive_min_samples = min(a.samples, 6)
    s.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
    s.cycles.filter_width = 1.37
    s.cycles.use_light_tree = True
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    s.view_settings.exposure = -0.175
    return select_device(s, a.device)


def obj(name, data, coll):
    root = bpy.context.scene.collection
    if coll not in root.children:
        root.children.link(bpy.data.collections.new(coll))
    item = bpy.data.objects.new(name, data)
    root.children[coll].objects.link(item)
    return item


def group(name, mat, facts):
    ref = name.split(".")[0]
    if name.startswith("front."):
        return "07  Opposite geometry"
    if mat in ("solder", "wetting", "modulejoint"):
        return "06  Reflow"
    if ref in facts["components"]:
        if ref.startswith(("CN", "J")):
            return "05  Connectors"
        if ref.startswith(("C", "R", "L")):
            return "03  Passive components"
        return "04  Components"
    if mat in ("ink", "gold"):
        return "02  Legend and finish"
    return "01  Board"


def load_mesh(file, db, mats, facts, look):
    points = []
    part_bounds = {}
    refs = set(facts["components"])
    passive = set(facts.get("DNP", [])) | set(facts.get("tinned_only", []))
    intended = set(facts.get("fitted", refs - passive))
    if set(facts.get("DNP", [])) & set(facts.get("tinned_only", [])):
        raise ValueError("Conflicting finishes for empty site")
    if not passive <= refs or (passive & intended) or intended | passive != refs:
        raise ValueError("Invalid fitted/DNP map")
    if not db.get("objects"):
        raise ValueError("Empty scene")
    with np.load(file, allow_pickle=False) as data:
        for ident, name, mat, smooth, bev, angle in db["objects"]:
            v = data[ident + "v"]
            f = data[ident + "f"]
            if not (
                v.ndim == 2
                and v.shape[1] == 3
                and f.ndim == 2
                and f.shape[1] in (3, 4)
                and len(f)
                and np.issubdtype(f.dtype, np.integer)
                and np.isfinite(v).all()
                and f.min() >= 0
                and f.max() < len(v)
            ):
                raise ValueError("Corrupt mesh: " + name)
            ref = name.split(".")[0]
            if ref in passive:
                raise ValueError("Body or joint assigned to unmounted reference: " + ref)
            lo, hi = np.min(v, axis=0), np.max(v, axis=0)
            if ref in refs:
                part_bounds.setdefault(ref, []).extend([lo, hi])
            # Actual vertex extrema for framing. Avoid the empty corners of rectangular bounds on round boards.
            points.append(v)
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(v.tolist(), [], f.tolist())
            mesh.materials.append(mats[mat])
            if mesh.validate(verbose=False):
                raise ValueError("Blender had to repair mesh: " + name)
            mesh.update()
            ob = obj(name, mesh, group(name, mat, facts))
            ob["surface"] = mat
            if ref in refs:
                ob["ref"] = ref
                ob["part"] = str(facts["components"][ref][-1] or "")
            if smooth:
                mesh.shade_smooth()
                mesh.set_sharp_from_angle(angle=math.radians(angle))
            if bev:
                mod = ob.modifiers.new("Edge radius", "BEVEL")
                mod.width = bev
                mod.segments = 3
                mod.limit_method = "ANGLE"
                mod.angle_limit = math.radians(angle)
                mod.harden_normals = True
                mod.use_clamp_overlap = True
                if mat in (
                    "ceramic1",
                    "ceramic2",
                    "ceramic3",
                    "ceramic4",
                    "epoxy",
                    "lcp",
                    "pa_black_matte",
                    "ni_au",
                    "ni_sn",
                    "nylon",
                    "ferrite",
                    "nickel",
                    "stamped",
                ):
                    w = ob.modifiers.new("Planar normals", "WEIGHTED_NORMAL")
                    w.keep_sharp = True
    if set(part_bounds) != intended:
        raise ValueError(
            "Missing or unexpected geometry: " + str(sorted(set(part_bounds) ^ intended))
        )
    font = None
    if look.get("font") and db.get("ink"):
        font = bpy.data.fonts.load(str(Path(look["font"]).resolve()))
    for text, x, y, z, h, ang, mat, sc in db.get("ink", []):
        if not text or "•" in text:
            continue
        data = bpy.data.curves.new("Etch " + text, "FONT")
        data.body = text
        data.size = h * 1.53
        data.space_character = 1.13
        data.align_x = data.align_y = "CENTER"
        if font:
            data.font = font
        data.resolution_u = 6
        data.extrude = 0.00025
        ob = obj("Etch source", data, "04  Components")
        ob.location = (x, y, z)
        ob.scale.x = sc
        ob.rotation_euler[2] = math.radians(ang)
        data.materials.append(mats[mat])
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(deps))
        new = obj("Etch " + text, me, "04  Components")
        new.matrix_world = ob.matrix_world.copy()
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.curves.remove(data)
    if font:
        bpy.data.fonts.remove(font)
    return np.concatenate(points), part_bounds


def aim(ob, at, to):
    ob.location = at
    ob.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()


def studio(s, settings, center, extent, z_min, *, lights=None):
    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    s.world = world
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.885, 0.92, 1.0, 1)
    bg.inputs[1].default_value = 0.091
    origin = Vector(settings.get("origin", [*center[:2], 0]))
    factor = float(settings.get("scale", extent / 36.0))
    if factor <= 0:
        raise ValueError("Bad studio scale")
    for name, at, to, w, h, power, color in (shaders.LIGHTS if lights is None else lights):
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "RECTANGLE"
        light.size = w * factor
        light.size_y = h * factor
        light.energy = power * factor**2
        light.color = color
        aim(
            obj(name, light, "10  Studio"), origin + Vector(at) * factor, origin + Vector(to) * factor
        )
    z = settings.get("floor_z", float(z_min) - 0.03)
    if z > z_min + 0.001:
        raise ValueError("Backdrop would cut into the assembly")
    bpy.ops.mesh.primitive_plane_add(size=max(20 * extent, 750 * factor), location=(*origin[:2], z))
    floor = bpy.context.object
    floor.name = "Matte stage"
    floor.data.materials.append(
        shaders.sha("Charcoal", "161a20", 0.609, 0.0, 0.36, 5, 0.022, 0.158, var=0.25)
    )


def frame(camera, points):
    # Compute actual image bounds in the camera basis including overhanging connectors.
    bpy.context.view_layer.update()
    rot = np.array(camera.matrix_world.to_3x3(), dtype=float)
    loc = np.array(camera.location)
    near = float("inf")
    lo = np.array([np.inf, np.inf])
    hi = -lo
    for start in range(0, len(points), 200000):
        q = (points[start : start + 200000] - loc) @ rot
        near = min(near, -q[:, 2].max())
        if camera.data.type == "ORTHO":
            uv = q[:, :2] / camera.data.ortho_scale
        else:
            uv = q[:, :2] * (-camera.data.lens / camera.data.sensor_width) / q[:, 2:3]
        uv = uv * np.array([1.0, 4 / 3]) + 0.5
        lo = np.minimum(lo, uv.min(axis=0))
        hi = np.maximum(hi, uv.max(axis=0))
    return float(min(lo.min(), 1.0 - hi.max())), [float(t) for t in (*lo, *hi)], near


def camera(key, points, center, extent, parts, meta, overrides):
    data = bpy.data.cameras.new(key)
    ob = obj(key, data, "09  Cameras")
    if ob.name != key:
        raise ValueError("Camera name collides with existing object: " + key)
    spec = overrides.get(key, {})
    zoomed = key.startswith("@")
    if key not in ("flat", "hero") and not zoomed and key not in overrides:
        raise ValueError("Unknown view: " + key)
    ortho = spec.get("ortho", key == "flat")
    data.lens = spec.get("lens", 82)
    data.sensor_width = 36
    data.sensor_fit = "HORIZONTAL"
    data.clip_start = 0.025
    data.clip_end = max(1500, extent * 16.0)
    target = list(center)
    span = extent * 1.12
    depth = 0.104
    if zoomed:
        ref = key[1:]
        if ref not in meta["components"]:
            raise ValueError("Reference not present on this face: " + ref)
        x, y = meta["components"][ref][:2]
        bounds = parts.get(ref, [])
        if len(bounds):
            mn, mx = np.min(bounds, axis=0), np.max(bounds, axis=0)
            span = max(7.5, float(max(mx[0] - mn[0], (mx[1] - mn[1]) * 4 / 3)) * 2.4)
            target = [x, y, float((mn[2] + mx[2]) * 0.5)]
        else:
            span, target = 9.05, [x, y, 0.26]
        depth = 0.25
    target = spec.get("target", target)
    vector = spec.get("offset", (0, 0, 1) if ortho else ((6, -24, 54) if zoomed else (-17, -34, 72)))
    roll = spec.get("roll", 0 if ortho else (-8 if zoomed else 7))
    span = spec.get("span", span)
    if span <= 0 or len(target) != 3 or not Vector(vector).length:
        raise ValueError("Invalid camera rig")
    if ortho:
        data.type = "ORTHO"
    for step in range(8):
        distance = span * data.lens / data.sensor_width
        aim(ob, Vector(target) + Vector(vector).normalized() * distance, target)
        ob.rotation_euler.rotate_axis("Z", math.radians(roll))
        if ortho:
            data.ortho_scale = span
        if zoomed or (key not in ("hero", "flat") and not spec.get("full_board")):
            return camera_done(ob, target, spec.get("depth", depth), ortho, span, None)
        border, rect, near = frame(ob, points)
        if "span" in spec:
            if near <= data.clip_start or border < 0.001:
                raise ValueError("Camera crops board or connector, adjust span/target")
            break
        if near > data.clip_start and 0.044 <= border <= 0.087:
            break
        span *= max(0.4, (0.5 - border) / 0.435) if near > data.clip_start else 1.7
    if near <= data.clip_start or border < 0.001:
        raise ValueError("Cannot fit board into view")
    return camera_done(ob, target, spec.get("depth", depth), ortho, span, rect)


def camera_done(ob, target, depth, ortho, span, rect):
    if not ortho and depth:
        ob.data.dof.use_dof = True
        ob.data.dof.focus_distance = (Vector(target) - ob.location).length
        ob.data.dof.aperture_fstop = depth
        ob.data.dof.aperture_blades = 9
    return ob, {
        "span": float(span),
        "target": list(map(float, target)),
        "board_extent_in_frame": rect,
        "lens": float(ob.data.lens),
        "ortho": bool(ortho),
    }


def inspect_scene(s, meta, look):
    from mathutils.bvhtree import BVHTree

    deps = bpy.context.evaluated_depsgraph_get()
    meshes = [o for o in s.objects if o.type == "MESH"]
    refs = {o.get("ref") for o in meshes if o.get("ref")}
    expected = set(meta["components"]) - set(meta.get("DNP", [])) - set(meta.get("tinned_only", []))
    if refs != expected:
        raise ValueError("Saved scene does not match fitted references")
    if any(bpy.data.libraries) or any(
        t.filepath and not t.packed_file for t in bpy.data.images if t.source == "FILE"
    ):
        raise ValueError("External scene dependency found")
    surfaces = {
        o.get("surface"): BVHTree.FromObject(o, deps)
        for o in meshes
        if o.get("surface") in ("wetting", "gold")
    }
    checked = 0
    checks = meta.get("mask_checks", []) + look.get("check_pads", [])
    if not set(meta.get("DNP", []) + meta.get("tinned_only", [])) <= {p[0] for p in checks}:
        raise ValueError("Supply finish probes for all unmounted positions")
    for ref, expected_mat, xy, fraction in checks:
        if (
            ref not in meta["components"]
            or not 0.998 <= fraction <= 1.00001
            or expected_mat != ("gold" if ref in meta.get("DNP", []) else "wetting")
        ):
            raise ValueError(f"Bad finish probe for {ref}")
        if expected_mat not in surfaces:
            raise ValueError("Missing finish " + expected_mat)
        pos = Vector([*xy, 1.0])
        down = Vector((0.0, 0.0, -1.0))
        seen = [k for k, m in surfaces.items() if m.ray_cast(pos, down, 1.0)[0] is not None]
        if seen != [expected_mat]:
            raise ValueError(f"Check {ref} finish at {xy}: {seen} vs {expected_mat}")
        if ref in meta.get("DNP", []) or ref in meta.get("tinned_only", []):
            hit, _, _, _, ob, _ = s.ray_cast(deps, Vector([*xy, 1000.0]), down, distance=1001.0)
            if not hit or ob.get("surface") != expected_mat:
                raise ValueError(f"Unexpected obstruction/residue above empty site {ref}")
        checked += 1
    return dict(
        objects=len(meshes),
        materials=len({m.name for o in meshes for m in o.data.materials if m}),
        fitted=sorted(refs),
        dnp=meta.get("DNP", []),
        finish_probes=checked,
    )


def run(a):
    if not bpy.app.background:
        raise RuntimeError("Use background Blender, never the active interactive scene.")
    raw = a.input.resolve()
    mesh = raw.with_suffix(".npz")
    sources = {"mesh_sha256": sha(mesh), "metadata_sha256": sha(raw)}
    meta_json = json.loads(raw.read_text("utf-8-sig"))
    facts = meta_json["facts"]
    if "mesh_sha256" in facts and facts["mesh_sha256"] != sources["mesh_sha256"]:
        raise ValueError("Stale or mismatched mesh pair")
    if a.look:
        sources["look_sha256"] = sha(a.look)
    from spec import read_spec

    look = read_spec(a.look) if a.look else {}
    for k in ("identity", "side", "mode", "palette", "surface_finish"):
        if k not in facts:
            if k not in look:
                raise ValueError("Supply legacy scene metadata: " + k)
            facts[k] = look[k]
        elif k in look and facts[k] != look[k]:
            raise ValueError("Look metadata disagrees with " + k)
    if facts["side"] not in ("bottom", "top") or facts["mode"] not in ("bare", "assembled"):
        raise ValueError("Bad scene side or population mode")
    if facts["mode"] == "bare" and facts["components"]:
        raise ValueError("Bare scene must not contain components")
    if facts.get("render_fit"):
        raise ValueError("Reconcile any prototype overrides with a separate reviewed input first.")
    palette = a.palette or facts["palette"]
    if look.get("font"):
        sources["font_sha256"] = sha(Path(look["font"]))
    print("Render PID", os.getpid(), "Blender", bpy.app.version_string, flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    device = configure(s, a)
    print("Device:", device, flush=True)
    mats = shaders.materials(
        palette,
        facts["surface_finish"],
        facts.get("ink_color"),
        None if a.palette else facts.get("custom_palette"),
    )
    pts, parts = load_mesh(mesh, meta_json, mats, facts, look)
    mn = pts.min(axis=0).astype(float)
    mx = pts.max(axis=0).astype(float)
    extent = float(max(mx[0] - mn[0], (mx[1] - mn[1]) * 4 / 3))
    center = (mn + mx) / 2
    center[2] = max(0.0, float(mx[2]) * 0.23)
    studio(s, look.get("studio", facts.get("studio", {})), center, extent, mn[2])
    shots = {}
    cams = {}
    for key in a.views:
        cams[key], shots[key] = camera(
            key,
            pts,
            center,
            extent,
            parts,
            facts,
            {**facts.get("shots", {}), **look.get("shots", {})},
        )
    s.camera = cams[a.views[0]]
    s["board"] = str(facts["identity"])
    s["side"] = facts["side"]
    s["assembly"] = facts["mode"]
    s["empty_sites"] = ", ".join(facts.get("DNP", []))
    s["tinned_only"] = ", ".join(facts.get("tinned_only", []))
    s["finish"] = facts["surface_finish"]
    s["mask"] = palette
    s["purpose"] = (
        "Appearance preview. Geometry in mm. Verify production, clearance and lot markings separately."
    )
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_perspective = "CAMERA"
            space.clip_start = 0.015
            space.clip_end = max(1500.0, extent * 16)
            space.shading.color_type = "MATERIAL"
            space.overlay.show_overlays = False
    notes = bpy.data.texts.new("Assembly and sources")
    notes.write(
        json.dumps(
            {
                k: facts.get(k)
                for k in (
                    "identity",
                    "side",
                    "mode",
                    "model_basis",
                    "notes",
                    "DNP",
                    "tinned_only",
                    "source",
                    "finish",
                )
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    import exposure

    baseline_ev = float(s.view_settings.exposure)
    meters = {}

    def measure(scene):
        try:
            return exposure.protect(scene, a.exposure, a.ev_bias, requested=baseline_ev)
        except RuntimeError:
            if a.device != "AUTO" or scene.cycles.device != "GPU":
                raise
            scene.cycles.device = "CPU"
            return exposure.protect(scene, a.exposure, a.ev_bias, requested=baseline_ev)

    if not a.scene_only and a.exposure != "off":
        meters[a.views[0]] = measure(s)
    s.render.filepath = "//render.png"
    a.out.mkdir(parents=True, exist_ok=False)
    path = a.out.resolve()
    saved = path / "board.blend"
    # Save and actually re-open the generated scene. Render the checked version.
    bpy.ops.wm.save_as_mainfile(filepath=str(saved), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(saved), load_ui=False, use_scripts=False)
    s = bpy.context.scene
    bpy.context.view_layer.update()
    qa = inspect_scene(s, facts, look)
    report = dict(
        identity=facts["identity"],
        side=facts["side"],
        mode=facts["mode"],
        palette=palette,
        palette_override=bool(a.palette),
        finish=facts["surface_finish"],
        sha256=sources,
        blend_sha256=sha(saved),
        backend=device,
        renderer="Atlas Render",
        renderer_version=__version__,
        blender=bpy.app.version_string,
        resolution=[s.render.resolution_x, s.render.resolution_y],
        samples=s.cycles.samples,
        stage="proof" if a.width < 2880 or a.samples < 48 else "standard",
        notes=facts.get("notes", []),
        warnings=facts.get("source", {}).get("warnings", []),
        shots=shots,
        qa=qa,
        images={},
        scene_only=a.scene_only,
        exposure=meters,
    )
    if not a.scene_only:
        for key in a.views:
            s.camera = bpy.data.objects[key]
            if key != a.views[0] and a.exposure != "off":
                meters[key] = measure(s)
            file = path / (key.lstrip("@") + ".png")
            s.render.filepath = str(file)
            print("Rendering", key, flush=True)
            try:
                bpy.ops.render.render(write_still=True)
            except RuntimeError as err:
                if a.device != "AUTO" or s.cycles.device != "GPU":
                    raise
                report["warnings"].append("GPU render failed. Retried on CPU: " + str(err)[:160])
                s.cycles.device = "CPU"
                bpy.ops.render.render(write_still=True)
            if not file.is_file():
                raise RuntimeError("Missing final image")
            drop_text_chunks(file)
            report["images"][file.name] = {"sha256": sha(file), "device": s.cycles.device}
    if sha(raw) != sources["metadata_sha256"] or sha(mesh) != sources["mesh_sha256"]:
        raise RuntimeError("Source changed during render")
    if a.look and sha(a.look) != sources["look_sha256"]:
        raise RuntimeError("Look changed during render")
    if look.get("font") and sha(Path(look["font"])) != sources["font_sha256"]:
        raise RuntimeError("Font changed during render")
    (path / "render.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), "utf8"
    )
    print("Saved and verified", saved, "finish probes", qa["finish_probes"], flush=True)


if __name__ == "__main__":
    a = cli()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _version import __version__
    import bpy
    import numpy as np
    import shaders
    from mathutils import Vector

    run(a)
