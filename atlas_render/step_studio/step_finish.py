"""Experimental single-STEP finish pass. Uses only surfaces from this assembly."""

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
    if re.match("J|CN", ref):
        if code == "ffffff":
            return "nylon"
        if code == "ffff00":
            return "contact"
        if code in ["000000", "0d0d0d"]:
            return "lcp"
        return "stamped"
    if re.match(r"[CR]\d", ref):
        if code == "b3b3b3":
            return "nickel"
        if code == "ffffff":
            return "alumina"
        if ref.startswith("C"):
            return "ceramic" + str(1 + int(ref[1:]) % 4)
        return "resblack"
    if ref.startswith("Q") and color is None:
        return "leadplate" if large < 0.95 else "epoxy"
    if ref.startswith("D"):
        return "stamped" if code in ("b1b1b1", "606060") else "epoxy"
    if ref.startswith("Y"):
        return "crystal" if a[2] > 0.2 else "brushed"
    if ref.startswith("U"):
        if code == "00ff00":
            return "interposer"
        if code == "ffff00":
            return "contact"
        if "SIL" in p["names"][1] and code == "868686":
            return "magcore"
        if "SIL" in p["names"][1] and code == "ffffff":
            return "electrode"
        if code in ("a61702", "f4f4f4", "ffffff", "868686"):
            return "leadplate"
        return "epoxy"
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


def process(folder):
    desc = json.loads((folder / "raw.json").read_bytes())
    npz = np.load(folder / "raw.npz")
    coats = {}
    joints = []
    used = []
    for p in desc["parts"]:
        key = p["key"]
        coats[key] = role = matte(p)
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
    (folder / "finish.json").write_text(json.dumps({"roles": coats, "joints": joints}), "utf8")
    print("roles", len(coats), "approximate menisci", len(joints), flush=True)


if __name__ == "__main__":
    process(Path(sys.argv[1]))
