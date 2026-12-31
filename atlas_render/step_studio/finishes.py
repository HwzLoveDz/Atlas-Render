"""Component-scale Blender finishes inferred from an assembly, not a particular board."""

import re
from collections import Counter
import numpy as np


def materials(mat, shaders):
    sha = shaders.sha
    mat.update(
        shell=sha(
            "Type C | satin stainless", "d4d5d5", 0.245, 0.955, 9, 54, 0.0011, 0.092, 0.02, 0.24
        ),
        terminal=sha("Solder tails | tinned", "babbbb", 0.286, 0.91, 8, 44, 0.0013, 0.11),
        spring=sha("Mating face | plated", "c6a56b", 0.238, 0.93, 7, 47, 0.001, 0.121),
        ferrite=sha("Shielded inductor | graphite", "454449", 0.551, 0.12, 10, 67, 0.006, 0.19),
        composite=sha("Moulded inductor | powder", "abaeaa", 0.58, 0.085, 8, 45, 0.011, 0.22),
        blackSteel=sha("Switch | blackened steel", "38373a", 0.32, 0.64, 8, 50, 0.001, 0.15),
        switchCap=sha("Tactile plunger | charcoal", "414146", 0.54, 0.01, 11, 39, 0.005, 0.12),
        switchFrame=sha("Tactile frame | nickel silver", "cac4b8", 0.295, 0.89, 7, 41, 0.0012, 0.15),
        switchIvory=sha(
            "Tactile plunger | milky polymer", "e6ded0", 0.33, 0.015, 10, 34, 0.002, 0.1, 0.09
        ),
        ledBase=sha("LED | white ceramic", "f4f2e9", 0.435, 0.015, 7, 36, 0.001, 0.12),
        ledDie=sha("LED | die, off", "84807a", 0.34, 0.55, 6, 39, 0.001, 0.11),
        ledIndex=sha("LED | native polarity stripe", "228b62", 0.386, 0.013, 6, 38, 0.001, 0.118),
        ledLens=sha("LED | clear epoxy, off", "f7f7f2", 0.125, 0, 8, 57, 0.0004, 0.035, 0.28),
        printDark=sha("Package | dark ink", "27272a", 0.56, 0.02),
        printWhite=sha("Package | white ink", "e4dfd1", 0.55, 0.018),
        laserCode=sha("Laser | etched code", "76756b", 0.64, 0.01, 16, 53, 0.0016, 0.14, var=0.37),
        laserTrace=sha("Laser | etched line", "67675f", 0.65, 0.01, 17, 49, 0.0015, 0.14, var=0.33),
        carrierDark=sha("Module | black solder mask", "1c1d22", 0.38, 0.04, 5, 33, 0.0014, 0.1, 0.17),
        carrierBlue=sha("Module | blue solder mask", "15336c", 0.38, 0.04, 5, 33, 0.0014, 0.1, 0.17),
        housingGreen=sha(
            "Terminal block | green PA", "358c62", 0.34, 0.01, 8, 45, 0.0015, 0.13, 0.085
        ),
        switchBase=sha("Switch | warm polymer", "c9bc9d", 0.43, 0.02, 9, 48, 0.0013, 0.12),
        mouldIndex=sha("Pin 1 | matte mould recess", "343539", 0.64, 0.018),
        amber=sha("Connector | yellow nylon", "eba61e", 0.372, 0.0, 6, 35, 0.0016, 0.145),
    )
    for name, trans in (("ledLens", 0.953), ("switchIvory", 0.16)):
        bsdf = mat[name].node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Transmission Weight"].default_value = trans
        bsdf.inputs["IOR"].default_value = 1.52
        bsdf.inputs["Emission Strength"].default_value = 0.0


