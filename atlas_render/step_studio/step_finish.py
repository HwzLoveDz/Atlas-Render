"""Material roles and fallback solder for a STEP-only assembly."""

import json
import sys
import re
from pathlib import Path
import numpy as np
from shapely import Polygon, union_all


def matte(p):
    ref = p["names"][1].split("~")[0].upper()
    color = p["rgb"]
    code = "".join("%02x" % round(q * 255) for q in (color or []))
    a = np.array(p["hi"]) - p["lo"]
    large = max(a)
    if ref == "BOARD":
        return "laminate"  # Board face finish is geometric, independent of STEP colour.
    if p.get("source_names") and abs(p["hi"][2] + p.get("seat_mm", 0)) < 0.024:
        if color and 0.44 < min(color) and max(color) < 0.93 and max(color) - min(color) < 0.13:
            return "nickel" if re.fullmatch(r"[RCF]\d+", ref) else "stamped"
        if (
            color
            and color[0] > 0.54
            and color[1] > 0.34
            and color[2] < 0.32
            and "LED" in p["names"][1].upper()
        ):
            return "electrode"
        if color is None and (
            ref.startswith("L")
            and a[2] < 0.12
            or ref.startswith("Q")
            and "TO-252" in p["names"][1].upper()
        ):
            return "stamped"
    if ref.startswith("@") and p.get("source_names") and color:
        # An anonymous assembly can still carry valid STEP colours. Do not
        # replace them with a generic epoxy body or assign a made-up identity.
        return "stepRGB"
    if re.match("J|CN", ref):
        if min(a) <= 0.011 and -p["hi"][2] > 0.045 and max(a) > 0.1:
            # Flat library print on a connector housing, not an extra moulding.
            return "housing_print"
        if code == "ffffff":
            return "nylon"
        if code == "ffff00":
            return "contact"
        if code in ["000000", "0d0d0d"]:
            return "lcp"
        return "stamped"
    if re.fullmatch(r"[CR]\d+", ref):
        if code in ("b3b3b3", "c8c8c8") or (
            color
            and 0.44 <= min(color) <= 0.92
            and max(color) - min(color) < 0.05
            and abs(p["hi"][2]) < 0.05
        ):
            return "nickel"
        if code in ("ffffff", "000000") and p["hi"][2] < -0.001:
            return "passive_print"
        if code == "ffffff":
            return "alumina"
        if ref.startswith("C"):
            # Identical parts keep the same material after re-annotation.
            return "ceramic2"
        return "resblack"
    if ref.startswith("Q") and color is None:
        return "leadplate" if large < 0.95 else "epoxy"
    neutral = bool(color and min(color) >= 0.36 and max(color) - min(color) < 0.085)
    at_board = abs(p["hi"][2] + p.get("seat_mm", 0)) <= 0.075001
    if (
        neutral
        and max(color) < 0.96
        and re.match(r"(?:SW|KEY|BTN|S|LED)\d", ref)
        and p["hi"][2] >= -0.075001
        and p["lo"][2] < 0.025
    ):
        return "stamped"
    if ref.startswith(("D", "Q")):
        if code == "ffffff" and a[2] < 0.01:
            return "package_print"
        return "stamped" if neutral and at_board else "epoxy"
    if ref.startswith("Y"):
        if code == "ffffff" and p["hi"][2] < -0.02:
            return "package_print"
        if color and max(color) < 0.35:
            return "crystal"
        if p["hi"][2] >= -0.03:
            return "nickel"
        return "brushed"
    if ref.startswith("U"):
        if code == "00ff00":
            return "interposer"
        if code == "ffff00":
            return "contact"
        if "SIL" in p["names"][1] and code == "868686":
            return "magcore"
        if "SIL" in p["names"][1] and code == "ffffff":
            return "electrode"
        if code in ("a61702", "f4f4f4", "ffffff", "868686") or (neutral and at_board):
            return "leadplate"
        return "epoxy"
    if neutral and at_board and ref.startswith(("L", "F", "FB", "X", "SW")):
        return "stamped"
    return "alumina" if color and min(color) > 0.6 else "epoxy"


def fillet(rect):
    # Low meniscus around the physical lead. This is not pad artwork.
    a, b, c, d = np.asarray(rect.exterior.coords)[:4]
    center = (a + c) * 0.5
    u = b - a
    v = d - a
    w = np.linalg.norm(u)
    h = np.linalg.norm(v)
    if min(w, h) < 0.10 or max(w, h) > 2.8:
        return
    u /= w
    v /= h
    if np.linalg.det(np.stack([u, v])) < 0:
        v *= -1
    amount = min(0.095, 0.23 * min(w, h))
    rings = []
    faces = []
    for offset, z in (
        (0.94, 0.002),
        (1, 0.013),
        (0.7, 0.025),
        (0.32, 0.040),
        (0.06, 0.068),
        (-0.04, 0.09),
    ):
        r = min(0.08, min(w, h) * 0.20)
        ring = []
        for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            for angle in np.linspace(i * np.pi / 2, (i + 1) * np.pi / 2, 5):
                q = (
                    center
                    + u * (sx * (w * 0.5 + offset * amount - r) + r * np.cos(angle))
                    + v * (sy * (h * 0.5 + offset * amount - r) + r * np.sin(angle))
                )
                ring.append([-float(q[0]), float(q[1]), float(z)])
        rings.extend(ring)
    for k in range(5):
        for a in range(20):
            i = k * 20 + a
            j = k * 20 + (a + 1) % 20
            faces.append([i, i + 20, j + 20, j])
    return (rings, faces)


