"""Match real lead feet, stencil apertures and exposed copper in board millimetres.

Only the visual film changes. The original paste geometry is kept for registration
checks. Geometry is mirrored into the camera frame once, at mesh export.
"""

from collections import defaultdict
import re
from math import sqrt

import numpy as np
import shapely as sh

if __package__:
    from . import packages, wetting
else:
    import packages
    import wetting

METALS = {
    "nickel",
    "contact",
    "stamped",
    "leadplate",
    "electrode",
    "brushed",
    "seal",
    "ni_sn",
    "ni_au",
}


def feet(triangles, datum=0.0):
    """Project independent seating faces, including unequal-height clips."""
    return [foot for foot, _ in wetting.patches(triangles, datum)]


def contacts(parts, arrays, classify, *, levels=None):
    found = defaultdict(list)
    for p in parts:
        ref = p["names"][1].split("~", 1)[0]
        datum = p.get("seat_mm", 0.0)
        if (
            p["lo"][2] + datum > 0.025001
            or p["hi"][2] + datum < -0.075001
            or classify(p) not in METALS
        ):
            continue
        key = p["key"]
        found[ref].extend(wetting.patches(arrays[key + "v"][arrays[key + "f"]], datum))
    result = {}
    for ref, groups in found.items():
        if not groups:
            continue
        areas = [g for g, _ in groups]
        joined = sh.union_all(areas, grid_size=0.0002)
        result[ref] = [p for p in sh.get_parts(joined) if p.area > 0.002]
        if levels is not None:
            tree = sh.STRtree(areas)
            for region in result[ref]:
                levels[ref, region] = min(
                    groups[j][1]
                    for j in tree.query(region, predicate="intersects")
                    if region.intersection(areas[j]).area > 1e-8
                )
    return result


def passive_dnp(meta, table, top, hidden, fitted, apertures):
    """Use CPL only for a missing, symmetric two-terminal passive with known case.

    No circular nearest-neighbour eraser: require both expected pads, package
    size, centre, symmetry, layer, and no fitted lead on either aperture.
    """
    dims = {
        "0201": (0.6, 0.3),
        "0402": (1.0, 0.5),
        "0603": (1.6, 0.8),
        "0805": (2.0, 1.25),
        "1206": (3.2, 1.6),
        "1210": (3.2, 2.5),
    }
    tree = sh.STRtree(apertures)
    for ref in meta.get("dnp", []):
        c = table.get("cpl", {}).get(ref)
        if not c or ref in hidden or not re.fullmatch("[RCL][0-9]+", ref):
            continue
        package = table["bom"][ref]["package"].upper()
        if package not in dims:
            continue
        length, width = dims[package]
        center = np.array([(-1 if top else 1) * c["x_mm"], c["y_mm"]])
        angle = np.deg2rad((-1 if top else 1) * c["deg"])
        axis = np.array([np.cos(angle), np.sin(angle)])
        sides = {-1: [], 1: []}
        for i in tree.query(sh.Point(center).buffer(length)):
            g = apertures[i]
            if i in fitted or not (0.14 * width**2 < g.area < 2.6 * width**2):
                continue
            delta = np.array(g.centroid.coords[0]) - center
            axial = delta @ axis
            if (
                0.29 * length < abs(axial) < 0.68 * length
                and abs(delta @ [-axis[1], axis[0]]) < width * 0.2
            ):
                sides[int(np.sign(axial))].append((i, delta))
        if len(sides[-1]) == len(sides[1]) == 1:
            (i, left), (j, right) = sides[-1][0], sides[1][0]
            if (
                np.linalg.norm(left + right) < width * 0.19
                and abs(apertures[i].area / apertures[j].area - 1) < 0.15
            ):
                yield ref, [i, j]