def classify(p, spec, role, siblings, face):
    family = spec.get("family")
    original = p.get("source_names", [])
    name = p["names"][1]
    leaf = original[-1].lower() if original else ""
    col = p["rgb"] or [0, 0, 0]
    high, low = -p["lo"][2], -p["hi"][2]
    dims = np.asarray(p["hi"]) - p["lo"]
    w, d = sorted(dims[:2])
    red, green, blue = col
    if original and low <= 0.075 and min(col) > 0.46 and max(col) - min(col) < 0.13:
        if re.search(r"[_~](?:R|C)_\d{4}", name, re.I):
            return "nickel"
    if (
        family == "chip"
        and high - low < 0.015
        and low > 0.27
        and w > 0.08
        and 0.95 < w / d < 1.05
        and min(col) > 0.80
        and "BGA" in name.upper()
    ):
        return "mouldIndex"
    if (
        re.search("KF[0-9]+|TERMINALBLOCK|TERMINAL.BLOCK", name, re.I)
        and green > blue * 1.38
        and green > red * 1.6
    ):
        return "housingGreen"
    if original:
        # A header or module can contain a PCB, pins, and yet another socket.
        if leaf == "substrate" and family == "led":
            return "ledBase"
        if leaf in ("pins", "contact", "contacts", "lead", "leads"):
            return "terminal"
        if leaf in ("pcb", "substrate", "board"):
            return (
                "carrierBlue"
                if blue > red + 0.08
                else "carrierDark"
                if max(col) < 0.08
                else "maskdeep"
            )
        if re.fullmatch(r"usb[-_ ]?c", leaf):
            return "shell"
        if leaf == "housing" and red > 0.52 and green > 0.26 and blue < 0.2:
            return "amber"
        if re.search(r"JST[_\- ]|PINHEADER", name, re.I):
            if max(col) < 0.12:
                return "lcp"
            return "nylon" if min(col) > 0.57 else "terminal"
        if re.search(r"R_\d{4}", name) and min(col) > 0.56 and max(col) > 0.74:
            return "alumina"
        if family == "chip" and min(col) > 0.48 and low <= 0.18:
            return "leadplate"
    if family == "usb-c":
        if max(col) < 0.12 and p["rgb"] and len(siblings) > 1:
            return "lcp"
        if red > 0.55 and red > blue * 2 and green > blue * 1.3:
            return "spring"
        return "shell"
    if family == "button":
        if (
            w > 0.85
            and dims[2] > 0.18
            and high >= max(-o["lo"][2] for o in siblings) - 0.05
            and len(siblings) > 1
        ):
            if spec.get("tone") == "graphite":
                return "switchCap"
            if spec.get("actuator") == "ivory" or (min(col) > 0.8 and low > 0.025):
                return "switchIvory"
        if (
            w > 1.25
            and dims[2] > 0.4
            and 0.04 < low < 0.2
            and red > blue + 0.12
            and green > blue + 0.065
        ):
            return "switchBase"
        if dims[2] < 0.05 and low > 0.22:
            return "switchCap" if max(col) < 0.09 else "switchFrame"
        if max(col) < 0.13 and p["rgb"]:
            return (
                "switchCap"
                if w > 0.85 and high >= max(-o["lo"][2] for o in siblings) - 0.05
                else "lcp"
            )
        if low > 0.15 and (min(col) > 0.76 or (red > 0.45 and blue < 0.24)):
            return "switchIvory" if min(col) > 0.76 else "spring"
        return "switchFrame" if low > 0.2 or dims[2] > 0.35 else "terminal"
    if family == "slide":
        return "lcp" if max(col) < 0.1 and p["rgb"] else "terminal"
    if family == "inductor":
        if dims[2] < 0.1 and low <= 0.13:
            return "terminal"
        if min(col) > 0.55 and low <= 0.14 and w < 1.5:
            return "terminal"
        if not p["rgb"] and min(dims) < 0.5 and low < 0.15:
            return "terminal"
        dark = spec.get("tone") == "graphite" or (
            spec.get("tone") != "silver" and (max(col) < 0.22 if p["rgb"] else w < 3.8)
        )
        return "ferrite" if dark else "composite"
    if family == "led" and high <= 2.8 and d < 6:
        if green > max(blue, red) * 1.8 and green > 0.30:
            return "ledIndex"
        if red > 0.36 and green > 0.18 and blue < 0.35:
            return "spring" if low > 0.12 else "terminal"
        if (
            (face or {}).get("key") == p["key"]
            and high > 0.24
            and (low > 0.1 or len(siblings) == 1 or min(col) > 0.71)
        ):
            return "ledLens"
        if low < 0.08 and min(col) > 0.38 and max(col) < 0.75:
            return "terminal"
        if low > 0.09 and max(col) < 0.32:
            # A cast-in library logo beneath the seat is not a visible LED die.
            lens_z = max(-q["lo"][2] for q in siblings)
            return "ledDie" if high > lens_z * 0.43 and w / d > 0.51 else "ledBase"
        return "ledBase"
    if family == "resistor" and original and face and p["key"] != face["key"]:
        if min(col) > 0.86 and high < face["z"] - 0.01:
            return "alumina"
        if (
            p["rgb"] is None
            and abs(low) < 0.03
            and abs(high - face["z"]) < 0.025
            and d > 1.15 * max(face["wh"])
            and w > 0.7 * min(face["wh"])
        ):
            # Uncoloured paired end caps in a multi-solid chip model.
            return "nickel"
    if family == "resistor" and p.get("rgb") and low <= 0.04 and min(col) > 0.85:
        return "alumina"
    return role