def legend_fill(triangles, hull, face=None):
    """Find a row of recessed CAD text on a flat mould without filling its index dot."""
    from shapely import get_parts, polygons, constrained_delaunay_triangles

    if len(triangles) < 24 or len(triangles) > 20000:
        return []
    flat = union_all(polygons(triangles), grid_size=0.0002)
    if flat.is_empty:
        return []
    skin = max(get_parts(flat), key=lambda p: p.area)
    if skin.geom_type != "Polygon" or skin.area < 0.75 * hull.area:
        return []
    # Ignore sliver gaps in tessellated planes. A single dimple, or a pair of
    # mould holes, must never be mistaken for a library package legend.
    # A seam can connect a recess to the edge of one mesh island. Use the voids
    # of the entire plane, keeping its outer edges and mould chamfers intact.
    holes = [
        p
        for p in get_parts(flat.convex_hull.difference(flat))
        if 0.001 < p.area < 0.09 * hull.area and p.distance(hull.boundary) > 0.003
    ]
    if face is not None:
        face["recesses"] = [
            list(p.centroid.coords[0])
            for p in holes
            if 0.012 <= p.area <= 0.24 and 4 * np.pi * p.area > 0.92 * p.length**2
        ]
    glyphs = [p for p in holes if 4 * np.pi * p.area < 0.73 * p.length**2]
    if not 3 <= len(glyphs) <= 256:
        return []
    row = union_all(glyphs).convex_hull
    if row.area > 0.40 * hull.area or row.area < 0.025 * hull.area:
        return []
    # Do not bridge distant rows or cover a separate circular index within a row.
    clusters = union_all([p.convex_hull.buffer(0.18, quad_segs=2) for p in glyphs])
    patches = []
    for group in get_parts(clusters):
        members = [p for p in glyphs if group.intersects(p)]
        if len(members) >= 3:
            patches.append(union_all(members).convex_hull.buffer(0.008, quad_segs=2))
    if not patches:
        return []
    fill = union_all(patches).intersection(hull.buffer(-0.003))
    for p in holes:
        if 4 * np.pi * p.area >= 0.92 * p.length**2:
            fill = fill.difference(p.buffer(0.004))
    return [list(t.exterior.coords)[:3] for t in get_parts(constrained_delaunay_triangles(fill))]


def top_faces(parts, arrays, refs, physical=()):
    """Find the largest flat printable surface, in the viewed face coordinates."""
    surfaces = {}
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if ref not in refs or p["lo"][2] >= -0.075:
            continue
        k = p["key"]
        v = arrays[k + "v"].astype(float) * [-1, 1, -1]
        z = v[:, 2].max()
        face = v[v[:, 2] > z - 0.0002, :2]
        if len(face) < 3:
            continue
        from shapely import MultiPoint

        hull = MultiPoint(face).convex_hull
        if ref in physical:
            triangles = arrays[k + "f"]
            top_verts = v[:, 2] > z - 0.0002
            tri = v[triangles[top_verts[triangles].all(axis=1)], :2]
            edge1, edge2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
            area = 0.5 * np.abs(edge1[:, 0] * edge2[:, 1] - edge1[:, 1] * edge2[:, 0]).sum()
            if area < 0.54 * hull.area or z - v[:, 2].min() < 0.015:
                continue
        if hull.area < 0.05 or hull.area < 0.62 * hull.minimum_rotated_rectangle.area:
            continue
        rect = np.asarray(hull.minimum_rotated_rectangle.exterior.coords)[:4]
        delta = rect[1:] - rect[:-1]
        wh = np.linalg.norm(delta[:2], axis=1)
        if min(wh) < 0.18:
            continue
        j = int(wh.argmax())
        a = float(np.arctan2(delta[j, 1], delta[j, 0]))
        if abs(wh[0] - wh[1]) < 0.001:
            a = (a + np.pi / 4) % (np.pi / 2) - np.pi / 4
        a = (a + np.pi / 2) % np.pi - np.pi / 2
        item = dict(
            key=k,
            xy=rect.mean(0).tolist(),
            wh=sorted(wh.tolist(), reverse=True),
            z=float(z),
            angle=a,
            coverage=hull.area / np.prod(wh),
        )
        # A solid stamp may pass the triangle/height filters. Resolve shallow
        # relief on the same body by footprint, independently of STEP order.
        prev = surfaces.get(ref)
        if prev:
            old, new = np.prod(prev["wh"]), np.prod(wh)
            gap = abs(prev["z"] - z)
            relief = (
                ref in physical
                and re.fullmatch(r"(?:U|IC|Q|D|R)\d+[A-Z]?", ref.upper())
                and gap <= 0.04
                and min(old, new) < 0.25 * max(old, new)
                and np.linalg.norm(np.subtract(prev["xy"], item["xy"]))
                < 0.5 * np.linalg.norm(prev["wh"] if old > new else wh)
            )
            prefer_area = gap <= 0.004 or relief
            if (prefer_area and old >= new) or (not prefer_area and prev["z"] > z):
                continue
        if ref in physical and matte(p) == "epoxy" and area < 0.9995 * hull.area:
            patch = legend_fill(tri, hull, item)
            if patch:
                item["legend_fill"] = patch
        surfaces[ref] = item
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if ref not in surfaces or matte(p) != "crystal":
            continue
        item = surfaces[ref]
        v = arrays[p["key"] + "v"].astype(float) * [-1, 1, -1]
        top = v[:, 2].max()
        if not 0 <= item["z"] - top <= 0.12:
            continue
        a = item["angle"]
        axes = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        edge = (v[v[:, 2] > top - 0.0002, :2] - item["xy"]) @ axes.T
        if len(edge) > 3:
            item["support_wh"] = (2 * np.minimum(edge.max(0), -edge.min(0)) - 0.04).tolist()
    return surfaces


