"""Non-destructive, millimetre-scale finishes for the native Blender view."""

import math
import re

import bpy
import numpy as np


def edges(ob, smooth, width, threshold, role):
    if smooth:
        ob.data.shade_smooth()
        ob.data.set_sharp_from_angle(angle=math.radians(threshold))
    if width:
        mod = ob.modifiers.new("Edge highlights", "BEVEL")
        mod.width = width
        mod.segments = 3
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(threshold)
        mod.harden_normals = True
        if role in {"nylon", "lcp", "epoxy", "stamped", "nickel", "brushed"} or role.startswith(
            "ceramic"
        ):
            norm = ob.modifiers.new("Planar normals", "WEIGHTED_NORMAL")
            norm.keep_sharp = True


def matte_housing(material):
    """Reduce oily highlights without losing the edge reflection on black LCP."""
    tree = material.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.inputs["Specular IOR Level"].default_value = 0.224
    bsdf.inputs["Coat Weight"].default_value = 0.021
    for node in tree.nodes:
        if node.type == "BUMP":
            node.inputs["Strength"].default_value = 0.085
    # Preserve the grain on the moulding while keeping its large faces quiet.
    bsdf.inputs["Roughness"].default_value = 0.38
    for link in list(bsdf.inputs["Roughness"].links):
        tree.links.remove(link)


def plated_polyamide(mat, shaders):
    """Black PA, gold contacts and tinned anchors for the verified socket family."""
    mat["polyamide"] = shaders.sha(
        "Black PA | moulded", "161719", 0.709, 0, 3.3, 25.5, 0.0149, 0.093, var=0
    )
    mat["socket_gold"] = shaders.sha(
        "Socket | Au over Ni", "f7cf82", 0.262, 0.985, 9.3, 56, 0.00036, 0.043, var=0.026
    )
    mat["socket_tin"] = shaders.sha(
        "Anchor | Sn over Ni", "c9c8c4", 0.326, 0.969, 9.3, 63, 0.00056, 0.056, var=0.026
    )
    for key, radius in (("polyamide", 0.035), ("socket_gold", 0.012), ("socket_tin", 0.013)):
        tree = mat[key].node_tree
        if key == "polyamide":
            tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.147
        bump = next(n for n in tree.nodes if n.type == "BUMP")
        bevel = tree.nodes.new("ShaderNodeBevel")
        bevel.location = (-160, -444)
        bevel.inputs["Radius"].default_value = radius
        bevel.samples = 3
        tree.links.new(bevel.outputs["Normal"], bump.inputs["Normal"])


def marker_finish(mat, radius):
    """A shallow optical recess on a removable decal. No cut into the STEP."""
    m = mat["dot"].copy()
    m.name = "Mould index | shallow recess"
    tree = m.node_tree
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.location = (-910, 760)
    distance = tree.nodes.new("ShaderNodeVectorMath")
    distance.location = (-690, 760)
    distance.operation = "DISTANCE"
    distance.inputs[1].default_value = (0.5, 0.5, 1.0)
    tree.links.new(coords.outputs["Generated"], distance.inputs[0])
    curve = tree.nodes.new("ShaderNodeMapRange")
    curve.interpolation_type = "SMOOTHERSTEP"
    curve.location = (-460, 760)
    curve.inputs["From Min"].default_value = 0.265
    curve.inputs["From Max"].default_value = 0.482
    tree.links.new(distance.outputs["Value"], curve.inputs["Value"])
    bump = tree.nodes.new("ShaderNodeBump")
    bump.location = (5, 700)
    bump.inputs["Distance"].default_value = min(0.027, radius * 0.23)
    bump.inputs["Strength"].default_value = 0.80
    tree.links.new(curve.outputs[0], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], tree.nodes["Principled BSDF"].inputs["Normal"])
    return m


def metal_groups(verts, triangles):
    """Identify independent stampings within one CAD colour, in any orientation."""
    teams = np.arange(len(verts))
    for _ in range(48):
        old = teams.copy()
        np.minimum.at(teams, triangles, teams[triangles].min(axis=1)[:, None])
        teams = teams[teams]
        if np.array_equal(teams, old):
            break
    else:
        return
    labels = teams[triangles[:, 0]]
    for key in np.unique(labels):
        v = verts[teams == key]
        xy = v[:, :2] - v[:, :2].mean(axis=0)
        _, basis = np.linalg.eigh(xy.T @ xy)
        w, d = sorted(np.ptp(xy @ basis, axis=0))
        yield np.flatnonzero(labels == key), w, d, v[:, 2].min(), v[:, 2].max()


