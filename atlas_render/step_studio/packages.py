"""Rebuild optically important sections from matched native parts and their lands.

Units are millimetres. STEP and footprint coordinates remain the authority for
placement. The Blender document keeps the original meshes alongside the visible
finish. No image, scene, or project-specific coordinates are used here.
"""

import math
import re
import sys
from pathlib import Path

import numpy as np
import shapely as sh
from shapely.affinity import affine_transform

if __package__:
    from ..engine import solid
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
    import solid


# Nominal length, width and illustrative wrap length, not board placement.
CASES = {
    "0201": (0.60, 0.30, 0.14),
    "0402": (1.00, 0.50, 0.20),
    "0603": (1.60, 0.80, 0.30),
    "0805": (2.00, 1.25, 0.48),
    "1206": (3.20, 1.60, 0.51),
    "1210": (3.20, 2.50, 0.52),
}


def axes(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def local_land(polygon, xy, rotation):
    # CAD uses the design view. The local frame faces the camera-side assembly.
    t = rotation.T * [-1, 1]
    return affine_transform(polygon, [*t.ravel(), *(-rotation.T @ xy)])


def export(name, role, v, f, smooth=True, bevel=0.0, threshold=45):
    v, f = np.asarray(v), np.asarray(f)
    if not (np.isfinite(v).all() and len(f) and 0 <= f.min() <= f.max() < len(v)):
        raise ValueError("Invalid decorative mesh " + name)
    return [name, role, v.round(7).tolist(), f.tolist(), smooth, bevel, threshold]


def contained_toe(v, land):
    """Limit an entire loft to one copper island, including every facet.

    A U-shaped stencil can have an unwetted notch on the *inside* of a
    termination. Shorten the hidden heel first. Never stretch the visible toe
    across a notch or a hole. Very irregular pads use the clipped CAM path.
    """
    pos = v[:, :2]
    hull = sh.MultiPoint(pos).convex_hull
    if land.covers(hull):
        return True
    if land.interiors or not land.contains(land.centroid):
        return False
    # Find the deepest point of a notch on the inner third of the footprint.
    # Apply a monotone map to the heel. Keep the outer half unchanged.
    defect = hull.difference(land)
    side = 1 if hull.centroid.x > 0 else -1
    x = pos[:, 0] * side
    a, b = x.min(), x.max()
    middle = (a + b) / 2
    if defect.area > 0.01 * hull.area:
        if defect.area > 0.09 * hull.area:
            return False
        inner = sh.get_coordinates(defect)[:, 0] * side
        inner = inner[inner < middle]
        if len(inner) == 0 or inner.max() > a + 0.37 * (b - a):
            return False
        shift = inner.max() - a + 0.003
        pos[:, 0] += side * shift * np.maximum(0, (middle - x) / (middle - a))
        hull = sh.MultiPoint(pos).convex_hull
    # Micron-scale inset for rounded edges. Use one factor to avoid folds.
    from shapely.affinity import scale

    for shrink in (1, 0.996, 0.992, 0.986, 0.98, 0.965):
        if land.covers(scale(hull, shrink, shrink)):
            ct = (np.min(pos, axis=0) + np.max(pos, axis=0)) / 2
            pos[:] = (pos - ct) * shrink + ct
            return True
    return False


def trim_mesh(vertices, faces, land):
    """Cut a closed loft at real drill and mask boundaries, preserving its Z.

    Keep the sense of each facet, including the underside.  This matters at
    overhanging beads where a height map would silently drop half the flank.
    """
    triangles = np.asarray(vertices)[np.asarray(faces)]
    xy = triangles[:, :, :2]
    axes2 = xy[:, 1:] - xy[:, :1]
    det = np.linalg.det(axes2)
    use = np.abs(det) > 1e-11
    if not use.any():
        return
    tri, axes2, det = triangles[use], axes2[use], det[use]
    footprints = sh.polygons(tri[:, :, :2])
    complete = sh.covers(land, footprints)
    border = ~complete & sh.intersects(land, footprints)
    pieces, parents = sh.get_parts(
        sh.constrained_delaunay_triangles(sh.intersection(footprints[border], land)),
        return_index=True,
    )
    clipped = tri[complete]
    if len(pieces):
        parent = np.flatnonzero(border)[parents]
        start = tri[parent, 0]
        points = sh.get_coordinates(sh.orient_polygons(pieces)).reshape(-1, 4, 2)[:, :3].copy()
        reverse = det[parent] < 0
        points[reverse] = points[reverse, ::-1]
        gradient = np.linalg.solve(axes2[parent], (tri[parent, 1:, 2] - start[:, 2:3])[..., None])[
            ..., 0
        ]
        z = start[:, 2:3] + np.einsum("ijk,ik->ij", points - start[:, None, :2], gradient)
        clipped = np.concatenate([clipped, np.dstack([points, z])])
    if not len(clipped):
        return
    v, ids = np.unique(clipped.reshape(-1, 3).round(7), axis=0, return_inverse=True)
    f = ids.reshape(-1, 3)
    f = f[np.all(np.diff(np.sort(f, axis=1), axis=1) != 0, axis=1)]
    if len(f):
        return v, f


def leadless(package):
    return bool(re.search(r"(?:QF[P]?N|DFN|(?:^|[-_ ])(?:W|V|T|U)?SON)(?=$|[^A-Z])", package.upper()))


def formed_lead(ref, spec, land, foot, stencil, lift):
    """Join the stencil opening to the submerged region of a formed lead."""
    if "xy" not in spec or land.geom_type != "Polygon" or foot.geom_type != "Polygon":
        return
    package = spec["package"].upper()
    kind = ref.upper()
    underside = leadless(package)
    if not kind.startswith(("CN", "J", "Y", "X")) and "SOT" not in package and not underside:
        return
    # Choose width and depth from the *terminal*, not the STEP component
    # angle. Rotated and mirrored pairs therefore get the same toe.
    rect = np.array(foot.minimum_rotated_rectangle.exterior.coords)[:4]
    edge = np.diff(rect, axis=0)[:2]
    spans = np.linalg.norm(edge, axis=1)
    if min(spans) < 0.08 or max(spans) > 2 or foot.area < 0.48 * np.prod(spans):
        return
    center = rect.mean(0) * [-1, 1]
    toward = center - np.array(spec["xy"]) * [-1, 1]
    # On gull-wing packages the feet turn towards the body. Follow the
    # lead row, even when the seating patch is wider than its depth.
    axis = int(spans.argmax())
    if "SOT" in package or underside:
        axis = int(np.argmax(np.abs(edge @ (toward * [-1, 1])) / spans))
    u = edge[axis] * [-1, 1] / spans[axis]
    if u @ toward < 0:
        u = -u
    angle = math.degrees(math.atan2(u[1], u[0]))
    rot = axes(angle)
    d, w = spans[axis], spans[1 - axis]
    source = local_land(stencil, center, rot)
    region = local_land(land, center, rot)
    x0, y0, x1, y1 = source.bounds
    if (
        source.area < 0.70 * (x1 - x0) * (y1 - y0)
        or min(x1 - x0, y1 - y0) < 0.10
        or max(x1 - x0, y1 - y0) > 3.5
        or abs((x1 + x0) / 2) > d * 0.7
        or abs((y1 + y0) / 2) > w * 0.7
    ):
        return
    offset = 0
    if kind.startswith(("CN", "J")):
        if not 0.10 <= w <= 1.1 or d < 0.3:
            return
        if w <= 0.26:
            depth, width, h = d * 0.893, w * 0.935, lift + 0.20
            offset = 0.02 * d
        elif (y1 - y0) > w * 2.65 and d < 0.85 and x1 - x0 > 2.0 * d:
            # Hold-down clips can sit on their bent tip; grow to the flange.
            depth, width, h = min(1.76 * d, 0.77 * (x1 - x0)), 1.06 * w, lift + 0.26
        else:
            depth, width, h = d * 0.925, w * 0.864, lift + (0.118 if w < 0.55 else 0.133)
            offset = -0.02 * d
    elif underside:
        # Use the lead-facing edge, including nearly square terminals.
        # The seating height supplied here is measured for this contact.
        if w > 0.50 or d < 0.10 or np.linalg.norm(toward) < 0.55 * max(w, d):
            return
        depth, width, h = d * 0.35, w * 0.875, lift + 0.095
        offset = 0.31 * d
    elif "SOT" in package:
        depth, width, h = (
            min(0.64 * (x1 - x0), d + 0.04 if d > 0.19 else 2.15 * d),
            w * 0.95,
            lift + 0.143,
        )
        offset = -min(d * 0.42, 0.091)
    else:
        depth, width, h = 0.82 * d, 0.82 * w, lift + 0.067
    if (
        h <= 0.045
        or width > 1.12 * (y1 - y0)
        or depth > 1.12 * (x1 - x0)
        or region.intersection(
            sh.box(offset - depth / 2, -width / 2, offset + depth / 2, width / 2)
        ).area
        < 0.5 * depth * width
    ):
        return
    out = []

    def emit(name, role, v, f, *args):
        out.append((v, f))

    solid.solder_conn(ref, source, 0, 0, 0, (offset, 0), depth, width, None, h, emit=emit)
    v, f = out[0]
    if underside:
        # Preserve the toe where it meets the pad but taper the submerged
        # end smoothly at the terminal. Do not model an extended side wall.
        cap = max(0.008, min(0.045, 0.30 * min(w, d)))
        shoulder = lift + 0.65 * cap
        t = v[:, 2] - shoulder
        v[:, 2] = np.where(t > 0, shoulder + 0.35 * cap * np.tanh(t / (0.35 * cap)), v[:, 2])
    if not region.covers(sh.MultiPoint(v[:, :2]).convex_hull):
        trimmed = trim_mesh(v, f, region)
        if not trimmed:
            return
        v, f = trimmed
    near = v[v[:, 2] >= lift - 0.002, :2]
    if not len(near) or not sh.MultiPoint(near).convex_hull.intersects(local_land(foot, center, rot)):
        return
    v[:, :2] = v[:, :2] @ rot.T + center
    return v.round(7).tolist(), f.tolist()


def chip_look(mpn, case, capacitor, actual):
    """Optical profiles for known simplified models, in any position or PCB.

    Require both a part number and the expected STEP envelope. If an exporter
    supplies a different model, keep its dimensions. These are not tolerances
    or mechanical replacements.
    """
    model = mpn.strip().upper()
    if not capacitor and case == "0402" and re.fullmatch(r"0402WGF\d{4}TCE", model):
        source, styled = (0.50, 0.50), (0.50, 0.35, 0.183)
    elif capacitor and case == "0805" and model == "CL21A226MAQNNNE":
        source, styled = (1.30, 1.30), (1.25, 1.25, 0.48)
    elif capacitor and case == "1206" and model == "GRM31CR61E476ME44L":
        source, styled = (1.60, 1.30), (1.60, 1.60, 0.51)
    else:
        return None
    return styled if np.allclose(actual, source, atol=0.012, rtol=0) else None


def chip(ref, spec, groups, data, assignments, table):
    """Return both sides of a two-terminal finish or keep the complete STEP."""
    case = re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210)(?!\d)", spec["package"].upper())
    if not case or len(assignments) != 2 or "xy" not in spec:
        return
    cap = ref.upper().startswith("C")
    keys = groups.get("nickel", [])
    roles = {r for r in groups if r != "passive_print" and r != "nickel"}
    if (
        len(keys) != 1
        or len(roles) != 1
        or not next(iter(roles)).startswith("ceramic" if cap else "resblack")
    ):
        return
    length, width, wrap = CASES[case[1]]
    angle = -spec["deg"]
    rot = axes(angle)
    verts = data[keys[0] + "v"].astype(float) * [-1, 1, -1]
    uv = verts[:, :2] @ rot
    center = 0.5 * (uv.max(0) + uv.min(0)) @ rot.T
    actual_l, actual_w = np.ptp(uv, axis=0)
    height = np.ptp(verts[:, 2])
    if (
        abs(actual_l - length) > length * 0.035
        or abs(actual_w - width) > width * 0.08
        or np.linalg.norm(center - np.array(spec["xy"]) * [-1, 1]) > 0.035
        or abs(verts[:, 2].min() - spec.get("seat_mm", 0)) > 0.035
        or not 0.20 * width <= height <= 1.40 * width
    ):
        return
    length = round(float(actual_l), 4)
    size = table.get("chip_sizes_mm", {}).get(spec["mpn"])
    raw_size = [length, round(float(actual_w), 4), round(float(height), 4)]
    size_source = "parts" if size else "step"
    if not size:
        size = chip_look(spec["mpn"], case[1], cap, raw_size[1:])
        if size:
            size_source = "profile"
    if size:
        if not (
            0.90 <= size[0] / actual_w <= 1.10
            and 0.60 <= size[1] / height <= 1.40
            and 0.10 <= size[2] / length <= 0.33
        ):
            raise ValueError(f"{ref} 外观尺寸与 STEP 不符，请检查 chip_sizes_mm 的宽、高和端头长度")
        width, height, wrap = size
    else:
        width, height = round(float(actual_w), 4), round(float(height), 4)
        if not cap:
            wrap = min(wrap, 0.183 * length)

    lands = []
    for index, region, foot, stencil in assignments:
        # The stencil sets the volume footprint. The exposed metal bounds its
        # spread, but is often larger or joined to a test point.
        local = local_land(stencil, center, rot)
        metal = local_land(foot, center, rot)
        x0, y0, x1, y1 = local.bounds
        if (
            x0 * x1 <= 0
            or y0 >= 0
            or y1 <= 0
            or abs(y1 + y0) > width * 0.16
            or y1 - y0 < width * 0.70
            or abs(metal.centroid.y) > width * 0.10
            or not 0.24 * length <= abs(metal.centroid.x) < length * 0.51
            or min(abs(x0), abs(x1)) >= length * 0.45
            or max(abs(x0), abs(x1)) < length * 0.5 + 0.025
        ):
            return
        lands.append((local.centroid.x, index, local, local_land(region, center, rot)))
    lands.sort(key=lambda item: item[0])
    if not lands[0][0] < 0 < lands[1][0]:
        return
    tone = table.get("ceramic_tones", {}).get(
        ref.upper(), {"0201": 3, "0805": 3, "1210": 1}.get(case[1], 2)
    )
    bodies, fillets = [], []

    def emit(name, role, v, f, smooth, bevel, threshold):
        if role == "solder":
            fillets.append((v, f))
        else:
            bodies.append(export(name, role, v, f, smooth, bevel, threshold))

    solid.passive(
        ref,
        *center,
        angle,
        cap,
        (length, width, height, wrap),
        [g for _, _, g, _ in lands],
        tone,
        emit=emit,
    )
    if len(fillets) != 2 or len(bodies) != (3 if cap else 4):
        return
    joints = {}
    trimmed = 0
    for (_, idx, _, land), (v, f) in zip(lands, fillets):
        v[:, :2] = (v[:, :2] - center) @ rot
        original = v.copy()
        if not contained_toe(v, land):
            result = trim_mesh(original, f, land)
            if not result:
                return
            v, f = result
            trimmed += 1
        v[:, :2] = v[:, :2] @ rot.T + center
        joints[idx] = [ref, v.round(7).tolist(), f.tolist()]
    return (
        dict(
            family="mlcc" if cap else "thick-film",
            case=case[1],
            dimensions_mm=[length, width, height, wrap],
            calibrated=bool(size),
            step_dimensions_mm=raw_size,
            dimension_source=size_source,
            lift_mm=min(0.105, 0.047 + 0.025 * length),
            contoured_toes=len(joints),
            clipped_toes=trimmed,
        ),
        bodies,
        joints,
    )