def rounded(center, size, radius, segments=7):
    # Start at the +X side of the NE corner and go counterclockwise.
    half = size * 0.5
    radius = min(float(radius), float(half.min()) * 0.95)
    signs = np.repeat([[1, 1], [-1, 1], [-1, -1], [1, -1]], segments, axis=0)
    angle = (np.arange(4)[:, None] + np.linspace(0, 1, segments)) * (np.pi / 2)
    unit = np.stack([np.cos(angle), np.sin(angle)], axis=2).reshape(-1, 2)
    return center + signs * (half - radius) + unit * radius


def rise(ref, height, minor, package, half_span):
    """Illustrative capillary rise above the foot, not an assembly dimension."""
    if re.fullmatch("[CR][0-9]+", ref.upper()) and height < 4:
        cap = 0.19 if ref.upper().startswith("R") else 0.49
        return min(cap, height * 0.48, 0.076 + 0.37 * half_span)
    if ref.upper().startswith(("J", "CN")):
        return min(0.26, 0.092 + 0.46 * minor)
    if "SOT" in package or ref.upper().startswith(("Q", "D")):
        return min(0.165, 0.095 + 0.23 * minor)
    if "SIP" in package:
        return 0.035
    if ref.upper().startswith(("Y", "X")):
        return 0.066
    return min(0.13, 0.05 + minor * 0.22)


def meniscus(land, foot, lift, rise_mm, *, chip=False):
    """Loft the actual pad to its offset lead. Limit the skirt to the opening."""
    if land.area < 0.005 or foot.area < 0.002:
        return None
    if lift + rise_mm <= 0.022:
        return None
    clipped = land
    if land.interiors:
        land = sh.Polygon(land.exterior)
    rect = np.asarray(foot.minimum_rotated_rectangle.exterior.coords)[:4]
    u = rect[1] - rect[0]
    u /= np.linalg.norm(u)
    axes = np.array([u, [-u[1], u[0]]])
    rect = rect @ axes.T
    origin = rect.mean(0)
    wh = np.ptp(rect, axis=0)
    edge = np.asarray(land.exterior.coords) @ axes.T
    outer = np.ptp(edge, axis=0)
    if min(wh) < 0.022 or max(outer) > 6.0 or min(outer) < 0.05:
        return None
    if foot.area / np.prod(wh) < 0.48 or land.area / np.prod(outer) < 0.60:
        return None
    center = (edge.max(0) + edge.min(0)) * 0.5
    toe_radius = min(0.16, outer.min() * 0.26) if chip else min(0.102, outer.min() * 0.17)
    start = rounded(center, outer * 0.992, toe_radius)
    # Avoid spilling onto mask at chamfered and rotated lands.
    to_world = start @ axes
    if not sh.contains_xy(land, *(center @ axes)):
        return None
    if not sh.contains_xy(land, *to_world.T).all():
        near, far = np.zeros((len(start), 1)), np.ones((len(start), 1))
        for _ in range(10):
            mid = (near + far) / 2
            ok = sh.contains_xy(land, *((center + (start - center) * mid) @ axes).T)[:, None]
            near, far = np.where(ok, mid, near), np.where(ok, far, mid)
        start = center + (start - center) * near
    # The top rim meets the solid below the visible tangent. When a pad is
    # narrower than a lead the exposed part is confined to the available land.
    # The contact patch is narrower than the upright side of a radiused end.
    # Recover part of that width as the meniscus climbs the terminal.
    spread = min(0.10, 0.31 * rise_mm if chip else 0.23 * rise_mm, 0.22 * wh.min())
    # Clip the rectangle before rounding. Per-vertex clamping folds the lip
    # at tightly spaced QFN fingers and offset stencil apertures.
    lo = np.maximum(origin - (wh + spread) * 0.5, center - 0.475 * outer)
    hi = np.minimum(origin + (wh + spread) * 0.5, center + 0.475 * outer)
    if np.any(hi - lo < 0.012):
        return None
    lip = (lo + hi) * 0.5
    contact_radius = min(0.15, wh.min() * 0.37) if chip else min(0.095, wh.min() * 0.22)
    end = rounded(lip, hi - lo, contact_radius)
    top = lift + rise_mm
    floor = 0.021
    rings, faces = [], []
    # Concave flanks and a small convex bead at the toe reflect the strip lights.
    profile = (
        (0, 0),
        (0.012, 0.045),
        (0.048, 0.115),
        (0.18, 0.182),
        (0.47, 0.26),
        (0.73, 0.38),
        (0.87, 0.53),
        (0.95, 0.72),
        (1, 0.92),
        (1, 1),
    )
    if chip:
        # Solder climbs the sides of a dipped terminal with a rounded toe,
        # especially on short lands. Keep the same copper and lead outlines.
        profile = (
            (0, 0),
            (0.013, 0.065),
            (0.062, 0.137),
            (0.17, 0.21),
            (0.34, 0.276),
            (0.56, 0.36),
            (0.73, 0.46),
            (0.856, 0.58),
            (0.953, 0.73),
            (1, 0.89),
            (1, 1),
        )
    for i, (t, h) in enumerate(profile):
        ring = (start + t * (end - start)) @ axes
        if h == 1:
            ring = (lip + (end - lip) * np.maximum(0.8, 1 - 1.5 * spread / (hi - lo))) @ axes
        ring[:, 0] *= -1
        n = len(ring)
        rings.extend(np.column_stack([ring, np.full(n, floor + h * (top - floor))]).tolist())
        if i:
            for j in range(n):
                a, b = (i - 1) * n + j, (i - 1) * n + (j + 1) % n
                faces.append([a, a + n, b + n, b])
    if clipped.interiors or not clipped.covers(
        sh.MultiPoint(np.vstack([start, end]) @ axes).convex_hull
    ):
        return cut_surface(rings, faces, clipped, n)
    faces.append(list(reversed(range(i * n, (i + 1) * n))))
    faces.append(list(range(n)))
    return rings, faces