def contact_finish(obj, verts, warm, mat, *, plated=False):
    """Resolve pins and tabs by geometry. By default only tint the mating row."""
    faces = obj.data.polygons
    if not len(faces):
        return 0
    triangles = np.array([p.vertices[:] for p in faces], dtype=int)
    ids = np.zeros(len(faces), dtype=int)
    # Default to stamped metal. Only coherent repeated pieces can be contacts.
    candidates = {}
    for indices, w, d, low, high in metal_groups(verts, triangles):
        tall = high - low
        if low <= 0.075 and (warm or w > 0.27):
            ids[indices] = 1
        if not warm or not 0.05 < w < 0.7 or d < 1.65 * w or tall < 0.14:
            continue
        group = tuple(np.round([w, d, tall, low], 2))
        candidates.setdefault(group, []).append(indices)
    rows = {key: items for key, items in candidates.items() if len(items) >= 2}
    # Molex 504050-0491: both the tails and the separate mating contacts
    # are gold. Require the two registered 1.5 mm rows and both wide tabs.
    if plated and len(rows) == 2 and all(len(g) == 4 for g in rows.values()):
        keys = sorted(rows, key=lambda k: k[3])

        def line(key):
            centers = np.array([verts[np.unique(triangles[j]), :2].mean(axis=0) for j in rows[key]])
            _, _, vh = np.linalg.svd(centers - centers.mean(axis=0), full_matrices=False)
            return centers, vh[0]

        tails, axis = line(keys[0])
        mates, _ = line(keys[1])
        reference = np.arange(4) * 1.5 + np.min(tails @ axis)
        normal = np.array([-axis[1], axis[0]])
        if (
            keys[0][3] <= 0.075 < keys[1][3]
            and all(abs(key[0] - 0.30) < 0.025 for key in keys)
            and all(
                np.allclose(np.sort(row @ axis), reference, atol=0.025)
                and np.ptp(row @ normal) < 0.025
                for row in (tails, mates)
            )
            and len([1 for _, w, _, lo, _ in metal_groups(verts, triangles) if w > 1 and lo < 0.075])
            == 2
        ):
            for groups in rows.values():
                for indices in groups:
                    ids[indices] = 2
            obj["finish_profile"] = "PA / Ni-Au contacts and tails / Ni-Sn anchors"
            obj.data.materials.append(mat["socket_tin"])
            obj.data.materials.append(mat["socket_gold"])
            for face in faces:
                face.material_index = int(ids[face.index])
            return int((ids == 2).sum())
    separate = [key for key in rows if key[3] > 0.075]
    # Warm only the raised mate. If the pins are continuous, leave the
    # first 0.32 mm above the seating plane tinned.
    for key in separate or [k for k in rows if k[2] > 0.55]:
        for indices in rows[key]:
            if not separate:
                indices = indices[verts[triangles[indices], 2].min(axis=1) > 0.32]
            ids[indices] = 2
    obj.data.materials.append(mat["nickel"])
    if np.any(ids == 2):
        obj.data.materials.append(mat["contact"])
    for face in faces:
        face.material_index = int(ids[face.index])
    return int((ids == 2).sum())


def resistor_body(mat):
    """Layer the glaze and the ceramic substrate on single-colour chip bodies."""
    if "layered" in mat:
        return mat["layered"]
    m = mat["resblack"].copy()
    m.name = "Thick film | glass over alumina"
    tree = m.node_tree
    pr = tree.nodes["Principled BSDF"]
    color = pr.inputs["Base Color"]
    source = color.links[0].from_socket
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.location = (-670, 830)
    split = tree.nodes.new("ShaderNodeSeparateXYZ")
    split.location = (-455, 830)
    tree.links.new(coords.outputs["Generated"], split.inputs[0])
    layer = tree.nodes.new("ShaderNodeMapRange")
    layer.location = (-230, 830)
    layer.inputs["From Min"].default_value = 0.67
    layer.inputs["From Max"].default_value = 0.71
    layer.clamp = True
    tree.links.new(split.outputs["Z"], layer.inputs["Value"])
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.location = (85, 650)
    mix.inputs[1].default_value = mat["alumina"].diffuse_color
    tree.links.new(layer.outputs[0], mix.inputs[0])
    tree.links.new(source, mix.inputs[2])
    tree.links.new(mix.outputs[0], color)
    mat["layered"] = m
    return m