def standoff(ref, spec, bounds, metal_z=0.0):
    """Keep the seating datum independent of shell height and solder rise."""
    if bounds[1][2] > 0.09:
        return 0.0
    pkg = spec["package"].upper()
    if ref.upper().startswith(("J", "CN")):
        return max(0.0, 0.092 - metal_z - (0.003 if metal_z > 0.01 else 0.0))
    if leadless(pkg):
        return 0.087
    if "SOT-323" in pkg:
        return 0.070
    return min(0.104, 0.056 - 0.020 * bounds[0][2])


def frame(vertices, spec, extent):
    """Find the major axis from the native case. CAD and CPL zeroes can differ."""
    rect = sh.MultiPoint(vertices[:, :2]).minimum_rotated_rectangle
    if rect.geom_type != "Polygon" or "xy" not in spec:
        return
    points = np.array(rect.exterior.coords)[:4]
    delta = np.diff(points, axis=0)[:2]
    spans = np.linalg.norm(delta, axis=1)
    center = points.mean(0)
    if not np.allclose(sorted(spans, reverse=True), extent, atol=0.018):
        return
    if np.linalg.norm(center - np.array(spec["xy"]) * [-1, 1]) > 0.035:
        return
    dx, dy = delta[spans.argmax()]
    return center, math.degrees(math.atan2(dy, dx)) % 180