def cut_surface(rings, faces, land, n):
    """Clip the sloped tin to drill/slot edges and interpolate its local height."""
    from shapely.affinity import scale

    mask = scale(land, xfact=-1, origin=(0, 0))
    points = np.asarray(rings)
    quads = points[np.array(faces)]
    tri = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    xy = tri[:, :, :2]
    basis = xy[:, 1:] - xy[:, :1]
    areas = np.linalg.det(basis)
    valid = areas > 1e-11
    tri, basis, xy = tri[valid], basis[valid], xy[valid]
    coeff = np.linalg.solve(basis, (tri[:, 1:, 2] - tri[:, :1, 2])[..., None])[..., 0]
    fragments = sh.intersection(sh.polygons(xy), mask)
    fragments = np.append(fragments, sh.Polygon(points[-n:, :2]).intersection(mask))
    parts, parent = sh.get_parts(sh.constrained_delaunay_triangles(fragments), return_index=True)
    if not len(parts):
        return None
    vertices = sh.get_coordinates(sh.orient_polygons(parts)).reshape(-1, 4, 2)[:, :3]
    z = np.full(vertices.shape[:2], points[-1, 2])
    side = parent < len(tri)
    ix = parent[side]
    z[side] = tri[ix, :1, 2] + np.einsum("ijk,ik->ij", vertices[side] - xy[ix, :1], coeff[ix])
    v = np.dstack([vertices, z]).reshape(-1, 3)
    v, ids = np.unique(v.round(7), axis=0, return_inverse=True)
    faces = ids.reshape(-1, 3)
    keep = np.all(np.diff(np.sort(faces), axis=1) != 0, axis=1)
    return (v.tolist(), faces[keep].tolist()) if keep.any() else None


def match_windows(apertures, groups):
    tree = sh.STRtree(apertures)
    by_window = defaultdict(list)
    for ref, regions in groups.items():
        for foot in regions:
            for index in tree.query(foot, predicate="intersects"):
                land = apertures[index]
                shared = foot.intersection(land).area
                if shared > max(0.001, min(land.area, foot.area) * 0.18):
                    by_window[int(index)].append((ref, foot))
    return by_window