def package_role(ref, role, col, spec, roles):
    pkg = spec.get("package", "").upper()
    if role == "housing_print":
        return "nylon" if "nylon" in roles else "lcp"
    if role == "package_print":
        return "brushed" if ref.upper().startswith("Y") else "epoxy"
    if role == "passive_print":
        role = (
            "resblack"
            if ref.upper().startswith("R")
            else next((v for v in roles if v.startswith("ceramic")), "ceramic2")
        )
    if ("QFN" in pkg or "SOT" in pkg) and role in {"leadplate", "stamped"}:
        return "nickel"
    if "USIP" in pkg and col == "868686":
        return "magcore"
    if role.startswith("ceramic"):
        # Case size, not the last digit of the designator, selects the dielectric.
        case = re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210)(?!\d)", pkg)
        if case:
            return {
                "0201": "ceramic3",
                "0402": "ceramic2",
                "0603": "ceramic2",
                "0805": "ceramic3",
                "1206": "ceramic2",
                "1210": "ceramic1",
            }[case[1]]
    return role


def edge_profiles(parts, roles, arrays, refs):
    """Derive one continuous edge warp per chip from its real paired terminals.

    A different warp on ceramic, engraving and nickel would split their common
    seams. Stay with the original shape when case, axis or edge radii are unknown.
    """
    profiles = {}
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if (
            ref not in refs
            or roles[p["key"]] != "nickel"
            or not re.fullmatch(r"[CR]\d+", ref.upper())
        ):
            continue
        spec = refs[ref]
        match = re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210)(?!\d)", spec["package"].upper())
        if not match:
            continue
        length, width = {
            "0201": (0.6, 0.3),
            "0402": (1.0, 0.5),
            "0603": (1.6, 0.8),
            "0805": (2.0, 1.25),
            "1206": (3.2, 1.6),
            "1210": (3.2, 2.5),
        }[match[1]]
        a = -math.radians(spec["deg"])
        basis = np.array(
            [[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0, 0, 1]]
        )
        v = (arrays[p["key"] + "v"] * [-1, 1, -1]) @ basis
        offset = (v.max(0) + v.min(0)) / 2
        half = np.ptp(v, axis=0) / 2
        v -= offset
        if (
            abs(length - 2 * half[0]) > 0.08 * length
            or abs(width - 2 * half[1]) > 0.12 * width
            or not 0.12 * width < half[2] < 0.7 * width
            or len(v) < 32
        ):
            continue
        inner = np.abs(v[:, 0]).min()
        if inner < length * 0.10:
            continue
        flat = v[v[:, 2] >= half[2] - 0.00001]
        old = half[1] - np.abs(flat[:, 1]).max()
        if old < 0.003 or old > min(half[1:]) * 0.42:
            continue
        target = min(0.235, min(half[1:]) * 0.206, (half[0] - inner) * 0.49)
        if target > old * 1.06:
            profiles[ref] = basis, offset, half, old, target, inner
    return profiles


def roll_passive(ob, vertices, profile):
    """A reversible, monotone warp. Never rescale or reposition the entire part."""
    basis, offset, half, old, target, inner = profile
    local = vertices @ basis - offset
    extent = np.abs(local)
    if np.any(extent.max(axis=0) > half + 0.012):
        return False
    for j in range(3):
        start = inner + 0.26 * (half[0] - inner) if j == 0 else 0.0
        u = extent[:, j]
        active = (u > start) & (u < half[j])
        local[active, j] = np.sign(local[active, j]) * np.interp(
            u[active], [start, half[j] - old, half[j]], [start, half[j] - target, half[j]]
        )
    ob.shape_key_add(name="STEP original")
    key = ob.shape_key_add(name="Rolled ceramic and plating")
    key.data.foreach_set("co", ((local + offset) @ basis.T).astype("f4").ravel())
    key.value = 1.0
    ob["visual_radius_mm"] = float(target)
    ob.data.shade_smooth()
    ob.data.set_sharp_from_angle(angle=0.75)
    return True