def _assign(ob, mat, roles, ids):
    for name in roles[1:]:
        ob.data.materials.append(mat[name])
    ob.data.polygons.foreach_set("material_index", ids.astype(np.int32))
    ob.data.update()


def split_socket(ob, vs, mat, metal_groups):
    """Uncoloured STEP can encode an entire receptacle in one mesh. Assign by island."""
    triangles = np.asarray([p.vertices[:] for p in ob.data.polygons], dtype=int)
    if not len(triangles):
        return {}
    ids = np.zeros(len(triangles), dtype=int)
    counts = Counter()
    islands = list(metal_groups(vs, triangles))

    def terminal(w, d, lo, hi):
        return w <= 0.55 and d > 0.29 and hi - lo < 2.5 and lo < 0.23

    pitches = Counter(round(w, 2) for _, w, d, lo, hi in islands if terminal(w, d, lo, hi))
    common = pitches.most_common(1)
    for indices, w, d, lo, hi in islands:
        if terminal(w, d, lo, hi):
            ids[indices] = 1
            if hi > 0.72 and d > 1.45:
                z = vs[triangles[indices], 2].mean(axis=1)
                ids[indices[z > max(0.48, 0.6 * hi)]] = 3
            anchor = (
                common and common[0][1] >= 6 and w > 1.25 * common[0][0] and pitches[round(w, 2)] <= 4
            )
            counts["anchors" if anchor else "tails"] += 1
        elif len(islands) > 1 and (w > 1 or d > 3) and lo > 0.1 and hi < 3.1 and hi - lo > 0.19:
            ids[indices] = 2
            counts["insulators"] += 1
        else:
            counts["shells"] += 1
    _assign(ob, mat, ["shell", "terminal", "lcp", "spring"], ids)
    return dict(counts)


def switch_surfaces(verts, triangles, spec):
    """Separate a single-colour tactile switch by its protrusions, never by board position.

    Returns material IDs for the housing, leads, plunger and retaining plate.
    Only use an identified side actuator on a face with a clear overhang.
    """
    lo = verts.min(0)
    size = np.ptp(verts, axis=0)
    if min(size[:2]) < 1.3 or size[2] < 0.6 or not len(triangles):
        return
    norm = (verts - lo) / size
    faces = norm[triangles]
    midpoint = faces.mean(axis=1)
    upper = faces[:, :, 2].max(axis=1)
    width = np.max(abs(midpoint[:, :2] - 0.5), axis=1)
    ids = np.zeros(len(triangles), dtype=np.int32)
    if spec.get("plunger") == "side":
        # The plunger projects sideways beyond the tall section of the case.
        cover = norm[norm[:, 2] > 0.94, :2]
        if len(cover) < 3:
            return
        gaps = np.r_[cover.min(0), 1 - cover.max(0)]
        order = np.argsort(gaps)
        if gaps[order[-1]] < 0.18 or gaps[order[-1]] - gaps[order[-2]] < 0.10:
            return
        side = int(order[-1])
        cap = np.mean(faces[:, :, side % 2], axis=1)
        ids[(cap if side < 2 else 1 - cap) < gaps[side] - 0.015] = 2
        ids[(upper < 0.45) & (width > 0.37)] = 1
    else:
        # Flat top, metal tabs at the PCB, and a central raised plunger.
        plateau = norm[norm[:, 2] > 0.90, :2]
        if len(plateau) < 3 or np.max(abs(plateau - 0.5)) > 0.34:
            return
        rim = norm[np.max(abs(norm[:, :2] - 0.5), axis=1) > 0.355, 2]
        if not len(rim) or not 0.27 < rim.max() < 0.90:
            return
        edge = rim.max()
        ids[(midpoint[:, 2] > 0.82 * edge) & (midpoint[:, 2] <= edge + 0.006)] = 3
        ids[(upper > edge + 0.006) & (width < 0.35)] = 2
        ids[(upper < 0.40 * edge) & (width > 0.38)] = 1
    if not np.any(ids == 2) or not np.any(ids == 0):
        return
    return ids