def process(folder):
    desc = json.loads((folder / "raw.json").read_bytes())
    npz = np.load(folder / "raw.npz")
    coats = {}
    joints = []
    reflow = folder / "reflow.json"
    used = []
    detailed = reflow.exists()
    for p in desc["parts"]:
        key = p["key"]
        coats[key] = role = matte(p)
        if detailed:
            continue
        if (
            role not in ("nickel", "stamped", "leadplate", "electrode", "contact")
            or p["lo"][2] > -0.015
            or abs(p["hi"][2]) > 0.012
        ):
            continue
        verts = npz[key + "v"]
        f = npz[key + "f"]
        on_plane = f[np.max(np.abs(verts[:, 2][f]), axis=1) < 0.012]
        polys = [Polygon(t) for t in verts[on_plane, :2] if abs(np.linalg.det(t[1:] - t[0])) > 1e-6]
        if not polys:
            continue
        surface = union_all(polys, grid_size=0.0003)
        for region in getattr(surface, "geoms", [surface]):
            rect = region.minimum_rotated_rectangle
            if region.area < 0.022 or region.area < 0.72 * rect.area:
                continue
            if any(rect.distance(other) < 0.205 for other in used):
                continue
            shape = fillet(rect)
            if shape:
                used.append(rect)
                joints.append([p["names"][1].split("~")[0], *shape])
    detail = json.loads(reflow.read_bytes()) if reflow.exists() else {"joints": joints}
    plan = folder / "appearance.json"
    look = json.loads(plan.read_bytes()) if plan.exists() else {}
    labels = set(look.get("marks", {}))
    # A manual label changes the text, not which face is physically printable.
    physical = set(look.get("items", {})) | labels
    lenses = {r for r, meta in look.get("items", {}).items() if meta["family"] == "led"}
    if detailed:
        if __package__:
            from .reflow import module_feet
        else:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from reflow import module_feet
        info = json.loads((folder / "films.json").read_bytes())
        printable = set(info["marks"]) | {r for r in info["refs"] if re.fullmatch(r"Y\d+", r.upper())}
        detail["faces"] = top_faces(desc["parts"], npz, printable | labels | lenses, physical)
        # Keep the CLI independent of NumPy/Shapely and avoid loading all solder meshes there.
        measured = {
            ref: dict({k: v for k, v in face.items() if k != "legend_fill"}, role=coats[face["key"]])
            for ref, face in detail["faces"].items()
            if ref in physical
        }
        (folder / "mark_faces.json").write_text(json.dumps(measured), "utf8")
        detail["module_bonds"] = list(
            module_feet(
                desc["parts"],
                npz,
                {r: p for r, p in info["refs"].items() if r not in info["reflow"]["profiles"]},
                detail["lifts"],
                matte,
            )
        )
    elif labels or lenses:
        detail["faces"] = top_faces(desc["parts"], npz, labels | lenses, physical)
    joints = detail["joints"]
    (folder / "finish.json").write_text(json.dumps(dict(roles=coats, **detail)), "utf8")
    print("roles", len(coats), "approximate menisci", len(joints), flush=True)


if __name__ == "__main__":
    process(Path(sys.argv[1]))