def soften(ob, role, size, fine, package=""):
    ob.data.shade_smooth()
    ob.data.set_sharp_from_angle(angle=0.75)
    if not fine:
        width = 0.013
    elif role.startswith("ceramic"):
        width = min(0.30, min(size) * 0.12)
    else:
        # Use local scale for pins and tiny packages. Leave planar decals alone.
        maximum = {
            "nylon": 0.013,
            "lcp": 0.015,
            "resblack": 0.028,
            "nickel": 0.095,
            "epoxy": 0.022,
            "magcore": 0.082,
            "electrode": 0.046,
            "stamped": 0.008,
        }.get(role, 0.021)
        if role == "nickel" and "QFN" in package.upper():
            maximum = 0.003
        if "SOT" in package.upper():
            if role == "nickel":
                maximum = 0.008 if "323" in package else 0.015
            elif role == "epoxy":
                maximum = 0.043
        width = min(maximum, min(size) * (0.065 if role == "nickel" else 0.084))
    if width < 0.001:
        return
    mod = ob.modifiers.new("Edge highlights", "BEVEL")
    mod.width = width
    mod.segments = 5 if width > 0.032 else 3
    mod.limit_method = "ANGLE"
    mod.angle_limit = 0.78
    mod.harden_normals = True
    if fine and role in {"nylon", "lcp", "epoxy", "stamped", "nickel"}:
        norm = ob.modifiers.new("Planar normals", "WEIGHTED_NORMAL")
        norm.keep_sharp = True


def substrate(spec, films, mesh, mat, group):
    v, f = films["substratev"], films["substratef"]
    depth = spec["thickness_mm"]
    for name, role, z0, z1, bevel in (
        ("Routed laminate", "laminate", -depth + 0.028, -0.028, 0.008),
        ("Mask on viewed face", "maskdeep", -0.031, -0.008, 0.003),
        ("Reverse mask", "maskdeep", -depth + 0.008, -depth + 0.031, 0.004),
    ):
        vv = v.copy()
        vv[:, 2] = np.where(v[:, 2] < -depth / 2, z0, z1)
        body = mesh(name, vv.tolist(), f.tolist(), mat[role])
        group.objects.link(body)
        bpy.context.scene.collection.objects.unlink(body)
        edges(body, True, bevel, 48, role)


def film(ob, kind):
    ob.data.shade_smooth()
    ob.data.set_sharp_from_angle(angle=math.radians(48))
    # Volumes are extruded from the actual artwork with flat undersides.
    lip = ob.modifiers.new("Soft printed edge", "BEVEL")
    lip.width = {"silk": 0.004, "gold": 0.0023, "copper": 0.004, "paste": 0.008}[kind]
    lip.segments = 3
    lip.limit_method = "ANGLE"
    lip.angle_limit = math.radians(48)
    lip.harden_normals = True


def dimples(counts, films, mat, mesh):
    if "tentv" not in films:
        return
    item = mesh(
        "Tented via relief", films["tentv"].tolist(), films["tentf"].tolist(), mat["resinpit"]
    )
    item.data.shade_smooth()
    item["covered_vias"] = counts["covered"]
    item["partial_vias"] = counts["partial"]


def barrels(holes, depth, mat, mesh, *, through_vias=False):
    """Lining inside the plated holes indicated by both drills and copper."""
    vv, ff = [], []
    n = 48
    for x, y, d in holes:
        start = len(vv)
        for z in (-depth, -0.013 if through_vias else 0.017):
            for i in range(n):
                angle = i * math.tau / n
                r = d * 0.5 - 0.003
                vv.append((-x + r * math.cos(angle), y + r * math.sin(angle), z))
        for i in range(n):
            a, b = start + i, start + (i + 1) % n
            ff.append([a, a + n, b + n, b])
    if vv:
        item = mesh(
            "Via drill walls" if through_vias else "Plated through walls", vv, ff, mat["barrel"]
        )
        item.data.shade_smooth()
        item["plated_count"] = len(holes)


