"""Illustrative fillets on confirmed plated round holes with through pins."""

from collections import Counter

import numpy as np
import shapely as sh

if __package__:
    from .wetting import location
else:
    from wetting import location


def section(triangles, height):
    """Intersect closed STEP shells with a board-parallel plane in native XY."""
    xyz = triangles.astype(float)
    z = -xyz[:, :, 2]
    pick = (z.min(1) <= height) & (z.max(1) > height)
    if not pick.any():
        return []
    xyz, z = xyz[pick], z[pick]
    i, j = np.where((z > height) != (np.roll(z, -1, axis=1) > height))
    k = (j + 1) % 3
    t = ((height - z[i, j]) / (z[i, k] - z[i, j]))[:, None]
    a, b = xyz[i, j, :2], xyz[i, k, :2]
    lines = sh.linestrings((a + t * (b - a)).round(6).reshape(-1, 2, 2))
    return [g.simplify(0.00001) for g in sh.get_parts(sh.polygonize(lines)) if g.area > 0.004]


def _skirt(pin, origin, radius, rise):
    """Use the off-centre pin contour as the mouth, not a concentric hole."""
    lip = pin.buffer(-0.008, join_style="mitre")
    if lip.geom_type != "Polygon" or lip.area < 0.80 * pin.area or lip.interiors:
        return
    # Densify along the *actual* straight or curved edge, including corners.
    p = sh.get_coordinates(sh.orient_polygons(lip.segmentize(0.026)))[:-1]
    c = np.array(lip.centroid.coords[0])
    u = p - c
    u /= np.linalg.norm(u, axis=1)[:, None]
    v = c - origin
    distance = -(u @ v) + np.sqrt((u @ v) ** 2 + radius**2 - v @ v)
    rim = c + u * distance[:, None]
    profile = (
        (0, 0),
        (0.05, 0.06),
        (0.14, 0.115),
        (0.36, 0.175),
        (0.59, 0.24),
        (0.75, 0.32),
        (0.87, 0.44),
        (0.94, 0.57),
        (0.975, 0.73),
        (0.99, 0.89),
        (1, 1),
    )
    vertices = []
    faces = []
    n = len(p)
    for level, (a, h) in enumerate(profile):
        xy = (rim + a * (p - rim)) * [-1, 1]
        vertices.extend(np.c_[xy, np.full(n, 0.021 + h * (rise - 0.021))].tolist())
        if not level:
            continue
        for j in range(n):
            i = (level - 1) * n + j
            k = (level - 1) * n + (j + 1) % n
            faces.extend([[i, i + n, k], [k, i + n, k + n]])
    tri = np.asarray(vertices)[np.asarray(faces), :2]
    if (np.linalg.det(tri[:, 1:] - tri[:, :1]) <= 0).any():
        return
    return vertices, faces


def _ring(pads, centre, r):
    out = []
    for island in sh.get_parts(pads):
        if island.geom_type != "Polygon" or not sh.Polygon(island.exterior).covers(centre):
            continue
        # The whole solder toe must have copper and an open mask. An irregular
        # annulus is limited by its narrowest side, never a neighbouring pad.
        radius = min(centre.distance(island.exterior) - 0.012, 2.3 * r, r + 0.90)
        if radius < r + 0.07:
            continue
        ring = centre.buffer(radius, quad_segs=32) - centre.buffer(r + 0.016, quad_segs=32)
        if island.covers(ring):
            out.append(radius)
    if len(out) == 1:
        return out[0]


def build(parts, arrays, classify, holes, pads, refs, thickness, top, *, lifts=None, enabled=True):
    # Callers supply only positively identified round PTH drills, never slots,
    # vias, NPTH or holes guessed from the presence of an exposed annulus.
    if __package__:
        from .reflow import METALS
    else:
        from reflow import METALS
    rows = []
    joints = []
    leads = []
    for p in parts if holes else ():
        ref = p["names"][1].split("~", 1)[0]
        lift = (lifts or {}).get(ref, 0)
        if (
            ref not in refs
            or classify(p) not in METALS
            or p["hi"][2] - lift < thickness * 0.90
            or -p["lo"][2] + lift < 0.115
        ):
            continue
        color = p["rgb"]
        if (
            not color
            or (min(color) < 0.31 or max(color) > 0.96 or max(color) - min(color) > 0.15)
            and classify(p) != "contact"
        ):
            continue
        k = p["key"]
        tri = arrays[k + "v"][arrays[k + "f"]].astype(float)
        tri[:, :, 2] -= lift
        # A top pad and a disconnected tail may share the same XY footprint
        # and STEP colour. Check the bore interior as well as its far end.
        slices = [section(tri, -depth * thickness) for depth in (0.20, 0.50, 0.89)]
        for pin in section(tri, 0.022):
            leads.append((ref, pin, slices, tri))
    for x, y, d in holes:
        c = sh.Point(x, y)
        r = d / 2
        circle = c.buffer(r, quad_segs=32)
        row = dict(id=len(rows) + 1, diameter_mm=d, state="bare", refs=[], **location(circle, top))
        rows.append(row)
        # Keep location evidence even when the user turns off the visual fillet.
        candidates = [item for item in leads if item[1].intersects(circle)]
        row["refs"] = sorted({a[0] for a in candidates})
        if len(candidates) != 1:
            row["reason"] = "multiple-pins" if candidates else "no-through-pin"
            continue
        ref, pin, slices, tri = candidates[0]
        if not enabled:
            row.update(state="disabled", reason="disabled")
            continue
        row["state"] = "review"
        if (
            not circle.buffer(0.002).covers(pin)
            or pin.interiors
            or pin.area < 0.04 * circle.area
            or pin.area < 0.98 * pin.convex_hull.area
            or any(
                sum(
                    circle.buffer(0.002).covers(b) and b.intersection(pin).area > 0.75 * pin.area
                    for b in section_at_z
                )
                != 1
                for section_at_z in slices
            )
        ):
            row["reason"] = "incompatible-section"
            continue
        radius = _ring(pads, c, r)
        if radius is None:
            row["reason"] = "no-annulus"
            continue
        # Stay below any bend, shoulder or changing cross-section. Refuse an
        # uncertain neck rather than inventing a circular patch on a flat tab.
        for h in (min(0.36, 0.44 * d), 0.185, 0.105):
            contours = [g for g in section(tri, h) if g.intersects(pin)]
            if len(contours) != 1 or contours[0].hausdorff_distance(pin) > 0.005:
                continue
            shape = _skirt(pin, np.array([x, y]), radius, h)
            if shape:
                row.update(
                    state="joint",
                    reason="penetrating-pin",
                    joint=len(joints),
                    contact_z_mm=round(h, 5),
                    radius_mm=round(radius, 5),
                )
                joints.append([ref, *shape])
                break
        else:
            row["reason"] = "unstable-section"
    return joints, dict(
        holes=rows,
        joint_count=len(joints),
        joints_by_ref=dict(sorted(Counter(j[0] for j in joints).items())),
    )