def finish(
    pads, paste, meta, desc, arrays, table, classify, *, bodies=None, silk=None, through_joints=None
):
    """Return the visible solder film and a list of visual joints for Fine."""
    apertures = [p for p in sh.get_parts(paste) if p.area > 1e-6]
    levels = {}
    fitted = contacts(desc["parts"], arrays, classify, levels=levels)
    top = desc.get("top", False)
    hidden = {
        r.upper(): v for r, v in contacts(desc.get("unpopulated", []), arrays, classify).items()
    }
    active = match_windows(apertures, fitted)
    dnp = match_windows(apertures, hidden)
    for ref, indices in passive_dnp(meta, table, desc.get("top"), hidden, active, apertures):
        for i in indices:
            dnp[i].append((ref, apertures[i]))
    suppressed = defaultdict(list)
    for i, owners in dnp.items():
        if i not in active and len({r for r, _ in owners}) == 1:
            suppressed[owners[0][0]].append(i)
    omit = {i for indices in suppressed.values() for i in indices}
    windows = wetting.ledger(apertures, active, dnp, omit, top) if table else []
    if table and table.get("unmodelled_pins"):
        pins = table["unmodelled_pins"]
        tree = sh.STRtree([sh.Point((-1 if top else 1) * p["xy_mm"][0], p["xy_mm"][1]) for p in pins])
        for row, window in zip(windows, apertures):
            refs = sorted({pins[i]["ref"] for i in tree.query(window, predicate="covers")})
            if row["state"] == "unknown" and refs:
                row.update(refs=refs, reason="no-step-model")
    unmatched_dnp = set(meta.get("dnp", [])) - suppressed.keys()
    warnings = []
    if unmatched_dnp:
        warnings.append("空贴位缺少可确认的焊盘，保留钢网外观 " + ", ".join(sorted(unmatched_dnp)))
    if dnp.keys() & active.keys():
        warnings.append("空贴和实装接触面重叠，冲突开口保留焊料")
    visual = [p for i, p in enumerate(apertures) if i not in omit]
    counts = defaultdict(int)
    lifts, joints = {}, []
    indices = defaultdict(list)
    profiles = {}
    leads = defaultdict(int)
    if table:
        z_by_ref = {}
        seats = {}
        for part in desc["parts"]:
            ref = part["names"][1].split("~", 1)[0]
            if part.get("seat_mm") and ref in meta["refs"]:
                seats[ref] = meta["refs"][ref]["seat_mm"] = part["seat_mm"]
            if classify(part) in METALS:
                z_by_ref[ref] = min(z_by_ref.get(ref, float("inf")), -part["hi"][2])
        exposed = sh.get_parts(pads)
        pad_index = sh.STRtree(exposed)
        stencils = sh.STRtree(apertures)
        for i, owners in active.items():
            if i in dnp or len({r for r, _ in owners}) != 1:
                continue
            ref = owners[0][0]
            if ref not in meta["refs"]:
                continue
            aperture = apertures[i]
            row = windows[i]
            foot = wetting.single_foot(owners, aperture, levels)
            if foot is None:
                row["reason"] = "multiple-feet"
                continue
            if len(owners) > 1:
                row["nested_details"] = len(owners) - 1
            row["reason"] = "no-exposed-pad"
            # Solder wets exposed Cu beyond the reduced stencil. Never let it
            # spread into an adjacent aperture or cover a drill.
            extra = min(0.122, 0.19 * sqrt(aperture.area))
            # Keep other pad islands, unpopulated windows and split stencil
            # segments separate even on a single shared copper opening.
            for other in stencils.query(aperture, predicate="dwithin", distance=2 * extra + 0.004):
                if other != i:
                    extra = min(extra, max(0, aperture.distance(apertures[other]) * 0.5 - 0.002))
            spread = aperture.buffer(extra)
            wet = sh.union_all(
                exposed[pad_index.query(aperture, predicate="intersects")]
            ).intersection(spread)
            choices = [g for g in sh.get_parts(wet) if g.area > 0 and g.intersects(foot)]
            if not choices:
                continue
            land = max(choices, key=lambda p: p.intersection(foot).area)
            if land.intersection(aperture).area < 0.51 * aperture.area:
                row["reason"] = "insufficient-overlap"
                continue
            visual.append(land)
            bounds = meta["bounds"][ref]
            z = -bounds[0][2]
            package = meta["refs"][ref]["package"].upper()
            # Preserve all XY coordinates. The small reversible standoff is
            # applied to the displayed part only, never to its source mesh.
            datum = seats.get(ref, 0)
            lift = max(
                datum, packages.standoff(ref, meta["refs"][ref], bounds, z_by_ref.get(ref, 0.0))
            )
            size = np.linalg.norm(
                np.diff(np.array(foot.minimum_rotated_rectangle.exterior.coords)[:3], axis=0), axis=1
            )
            height = rise(ref, z, min(size), package, max(size) * 0.5)
            # Keep the rendered skirt inside the film even after CAM
            # tessellation (1 µm simplification, 0.2 µm coordinate grid).
            row["reason"] = "narrow-or-split"
            inset = land.buffer(-0.0015, join_style="mitre")
            if inset.is_empty or inset.geom_type != "Polygon":
                continue
            contact = levels[ref, foot] + lift - datum
            row["contact_z_mm"] = round(contact, 5)
            row["reason"] = "profile-unavailable"
            leadless = packages.leadless(package)
            perimeter = (
                leadless
                and min(size) <= 0.60
                and not foot.covers(sh.Point(meta["refs"][ref].get("xy", (0, 0))))
            )
            shape = None
            profile = "formed"
            if leadless:
                # The ordinary terminal only wets on its underside. A visible
                # side fillet requires an explicit, side-wettable package.
                flank = perimeter and ref.upper() in table.get("process", {}).get(
                    "wettable_flanks", []
                )
                profile = "wettable-flank" if flank else "bottom-termination"
                climb = min(0.105, 0.45 * min(size)) if flank else min(0.028, 0.19 * min(size))
                peak = max(0.052, contact + max(0.006, climb))
                if perimeter and not flank:
                    shape = packages.formed_lead(
                        ref, meta["refs"][ref], inset, foot, aperture, contact
                    )
                if not shape or not wetting.meets(shape, foot, contact):
                    shape = meniscus(inset, foot, contact, peak - contact)
                if shape and not wetting.meets(shape, foot, contact):
                    shape = None
                if not shape:
                    shape = wetting.contour(inset, foot, peak)
                if shape and not wetting.meets(shape, foot, contact):
                    row["reason"] = "disconnected"
                    continue
                if shape and perimeter:
                    leads[ref] += 1
            else:
                if bodies is not None:
                    shape = packages.formed_lead(ref, meta["refs"][ref], inset, foot, aperture, lift)
                if shape:
                    leads[ref] += 1
                else:
                    profile = "meniscus"
                    foot_z = (
                        contact
                        if ref.upper().startswith(("SW", "KEY", "BTN"))
                        else max(lift, contact + 0.012 - height)
                    )
                    if foot.area / np.prod(size) >= 0.65:
                        shape = meniscus(
                            inset,
                            foot,
                            foot_z,
                            height,
                            chip=bool(re.fullmatch("[RC][0-9]+", ref.upper())),
                        )
                    if not shape:
                        profile = "contour"
                        shape = wetting.contour(inset, foot, max(0.057, contact + height))
            if shape:
                row.update(state="joint", profile=profile, reason="matched", joint=len(joints))
                indices[ref].append((len(joints), inset, foot, aperture))
                joints.append([ref, *shape])
                counts[ref] += 1
                lifts[ref] = lift - datum
    if table and bodies is not None:
        families = defaultdict(lambda: defaultdict(list))
        for part in desc["parts"]:
            ref = part["names"][1].split("~", 1)[0]
            if ref in indices:
                families[ref][classify(part)].append(part["key"])
        legend = None
        if table.get("auto_indices") and silk is not None:
            legend = sh.STRtree(sh.get_parts(silk))
        for ref, assignments in indices.items():
            if table.get("inferred"):
                continue
            args = (ref, meta["refs"][ref], families[ref], arrays, assignments)
            if re.fullmatch(r"[CR]\d+", ref.upper()) and len(fitted[ref]) == 2:
                result = packages.chip(*args, table)
            elif "QFN" in meta["refs"][ref]["package"].upper():
                style = meta.get("print_style", {}).get(ref, {})
                found = None
                if not style and ref not in meta.get("marks", {}):
                    found = packages.qfn_index(args[1], assignments, legend)
                result = packages.qfn(*args[:4], {"index": found} if found else style)
                if result and found:
                    result[0]["index_source"] = "step-chamfer+silkscreen"
            elif "SOT-323" in meta["refs"][ref]["package"].upper() and ref in meta.get("marks", {}):
                result = packages.gullwing(*args)
            elif "interposer" in families[ref]:
                result = packages.sip(*args)
            elif "crystal" in families[ref]:
                result = packages.crystal(*args)
            else:
                continue
            if result:
                profile, pieces, refined = result
                profiles[ref] = profile
                lifts[ref] = profile["lift_mm"]
                bodies.extend(pieces)
                for idx, joint in refined.items():
                    joints[idx] = joint
    through_report = dict(joint_count=0, holes=[], joints_by_ref={})
    if table and through_joints is not None and meta.get("pth"):
        if __package__:
            from .through import build
        else:
            from through import build
        holes = sorted(set(map(tuple, meta["pth"])) - set(map(tuple, meta.get("via", []))))
        meshes, through_report = build(
            desc["parts"],
            arrays,
            classify,
            holes,
            pads,
            set(meta["refs"]),
            desc["assembly"]["thickness_mm"],
            top,
            lifts=lifts,
            enabled=table.get("process", {}).get("through_holes", True),
        )
        through_joints.extend(meshes)
        uncertain = [
            h
            for h in through_report["holes"]
            if h["refs"] and h["state"] not in ("joint", "disabled")
        ]
        if uncertain:
            warnings.append(f"{len(uncertain)} 个通孔无法确认引脚截面或铜环，未生成锡脚")
    missing = set(meta.get("refs", {})) - counts.keys()
    # A hand-fitted connector may have no stencil apertures at all. If the
    # stencil does reach it, keep failed joint construction in diagnostics.
    touched = {ref.upper() for owners in active.values() for ref, _ in owners}
    hand = set(table.get("hand_fitted", ())) if table else set()
    manual = sorted(ref for ref in missing if ref.upper() in hand - touched)
    disabled = {
        ref
        for h in through_report["holes"]
        if h["state"] == "disabled"
        for ref in h["refs"]
        if ref.upper() not in touched
    }
    missing = sorted(missing - set(manual) - through_report["joints_by_ref"].keys() - disabled)
    dry = []
    matched = {(ref, foot) for owners in active.values() for ref, foot in owners}
    if table:
        for ref, regions in fitted.items():
            if ref not in meta["refs"] or ref in manual:
                continue
            for foot in regions:
                if (ref, foot) in matched or foot.intersection(pads).area < min(
                    0.005, 0.25 * foot.area
                ):
                    continue
                why = "weak-overlap" if foot.intersection(paste).area > 1e-6 else "no-stencil"
                dry.append(dict(refs=[ref], state="dry", reason=why, **wetting.location(foot, top)))
        for row in windows:
            if "joint" in row and row["refs"][0] in profiles:
                ref = row["refs"][0]
                if profiles[ref]["family"] != "qfn":
                    row["package_profile"] = profiles[ref]["family"]
                    row.pop("contact_z_mm", None)
    partial = sorted(
        {
            ref
            for entry in windows + dry
            if entry["state"] in ("dry", "flat")
            for ref in entry["refs"]
            if ref in counts
        }
    )
    if partial:
        warnings.append("部分接触面缺少可确认的立体焊点，请核对钢网和引脚 " + ", ".join(partial))
    if missing:
        warnings.append("未匹配立体焊点，仅保留原始表面 " + ", ".join(missing))
    film = pads.intersection(sh.union_all(visual))
    bare = sh.union_all([apertures[i] for i in omit])
    if film.intersection(bare).area > 1e-6:
        raise ValueError("空贴位与可见焊料重叠，请核对装配表与钢网")
    flat = len(active) - len(joints) if table else 0
    if flat:
        warnings.append(f"{flat} 个开口仅显示平面焊料，请检查引脚和露铜范围")
    unknown = sum(row["state"] == "unknown" for row in windows)
    missing_model = sum(row["reason"] == "no-step-model" for row in windows)
    if missing_model:
        warnings.append(f"{missing_model} 个开口对应的位号缺少 STEP 模型，保留钢网外观")
    if unknown > missing_model:
        warnings.append(f"{unknown - missing_model} 个开口无法确认归属，保留钢网外观")
    report = dict(
        apertures=len(apertures),
        through=through_report,
        windows=windows,
        coordinates="top-view-mm",
        dry_contacts=dry,
        partial=partial,
        bare_dnp={r: len(idx) for r, idx in suppressed.items()},
        fitted_windows=len(active),
        unmatched_windows=len(apertures) - len(active) - len(omit),
        flat_only=flat,
        visible_tin_mm2=round(film.area, 4),
        original_stencil_mm2=round(paste.intersection(pads).area, 4),
        joints_by_ref=dict(sorted(counts.items())),
        joint_count=len(joints),
        profiles=dict(sorted(profiles.items())),
        formed_leads=dict(sorted(leads.items())),
        hand_without_paste=manual,
        missing=missing,
        warnings=warnings,
    )
    return film, joints, lifts, report