def sip(ref, spec, groups, data, assignments):
    """Dress an identified USIP-8 power module. Preserve the native LGA feet."""
    if not (
        re.fullmatch("TPS82130SIL[RT]", spec["mpn"].upper())
        and "USIP-8" in spec["package"].upper()
        and len(assignments) == 10
        and all(
            len(groups.get(r, [])) == 1 for r in ("magcore", "electrode", "interposer", "contact")
        )
        and set(groups) <= {"magcore", "electrode", "interposer", "contact", "epoxy", "package_print"}
    ):
        return

    def points(role):
        return data[groups[role][0] + "v"].astype(float) * [-1, 1, -1]

    base = points("interposer")
    pose = frame(base, spec, [3.0, 2.8])
    if pose is None:
        return
    center, angle = pose
    mag, end, pins = (points(role) for role in ("magcore", "electrode", "contact"))
    box = (mag[:, :2] - center) @ axes(angle)
    top = end[end[:, 2] > 0.56]
    if (
        not np.allclose([box.min(0), box.max(0)], [[-0.66, -1], [0.66, 1]], atol=0.04)
        or not len(top)
        or not np.allclose(np.ptp(top[:, :2] @ axes(angle), axis=0), [2.52, 2.02], atol=0.04)
        or not np.allclose(
            [pins[:, 2].min(), pins[:, 2].max(), base[:, 2].max(), mag[:, 2].max()],
            [0, 0.01, 0.54, 1.54],
            atol=0.012,
        )
    ):
        return
    bodies = []

    def emit(*args):
        bodies.append(export(*args))

    # Four thin laminations, a copper land, and a separate raised joint at
    # each end. Height and width describe optical surfaces, not clearances.
    for label, role, z, w, h, t, r, b in (
        ("substrate", "interposer", 0.111, 2.998, 2.798, 0.224, 0.026, 0.007),
        ("underside", "microgreen", 0.094, 3, 2.8, 0.026, 0.026, 0.004),
        ("top mask", "microgreen", 0.332, 3, 2.8, 0.034, 0.026, 0.006),
        ("edge", "coreline", 0.252, 3, 2.8, 0.011, 0.026, 0.002),
    ):
        solid.block(ref + "." + label, role, *center, angle, z, w, h, t, r, b, emit=emit)

    def winding(name, role, side, sections):
        rings = []
        for x, w, h, r, wave in sections:
            ring = solid.rounded(w, h, r, n=16)
            bend = wave * np.sin(3.6 * ring[:, 0] + 0.35 * side) * np.cos(5.1 * ring[:, 1])
            rings.append(np.c_[side * (x + bend), side * ring[:, 0], 0.993 + ring[:, 1]])
        solid.skin(ref + "." + name, role, solid.place(rings, *center, angle), th=54, emit=emit)

    winding(
        "magnetic",
        "magcore",
        1,
        [
            (x, 1.960 - rim, 1.111 - rim, 0.14, 0)
            for x, rim in ((-0.957, 0.014), (-0.53, 0.002), (0, 0), (0.53, 0.002), (0.957, 0.014))
        ],
    )
    for side in (-1, 1):
        pad = center + axes(angle) @ [1.032 * side, 0]
        solid.block(
            ref + ".land",
            "leadplate",
            *pad,
            angle,
            0.365,
            0.706,
            2.069,
            0.022,
            0.034,
            0.006,
            emit=emit,
        )
        levels = [
            (z, w, d, 0.052, side * cx, 0)
            for z, w, d, cx in (
                (0.385, 0.677, 2.066, 1.0445),
                (0.401, 0.656, 2.051, 1.044),
                (0.429, 0.581, 2.036, 1.040),
                (0.460, 0.520, 2.009, 1.034),
                (0.495, 0.492, 1.966, 1.028),
                (0.526, 0.471, 1.932, 1.024),
                (0.583, 0.446, 1.899, 1.021),
                (0.639, 0.424, 1.831, 1.021),
                (0.676, 0.400, 1.770, 1.021),
            )
        ]
        solid.rrstack(
            ref + ".secondary bond", "modulejoint", *center, angle, levels, n=10, th=54, emit=emit
        )
        cuff = [
            (0.723, 1.963, 1.124, 0.148, 0.028),
            (0.758, 1.993, 1.146, 0.160, 0.016),
            (0.835, 2.002, 1.153, 0.160, 0.006),
            (1.04, 2.002, 1.153, 0.160, 0.001),
        ]
        for theta in np.linspace(0, math.pi / 2, 14):
            inset = 0.134 * (1 - np.cos(theta))
            cuff.append(
                (1.123 + 0.134 * np.sin(theta), 2.002 - 2 * inset, 1.153 - 2 * inset, 0.16 - inset, 0)
            )
        winding("end plating", "electrode", side, cuff)
    return dict(family="power-sip", case="USIP-8", lift_mm=0.087, retain=["contact"]), bodies, {}