def plaque(name, xy, z, wh, angle, radius, height, material, mesh):
    """Small closed metal or ink layer clipped to the measured flat top."""
    w, h = wh[0] / 2, wh[1] / 2
    r = min(radius, w * 0.98, h * 0.98)
    ring = []
    for k, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for i in range(7):
            a = (k + i / 6) * math.pi / 2
            ring.append((sx * (w - r) + r * math.cos(a), sy * (h - r) + r * math.sin(a)))
    n = len(ring)
    verts = [(x, y, dz) for dz in (0.0, height) for x, y in ring]
    faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    faces += [list(reversed(range(n))), list(range(n, 2 * n))]
    ob = mesh(name, verts, faces, material)
    ob.location = (*xy, z)
    ob.rotation_euler[2] = angle
    if height > 0.006:
        soften(ob, "brushed", (2 * w, 2 * h, height), True)
        bevel = ob.modifiers.get("Edge highlights")
        if bevel is not None:
            bevel.width = min(height * 0.41, r * 0.4)
    return ob


def local_point(origin, ang, x, y):
    c, s = math.cos(ang), math.sin(ang)
    return origin[0] + x * c - y * s, origin[1] + x * s + y * c


def finish_tops(details, info, mat, mesh, report):
    labels = info.get("marks", {})
    styles = info.get("print_style", {})
    faces = details["faces"]
    for ref, face in faces.items():
        wh = np.asarray(face["wh"])
        xy, angle = face["xy"], face["angle"]
        z = face["z"] + details["lifts"].get(ref, 0.0)
        crystal = re.fullmatch(r"Y\d+", ref.upper()) is not None
        if crystal and info["reflow"].get("profiles", {}).get(ref, {}).get("family") == "crystal":
            z = info["reflow"]["profiles"][ref]["lid_z_mm"]
            report.setdefault("metal_lids", []).append(ref)
        elif (
            crystal
            and face["coverage"] > 0.89
            and details["roles"][face["key"]] in ("brushed", "nickel")
        ):
            # One native solid can contain a lid, pads and contacts of the
            # same STEP colour. Add the seam on the measured lid only.
            rim = np.maximum(wh, np.minimum(wh + 0.092, face.get("support_wh", wh)))
            radius = min(0.15, rim[1] * 0.155)
            plaque(ref + " lid seam", xy, z - 0.033, rim, angle, radius, 0.044, mat["seal"], mesh)
            plaque(
                ref + " metal lid",
                xy,
                z + 0.006,
                rim * 0.922,
                angle,
                radius * 0.85,
                0.030,
                mat["brushed"],
                mesh,
            )
            z += 0.037
            report.setdefault("metal_lids", []).append(ref)
        if ref not in labels:
            continue
        spec = styles.get(ref, {})
        item = info.get("finish_items", {}).get(ref, {})
        category = item.get("family")
        profile = info["reflow"].get("profiles", {}).get(ref, {})
        if profile.get("family") == "thick-film":
            # The fitted ink strip sits on the optical resistor, not its STEP donor.
            strip = next(
                (
                    np.asarray(v)
                    for n, role, v, *_ in details.get("bodies", [])
                    if n.split(".", 1)[0] == ref and role == "resblack"
                ),
                None,
            )
            if strip is None:
                continue
            z = float(strip[:, 2].max())
            xy = (strip[:, :2].min(0) + strip[:, :2].max(0)) / 2
            wh = np.minimum(wh, profile["dimensions_mm"][:2])
        elif "top_z_mm" in profile:
            z = profile["top_z_mm"]
        elif face.get("legend_fill") and category == "chip" and not profile:
            tris = np.asarray(face["legend_fill"], dtype=float)
            coords = tris.reshape(-1, 2)
            verts, ids = np.unique(coords, axis=0, return_inverse=True)
            ix = ids.reshape((-1, 3))
            # Keep all triangle normals pointing outwards.
            x, y = (tris[:, 1] - tris[:, 0]).T
            u, v = (tris[:, 2] - tris[:, 0]).T
            invert = x * v < y * u
            ix[invert] = ix[invert, ::-1]
            mesh(
                ref + " legend fill",
                np.column_stack((verts, np.full(len(verts), z + 0.001))).tolist(),
                ix.tolist(),
                mat["epoxy"],
            )
            report.setdefault("covered_generic_legend", []).append(ref)
            z += 0.001
        elif (
            "SOT" in info["refs"][ref]["package"].upper()
            and face["coverage"] > 0.92
            and item.get("basis") in (None, "parts-file")
        ):
            plaque(
                ref + " overprint",
                xy,
                z + 0.0016,
                wh * 0.972,
                angle,
                wh[1] * 0.065,
                0.001,
                mat["epoxy"],
                mesh,
            )
            report.setdefault("covered_generic_legend", []).append(ref)
            z += 0.003
        if item.get("basis") not in (None, "parts-file") and category in (
            "chip",
            "resistor",
            "inductor",
        ):
            if min(wh) < 0.32 or face["coverage"] < 0.75:
                continue
            if category == "resistor" and min(wh) < 0.57:
                continue
        rot = math.radians(spec["angle"]) if "angle" in spec else angle
        txt = labels[ref]
        rows = txt.split("\n")
        longest = max(max(len(t) for t in rows), spec.get("reserved_columns", 0))
        row_count = max(len(rows), spec.get("reserved_rows", 0))
        c, s = abs(math.cos(rot - angle)), abs(math.sin(rot - angle))
        hx, hy = (0.72 * longest, 1.05 * row_count + 0.30 * bool(spec.get("bar")))
        size = min(
            spec.get("size", 0.50), wh[0] * 0.85 / (hx * c + hy * s), wh[1] * 0.9 / (hx * s + hy * c)
        )
        block = spec.get("block_mm")
        for i, line in enumerate(rows):
            curve = bpy.data.curves.new(ref + " mark", "FONT")
            curve.body = line
            curve.align_x = "LEFT" if block else "CENTER"
            curve.align_y = "CENTER"
            curve.space_character = 1.13
            curve.size = size * (0.95 if i else 1.0)
            if block:
                curve.offset = -0.008 * size
            ob = bpy.data.objects.new(ref + " package marking", curve)
            ob["package_ref"] = ref
            ob["mark_basis"] = item.get("basis", "parts-file")
            if i and "secondary_basis" in item:
                ob["mark_basis"] = item["secondary_basis"]
            bpy.context.scene.collection.objects.link(ob)
            if block:
                x, top, pitch = block
                y = top - i * pitch
            else:
                y = ((row_count - 1) / 2 - i) * size * 0.882 - (
                    0.062 * size if spec.get("bar") else 0
                )
                x = 0.025 * size if spec.get("bar") else 0
                x -= 0.34 * size * max(0, spec.get("reserved_columns", 0) - len(line))
            ob.location = (
                *local_point(xy, rot, x, y),
                z + 0.002,
            )
            ob.rotation_euler[2] = rot
            ob.scale.x = spec.get("aspect", 1.0)
            curve.materials.append(
                mat.get("printWhite", mat["muted"])
                if category == "resistor"
                else mat["printDark"]
                if category == "inductor" and item.get("tone") != "graphite"
                else mat["printWhite"]
                if category == "inductor"
                else mat["laserMetal"]
                if crystal
                else mat["laserTrace" if i else "laserCode"]
                if block
                else mat["submark" if i else "mark" if spec.get("bar") else "muted"]
            )
        if spec.get("bar"):
            y = (0.441 * row_count + 0.366) * size
            plaque(
                ref + " print bar",
                local_point(xy, rot, 0, y),
                z + 0.002,
                (min(hx, 2.5) * size, 0.092 * size),
                rot,
                0.003,
                0.001,
                mat["mark"],
                mesh,
            )
        # A corner is printed only if provided by the user. No pin guessing.
        corner = spec.get("index", "none")
        if corner != "none" and "mould_index" not in profile:
            mould = profile.get("family") == "gullwing"
            rad = min(0.132, min(wh) * (0.088 if mould else 0.054))
            dot = local_point(
                xy,
                angle,
                wh[0] * (0.379 if mould else 0.37) * (1 if corner[1] == "E" else -1),
                wh[1] * (0.32 if mould else 0.37) * (1 if corner[0] == "N" else -1),
            )
            plaque(
                ref + " index",
                dot,
                z + 0.002,
                (rad * 2, rad * 2),
                angle,
                rad,
                0.002,
                mat["dot"] if mould else marker_finish(mat, rad),
                mesh,
            )
        report["marks"][ref] = txt
        report.setdefault("mark_surfaces", {})[ref] = {
            "key": face["key"],
            "center_mm": list(xy),
            "wh_mm": wh.tolist(),
            "face_angle_deg": round(math.degrees(angle), 5),
            "text_z_mm": float(z + 0.002),
            "angle_deg": round(math.degrees(rot), 4),
            "font_mm": round(float(size), 5),
        }
    report["unprinted_marks"] = sorted(labels.keys() - report["marks"].keys())