def module_feet(parts, arrays, refs, lifts, classify):
    """Dress a bonded pair of end caps on a SiP carrier, separate from the PCB."""
    groups = defaultdict(dict)
    for p in parts:
        ref = p["names"][1].split("~", 1)[0]
        if ref in refs and "SIP" in refs[ref]["package"].upper():
            groups[ref].setdefault(classify(p), []).append(p["key"])
    for ref, roles in groups.items():
        if any(len(roles.get(role, [])) != 1 for role in ("interposer", "magcore", "electrode")):
            continue

        def vertices(role):
            return arrays[roles[role][0] + "v"].astype(float)

        carrier = vertices("interposer")
        seat = float(-carrier[:, 2].min())
        core = vertices("magcore")
        if seat < 0.085 or abs(float(core[:, 2].max()) + seat) > 0.01:
            continue
        support = sh.MultiPoint(carrier[abs(carrier[:, 2] + seat) < 0.001, :2]).convex_hull
        electrode = vertices("electrode")
        triangles = electrode[arrays[roles["electrode"][0] + "f"]]
        upper = triangles[triangles[:, :, 2].max(axis=1) <= -seat + 0.001, :, :2]
        regions = sh.union_all(sh.polygons(upper), grid_size=0.0001)
        ends = [t for t in sh.get_parts(regions) if t.area > 0.03]
        if len(ends) != 2 or not 0.90 < ends[0].area / ends[1].area < 1.11:
            continue
        lands = []
        for end in ends:
            rim = electrode[np.abs(electrode[:, 2] + seat) < 0.001, :2]
            if not len(rim) or not sh.intersects_xy(end.buffer(0.002), *rim.T).any():
                break
            land = end.minimum_rotated_rectangle.buffer(0.107).intersection(support.buffer(-0.025))
            if land.geom_type != "Polygon" or not land.covers(end):
                break
            shape = meniscus(
                land, end, 0.021, min(0.135, 0.13 * (-core[:, 2].min() - seat)), chip=True
            )
            if not shape:
                break
            verts, faces = shape
            for xyz in verts:
                xyz[2] += seat + lifts.get(ref, 0) - 0.020
            lands.append((land, verts, faces))
        if len(lands) == 2 and lands[0][0].disjoint(lands[1][0]):
            for _, verts, faces in lands:
                yield ref, verts, faces