def crystal(ref, spec, groups, data, assignments):
    """Four-terminal 1.2 × 1.0 mm resonator with a measured, separate lid."""
    if not (
        len(assignments) == 4
        and len(groups.get("crystal", [])) == 1
        and groups.get("nickel")
        and set(groups) <= {"crystal", "nickel", "package_print"}
        and re.fullmatch(r"[YX]\d+", ref.upper())
    ):
        return
    carrier = data[groups["crystal"][0] + "v"].astype(float) * [-1, 1, -1]
    pose = frame(carrier, spec, [1.2, 1.0])
    if pose is None or not 0.30 < carrier[:, 2].max() < 0.34:
        return
    center, angle = pose
    bodies = []

    def emit(*args):
        bodies.append(export(*args))

    lids = 0
    for key in groups["nickel"]:
        v = data[key + "v"].astype(float) * [-1, 1, -1]
        faces = data[key + "f"]
        low = v[faces, 2].max(axis=1) < 0.25
        if not low.all():
            top = v[faces[~low]].reshape(-1, 3)
            size = np.ptp(top[:, :2] @ axes(angle), axis=0)
            if not (
                0.30 < top[:, 2].min() < top[:, 2].max() < 0.40
                and np.allclose(size, [1.0, 0.8], atol=0.04)
            ):
                return
            lids += 1
        if low.any():
            # Split the native terminals from the lid in the same colour group.
            v, f = np.unique(v[faces[low]].reshape(-1, 3).round(6), axis=0, return_inverse=True)
            v[:, 2] += 0.064
            emit(ref + ".terminal", "nickel", v, f.reshape(-1, 3), True, 0.003, 43)
    if lids != 1 or not bodies:
        return
    for name, role, z, w, h, t, r, b in (
        ("carrier", "crystal", 0.064, 1.2, 1, 0.232, 0.088, 0.017),
        ("seal", "seal", 0.290, 1.145, 0.954, 0.054, 0.119, 0.012),
        ("cap", "brushed", 0.340, 1.042, 0.857, 0.075, 0.114, 0.028),
    ):
        solid.block(ref + "." + name, role, *center, angle, z, w, h, t, r, b, emit=emit)
    return dict(family="crystal", case="1210-4", lift_mm=0.064, lid_z_mm=0.415), bodies, {}