def stamp_vertices(verts, triangles, face):
    """Return only detached shallow relief completely inside a verified legend patch."""
    patches = face.get("legend_fill")
    if not patches or len(patches) > 512:
        return []
    dz = verts[:, 2] - face["z"]
    selected = dz > 0.0002
    if not selected.any() or dz.max() > 0.025:
        return []
    # Text, the pin-1 mark and electrical leads can share a single mesh.
    # Do not cut any connected group if it extends into the package or a lead.
    for _ in range(16):
        hit = selected[triangles]
        boundary = hit.any(axis=1) & ~hit.all(axis=1)
        if not boundary.any():
            break
        selected[triangles[boundary]] = True
        if np.any(dz[selected] < -0.02):
            return []
    else:
        return []
    points = verts[selected, :2].astype(float)
    if len(points) > 20000:
        return []
    inside = np.zeros(len(points), dtype=bool)
    for a, b, c in np.asarray(patches):
        edges = np.array([b - a, c - a])
        if abs(np.linalg.det(edges)) < 1e-12:
            continue
        u, v = ((points - a) @ np.linalg.inv(edges)).T
        inside |= (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1.000001)
        if inside.all():
            return np.flatnonzero(selected).tolist()
    return []


def apply(ob, verts, p, ref, role, mat, info, report, surface, plans):
    spec = plans["items"].get(ref, {})
    family = spec.get("family")
    entry = report.setdefault("component_finishes", {}).setdefault(ref, {"roles": []})
    if role not in entry["roles"]:
        entry["roles"].append(role)
    if family == "usb-c" and role == "shell":
        split = split_socket(ob, verts, mat, surface.metal_groups)
        for key, count in split.items():
            entry[key] = entry.get(key, 0) + count
    if (
        family == "button"
        and role == "switchFrame"
        and not p["rgb"]
        and (spec.get("tone") or spec.get("plunger") or spec.get("actuator"))
    ):
        triangles = np.asarray([q.vertices[:] for q in ob.data.polygons], dtype=int)
        ids = switch_surfaces(verts, triangles, spec)
        if ids is not None:
            housing = "switchIvory" if spec.get("housing") == "ivory" else "lcp"
            cap = "switchIvory" if spec.get("actuator") == "ivory" else "switchCap"
            frame = "blackSteel" if spec.get("frame") == "dark" else "switchFrame"
            _assign(ob, mat, [role, housing, "terminal", cap, frame], ids + 1)
            entry["switch_surfaces"] = {
                r: int(np.sum(ids == i))
                for i, r in enumerate(["case", "contacts", "cap", "frame"])
                if np.any(ids == i)
            }
    if family == "button" and role in ("switchFrame", "terminal") and p["rgb"]:
        triangles = np.array([face.vertices[:] for face in ob.data.polygons], dtype=int)
        if not len(triangles):
            return
        ids = np.zeros(len(triangles), dtype=int)
        for indices, w, d, lo, hi in surface.metal_groups(verts, triangles):
            if hi <= 0.36 or (w < 0.73 and lo < 0.2):
                ids[indices] = 1
            elif lo > 0.06 and min(p["rgb"]) < 0.585 and max(p["rgb"]) - min(p["rgb"]) > 0.085:
                ids[indices] = 2
        _assign(ob, mat, [role, "terminal", "lcp"], ids)
    # Neutralise raised library placeholders, leaving native leads and pin-1 mould marks alone.
    face = info.get(ref)
    if (
        ref in plans["marks"]
        and face
        and role
        in (
            "leadplate",
            "stamped",
            "nickel",
            "alumina",
            "package_print",
            "passive_print",
            "step_print",
        )
        and family in ("resistor", "chip")
        and p["key"] != face["key"]
    ):
        z = face["z"]
        if verts[:, 2].max() < z - 0.017:
            return
        triangles = np.asarray([q.vertices[:] for q in ob.data.polygons], dtype=int)
        if not len(triangles):
            return
        if family == "chip" and (indices := stamp_vertices(verts, triangles, face)):
            group = ob.vertex_groups.new(name="STEP | raised lettering")
            group.add(indices, 1.0, "REPLACE")
            modifier = ob.modifiers.new("Hide raised lettering", "MASK")
            modifier.vertex_group = group.name
            modifier.invert_vertex_group = True
            entry.setdefault("masked_relief", {})[p["key"]] = len(indices)
        xy = verts[triangles, :2].mean(axis=1) - face["xy"]
        a = face["angle"]
        x, y = np.abs(xy @ np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])).T
        w, h = face["wh"]
        mask = (verts[triangles, 2].min(axis=1) > z - 0.045) & (x < 0.5 * w) & (y < 0.5 * h)
        if mask.any():
            _assign(
                ob, mat, [role, "resblack" if family == "resistor" else "epoxy"], mask.astype(int)
            )
            entry["neutralized_faces"] = int(mask.sum()) + entry.get("neutralized_faces", 0)