def qfn_index(spec, assignments, legend):
    """Confirm a clipped thermal pad against one isolated pin-one legend mark.

    Use matched metal feet in fabrication coordinates. A nominal CPL rotation
    alone has no universal zero. Reject incomplete, oblique and split cases.
    """
    if legend is None or len(assignments) < 9 or len(assignments) % 4 != 1:
        return
    if spec.get("offset", 1) > 0.04 or abs(math.remainder(spec["deg"], 90)) > 0.01:
        return
    x, y = spec["xy"]
    feet = [foot for _, _, foot, _ in assignments]
    center = [p for p in feet if p.contains(sh.Point(x, y))]
    if len(center) != 1:
        return
    pad = center[0].simplify(0.004)
    left, bottom, right, top = pad.bounds
    w, h = right - left, top - bottom
    if (
        min(w, h) < 0.65
        or abs(w - h) > 0.04
        or abs(left + right - 2 * x) > 0.06
        or abs(bottom + top - 2 * y) > 0.06
        or len(pad.exterior.coords) != 6
        or pad.interiors
    ):
        return
    clip = pad.envelope.difference(pad)
    if clip.geom_type != "Polygon" or len(clip.exterior.coords) != 4:
        return
    dx, dy = clip.bounds[2] - clip.bounds[0], clip.bounds[3] - clip.bounds[1]
    if not 0.07 * w < dx < 0.35 * w or abs(dx - dy) > 0.03:
        return
    # The viewing transform flips X once for both board faces.
    corner = ("N" if clip.centroid.y > y else "S") + ("W" if clip.centroid.x > x else "E")
    pins = {k: [] for k in "NESW"}
    for _, _, foot, window in assignments:
        if foot is center[0]:
            continue
        u, v = foot.centroid.x - x, foot.centroid.y - y
        if max(abs(u), abs(v)) < max(w, h) * 0.52 or abs(abs(u) - abs(v)) < 0.08:
            return
        side = ("W" if u > 0 else "E") if abs(u) > abs(v) else ("N" if v > 0 else "S")
        pins[side].append((v if side in "WE" else u, window))
    if any(len(row) != len(feet) // 4 for row in pins.values()):
        return
    candidates = []
    for side, row in pins.items():
        row.sort(key=lambda v: v[0])
        for pos, window in (row[0], row[-1]):
            if abs(pos) < 0.08:
                return
            end = (
                (("N" if pos > 0 else "S") + side)
                if side in "WE"
                else (side + ("W" if pos > 0 else "E"))
            )
            for i in legend.query(window, predicate="dwithin", distance=0.52):
                p = legend.geometries[i]
                a, b, c, d = p.bounds
                if not (
                    0.13 < c - a < 0.6
                    and abs((c - a) - (d - b)) < 0.032
                    and p.area > 0.90 * (c - a) * (d - b)
                ):
                    continue
                tx, ty = p.centroid.x - window.centroid.x, p.centroid.y - window.centroid.y
                normal, tangent = (tx, ty) if side in "WE" else (ty, tx)
                if (
                    (normal if side in "WN" else -normal) > 0.2
                    and abs(tangent) < 0.06
                    and p.disjoint(window)
                ):
                    candidates.append((side, end))
    # A square by the last lead, another dot, or a contradictory clip is ambiguous.
    if candidates == [({"NW": "W", "SW": "S", "SE": "E", "NE": "N"}[corner], corner)]:
        return corner


def qfn(ref, spec, groups, data, style):
    """Recess a supplied mould index into a verified planar QFN lid."""
    corner = style.get("index", "none")
    if (
        corner == "none"
        or "QFN" not in spec["package"].upper()
        or len(groups.get("epoxy", [])) != 1
        or not set(groups) <= {"epoxy", "leadplate", "nickel"}
    ):
        return
    key = groups["epoxy"][0]
    v = data[key + "v"].astype(float) * [-1, 1, -1]
    triangles = v[data[key + "f"]]
    top = v[:, 2].max()
    flat = np.all(triangles[:, :, 2] > top - 0.0002, axis=1)
    if not flat.any() or top < 0.2 or top > 3.5:
        return
    cover = sh.union_all(sh.polygons(triangles[flat, :, :2]), grid_size=0.000001)
    if cover.geom_type != "Polygon" or cover.interiors:
        return
    rect = np.array(cover.minimum_rotated_rectangle.exterior.coords)[:4]
    delta = np.diff(rect, axis=0)[:2]
    side = np.linalg.norm(delta, axis=1)
    if min(side) < 1.2 or cover.area / np.prod(side) < 0.99:
        return
    angle = math.atan2(*delta[side.argmax()][::-1])
    if abs(side[0] - side[1]) < 0.001:
        angle = (angle + math.pi / 4) % (math.pi / 2) - math.pi / 4
    angle = (angle + math.pi / 2) % math.pi - math.pi / 2
    u, vv = (1 if corner[1] == "E" else -1, 1 if corner[0] == "N" else -1)
    p = rect.mean(0) + axes(math.degrees(angle)) @ (
        np.array([u, vv]) * sorted(side, reverse=True) * 0.36833
    )
    radius = min(0.133, 0.054 * side.min())
    hole = sh.Point(p).buffer(radius, quad_segs=12)
    if not cover.contains(hole.buffer(0.035)):
        return
    # Require a solid thickness below the mark to avoid cutting other details.
    skin = triangles[~flat]
    shelf = skin[skin[:, :, 2].max(axis=1) > top - 0.065]
    if len(shelf) and np.any(sh.intersects(sh.convex_hull(sh.multipoints(shelf[:, :, :2])), hole)):
        return
    top_tris = sh.get_parts(sh.constrained_delaunay_triangles(cover.difference(hole)))
    xy = sh.get_coordinates(sh.orient_polygons(top_tris)).reshape(-1, 4, 2)[:, :3]
    lid = np.dstack([xy, np.full(xy.shape[:2], top)])
    coords = np.concatenate([skin, lid]).reshape(-1, 3)
    verts, ids = np.unique(coords.round(6), axis=0, return_inverse=True)
    faces = ids.reshape(-1, 3)
    good = (np.diff(np.sort(faces, axis=1), axis=1) > 0).all(axis=1)
    lift = 0.087
    verts[:, 2] += lift
    body = export(ref + ".case", "epoxy", verts, faces[good], True, 0.021, 42)
    # Hole boundary and bowl share their rim. No Boolean modifier or helper
    # object can obscure the top face after reopening the saved document.
    circle = np.array(sh.orient_polygons(hole).exterior.coords)[:-1] - p
    n = len(circle)
    rings, faces = [], []
    for j, (r, z) in enumerate(
        (
            (1, 0),
            (0.955, 0.008),
            (0.90, 0.06),
            (0.857, 0.21),
            (0.782, 0.286),
            (0.70, 0.316),
            (0.406, 0.331),
        )
    ):
        rings.extend(np.c_[p + r * circle, np.full(n, top + lift - radius * z)])
        if j:
            for i in range(n):
                a, b = (j - 1) * n + i, (j - 1) * n + (i + 1) % n
                faces.extend([[a, b, b + n], [a, b + n, a + n]])
    start = len(rings) - n
    for i in range(n):
        faces.append([start + i, start + (i + 1) % n, len(rings)])
    rings.append([*p, top + lift - radius * 0.331])
    bowl = export(ref + ".index", "dot", rings, faces, True, 0, 62)
    return (
        dict(
            family="qfn",
            case=spec["package"],
            lift_mm=lift,
            retain=["nickel", "leadplate"],
            mould_index=corner,
        ),
        [body, bowl],
        {},
    )


def gullwing(ref, spec, groups, data, assignments):
    """Moulded profile of a small, three-lead SOT-323. Keep all native pins."""
    if (
        "SOT-323" not in spec["package"].upper()
        or len(assignments) != 3
        or not groups.get("stamped")
        or not groups.get("epoxy")
        or not set(groups) <= {"epoxy", "stamped", "package_print"}
    ):
        return
    epoxy = np.vstack([data[key + "v"] for key in groups["epoxy"]]).astype(float) * [-1, 1, -1]
    pose = frame(epoxy, spec, [2.0, 1.3])
    if pose is None or not np.allclose(
        [epoxy[:, 2].min(), epoxy[:, 2].max()], [0.175, 1.175], atol=0.035
    ):
        return
    center, angle = pose

    def emit(*args):
        pieces.append(export(*args))

    pieces = []
    solid.rrstack(
        ref + ".mould",
        "epoxy",
        *center,
        angle,
        [
            (0.163, 1.870, 1.150, 0.048),
            (0.510, 2.000, 1.252, 0.043),
            (0.564, 2.000, 1.255, 0.042),
            (0.584, 1.975, 1.221, 0.037),
            (1.089, 1.878, 1.131, 0.034),
            (1.112, 1.855, 1.108, 0.032),
        ],
        bev=0.012,
        n=7,
        th=32,
        emit=emit,
    )
    return (
        dict(
            family="gullwing",
            case="SOT-323",
            lift_mm=0.070,
            top_z_mm=1.112,
            retain=["nickel", "stamped"],
        ),
        pieces,
        {},
    )