def led_interiors(details, desc, plan, mat, mesh, report, surface):
    for ref, entry in report.get("component_finishes", {}).items():
        if "ledLens" not in entry["roles"]:
            continue
        face = details.get("faces", {}).get(ref)
        if not face:
            continue
        part = next(p for p in desc["parts"] if p["key"] == face["key"])
        xy, a = face["xy"], face["angle"]
        wh = np.asarray(face["wh"])
        z = face["z"] + details.get("lifts", {}).get(ref, 0)
        depth = -part["lo"][2] + part["hi"][2]
        if min(wh) < 0.25 or depth < 0.12:
            continue
        # No left/right convention. A green mark is shown only at its native STEP location.
        entry["native_index"] = "ledIndex" in entry["roles"]
        entry["emission"] = 0
        if "ledBase" in entry["roles"] and "ledDie" in entry["roles"]:
            continue
        if "ledBase" in entry["roles"] and -part["hi"][2] > 0.1:
            seat = z - depth + 0.012
        else:
            seat = z - depth * 0.53
            surface.plaque(
                ref + " LED substrate",
                xy,
                seat - depth * 0.38,
                wh * 0.97,
                a,
                0.025,
                depth * 0.38,
                mat["ledBase"],
                mesh,
            )
        if "ledDie" not in entry["roles"]:
            entry["interior"] = "illustrative"
            if plan["items"].get(ref, {}).get("rgb") and min(wh) > 1.25:
                # A translucent optical proxy entirely inside the measured resin.
                # No inferred side marking or net assignment.
                span = min(wh)
                for ox in (-0.205, 0, 0.205):
                    pos = surface.local_point(xy, a, ox * span, -0.16 * span)
                    surface.plaque(
                        ref + " LED chip",
                        pos,
                        seat + 0.003,
                        span * np.array([0.117, 0.106]),
                        a,
                        0.012,
                        0.018,
                        mat["ledDie"],
                        mesh,
                    )
                    pos = surface.local_point(xy, a, ox * span, 0.032 * span)
                    surface.plaque(
                        ref + " LED contact",
                        pos,
                        seat + 0.002,
                        span * np.array([0.034, 0.293]),
                        a,
                        0.007,
                        0.010,
                        mat["spring"],
                        mesh,
                    )
                pos = surface.local_point(xy, a, 0, 0.193 * span)
                surface.plaque(
                    ref + " LED control",
                    pos,
                    seat + 0.003,
                    span * np.array([0.47, 0.176]),
                    a,
                    0.014,
                    0.024,
                    mat["ledDie"],
                    mesh,
                )
                for ox in (-0.17, -0.057, 0.057, 0.17):
                    pos = surface.local_point(xy, a, ox * span, 0.19 * span)
                    surface.plaque(
                        ref + " LED bond",
                        pos,
                        seat + 0.027,
                        span * np.array([0.052, 0.053]),
                        a,
                        0.008,
                        0.003,
                        mat["spring"],
                        mesh,
                    )
                continue
            size = min(wh) * 0.19
            surface.plaque(
                ref + " LED die", xy, seat + 0.001, (size, size), a, 0.009, 0.017, mat["ledDie"], mesh
            )
            for sign in (-1, 1):
                anchor = surface.local_point(xy, a, sign * wh[0] * 0.218, 0)
                surface.plaque(
                    ref + " LED bond",
                    anchor,
                    seat + 0.001,
                    wh * [0.14, 0.44],
                    a,
                    0.02,
                    0.009,
                    mat["spring"],
                    mesh,
                )
