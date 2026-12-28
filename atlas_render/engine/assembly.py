"""Map paste by ownership, then apply solder to the exposed copper at each fitted position."""

import math

import numpy as np
import shapely as sh
import solid as g
from fab import union
from shapely import Point, box
from shapely.affinity import rotate, translate

PACKAGES = {
    "0201": (0.6, 0.3, 0.3, 0.14),
    "0402": (1, 0.5, 0.5, 0.20),
    "0603": (1.6, 0.8, 0.8, 0.30),
    "0805": (2, 1.25, 1.25, 0.48),
    "1206": (3.2, 1.6, 1.6, 0.51),
    "1210": (3.2, 2.5, 2.5, 0.52),
}


def local(geo, pos):
    x, y, a = pos
    return rotate(translate(geo, -x, -y), -a, origin=(0, 0))


def world(geo, pos):
    x, y, a = pos
    return translate(rotate(geo, a, origin=(0, 0)), x, y)


def body(o):
    kind = o.get("kind")
    if "body_mm" in o:
        dims = tuple(o["body_mm"])
    elif kind in ("resistor", "capacitor") and o.get("pkg") in PACKAGES:
        l, w, h, t = PACKAGES[o["pkg"]]
        dims = (l, w, min(h, 0.35) if kind == "resistor" else h)
    else:
        raise ValueError(f"{o['ref']}: supply body_mm and kind or a CAD model")
    if len(dims) != 3 or min(dims) <= 0 or not all(map(math.isfinite, dims)):
        raise ValueError("Bad package dimensions")
    return dims


def centres(o):
    if "pads_mm" in o:
        return o["pads_mm"]
    if o.get("kind") in ("resistor", "capacitor", "inductor"):
        l = body(o)[0]
        st = o.get("pitch_mm", l) * 0.5
        return [(-st, 0), (st, 0)]
    return None


def assign(obj, stencil, openings, used, paste_index, finish_index):
    key = obj["ref"]
    pos = obj["at"]
    shape = centres(obj)
    if shape is None and not obj.get("window_mm"):
        raise ValueError(f"{key}: supply pads_mm or window_mm for this package")
    if shape is not None:
        picks = []
        for u, v in shape:
            probe = Point(*g.apply2(u, v, *pos))
            matched = paste_index.query(probe, predicate="dwithin", distance=0.007).tolist()
            if len(matched) == 0 and obj["state"] == "dnp":
                targets = [openings[j] for j in finish_index.query(probe, predicate="intersects")]
                if len(targets) != 1:
                    raise ValueError(f"{key}: bare pad anchor not on exposed metal")
                if any(
                    stencil[i].intersection(targets[0]).area > 0.0001
                    for i in paste_index.query(targets[0])
                ):
                    raise ValueError(f"{key}: paste intersects land. Check all paste anchors.")
                picks.append((None, targets[0]))
                continue
            if len(matched) != 1:
                raise ValueError(
                    f"{key}: expected one paste aperture at {probe}, got {len(matched)}. Check side, angle or pads_mm."
                )
            i = matched[0]
            picks.append((i, stencil[i]))
    else:
        w, h = obj["window_mm"]
        area = world(box(-w / 2, -h / 2, w / 2, h / 2), pos)
        picks = [
            (i, stencil[i])
            for i in sorted(paste_index.query(area).tolist())
            if area.covers(stencil[i].centroid)
        ]
        if "pins" not in obj and "apertures" not in obj:
            raise ValueError(key + ": set aperture count with window_mm")
    expected = obj.get("apertures", obj.get("pins", len(picks)))
    if not picks or len(picks) != expected:
        raise ValueError(
            f"{key}: expected {expected} openings, found {len(picks)}. Resolve split windows by count."
        )
    if (
        "pin1_xy" in obj
        and obj.get("check_pin1", True)
        and not any(p.distance(Point(*obj["pin1_xy"])) < 0.03 for _, p in picks)
    ):
        raise ValueError(f"{key}: CPL pad coordinate disagrees with identified lands")
    for i, p in picks:
        if i is None:
            continue
        if i in used:
            raise ValueError(f"Paste aperture {i} shared by {key} and {used[i]}")
        used[i] = key
    return picks


def map_finish(art, items, mode):
    # Tangent copper and mask boundaries can add zero-area lines to an overlay.
    # Keep every two-dimensional land, including tiny pads, and drop only edges.
    raw = (art["cu"] & art["mask"]) - art["holes"]

    # Bottom mirroring can remove Shapely's precision flag. Re-snapping a valid
    # MultiPolygon here would change its area, even when no lines were present.
    def polygons(geom):
        if geom.geom_type == "Polygon":
            yield geom
        elif geom.geom_type in ("MultiPolygon", "GeometryCollection"):
            for piece in geom.geoms:
                yield from polygons(piece)

    gold = (
        raw if raw.geom_type in ("Polygon", "MultiPolygon") else sh.MultiPolygon(list(polygons(raw)))
    )
    if abs(raw.area - gold.area) > 1e-7:
        raise ValueError("Lost metal area while extracting surface polygons")
    openings = g.parts(gold)
    stencil = sorted(
        g.parts(art["paste"]), key=lambda t: (round(t.centroid.x, 5), round(t.centroid.y, 5))
    )
    paste_index, finish_index = sh.STRtree(stencil), sh.STRtree(openings)
    used = {}
    picks = {}
    owners = {}
    dnp = []
    tinned_only = []
    for obj in items:
        ref = obj["ref"]
        if obj["state"] == "dnp":
            dnp.append(ref)
        if obj["state"] == "tinned_only":
            tinned_only.append(ref)
        if obj.get("mount", "smd") != "smd":
            raise ValueError(f"{ref}: use prepared mesh path for leaded / mixed joints")
        picks[ref] = assign(obj, stencil, openings, used, paste_index, finish_index)
        for i, t in picks[ref]:
            regions = [
                j
                for j in finish_index.query(t).tolist()
                if openings[j].intersection(t).area > max(0.000001, 0.002 * t.area)
            ]
            if len(regions) != 1:
                raise ValueError(f"{ref}: check registration, multiple or missing mask openings")
            j = regions[0]
            if t.intersection(openings[j]).area < 0.55 * t.area:
                raise ValueError(f"{ref}: paste mostly outside exposed metal")
            if i is None and j in owners:
                raise ValueError(f"{ref}: duplicate bare pad, verify DNP anchors")
            owners.setdefault(j, []).append((ref, t))
    if mode == "assembled" and len(used) != len(stencil):
        free = [
            (round(t.centroid.x, 4), round(t.centroid.y, 4))
            for i, t in enumerate(stencil)
            if i not in used
        ]
        raise ValueError(
            f"{len(free)} unmatched paste windows in face coordinates. Classify them explicitly: {free[:10]}"
        )
    wetted = []
    checks = []
    shared = []
    for j, parts in owners.items():
        visible = openings[j]
        fitted = [t for ref, t in parts if ref not in dnp]
        if fitted and len(fitted) != len(parts):
            raise ValueError("Conflicting mounted and DNP refs share a mask opening")
        if fitted:
            surface = visible
            # Only wet near component lands on shared openings, leave hand-wiring annuli and slots intact.
            outer = sh.Polygon(visible.exterior)
            if len(visible.interiors) > 0 or visible.area > 2.8 * sum(t.area for t in fitted):
                surface = surface & union([t.buffer(0.055, join_style=2) for t in fitted])
                shared.append(sorted({r for r, t in parts}))
            if surface.is_empty or not outer.covers(surface.representative_point()):
                raise ValueError("Bad shared mask split")
            wetted.append(surface)
        for ref, t in parts:
            checks.append((ref, t & visible))
    tin = union(wetted)
    bare = gold - tin
    if (
        (tin & bare).area > 0.0001
        or (tin & art["holes"]).area > 0.0001
        or (gold - (bare | tin)).area > 0.0001
    ):
        raise ValueError("Finish partition failed")
    metrics = []
    for ref, land in checks:
        target = bare if ref in dnp else tin
        fraction = (land & target).area / land.area
        if fraction < 0.998:
            raise ValueError("Coverage gap at " + ref)
        xy = list((land & target).representative_point().coords[0])
        metrics.append([ref, "gold" if ref in dnp else "wetting", xy, round(fraction, 7)])
    info = {
        "DNP": dnp,
        "tinned_only": tinned_only,
        "mask_checks": metrics,
        "finish": {
            "paste_windows": len(stencil),
            "matched_windows": len(used),
            "bare_positions": sum(r in dnp for r, _ in checks),
            "wetted_positions": sum(r not in dnp for r, _ in checks),
            "shared_openings": shared,
            "DNP_with_paste": {
                r: sum(i is not None for i, t in picks[r])
                for r in dnp
                if any(i is not None for i, t in picks[r])
            },
            "tin_mm2": round(tin.area, 6),
            "bare_mm2": round(bare.area, 6),
        },
    }
    return tin, bare, {o["ref"]: [local(t, o["at"]) for i, t in picks[o["ref"]]] for o in items}, info


def make_pcb(art, thick, tin, bare):
    board = art["board"]
    holes = art["holes"]
    brd = board - holes
    if not (0.1 <= thick <= 20):
        raise ValueError("Check thickness_mm or use the prepared mesh adapter")
    g.prism("FR4 laminate", "laminate", brd, -thick + 0.023, -0.028, 0.008, True)
    g.prism("selected surface", "maskdeep", brd, -0.031, -0.008, 0.003, True)
    g.prism("opposite surface", "maskdeep", brd, -thick + 0.003, -thick + 0.026, 0.004, True)
    g.prism(
        "conductors under mask",
        "resin",
        (art["cu"] - holes) - art["vias"],
        -0.012,
        0.011,
        0.004,
        True,
        0.0011,
    )
    g.prism("legend", "ink", art["silk"] - holes, 0.0125, 0.034, 0.004, True, 0.00055)
    plated = art["plated"]
    g.prism(
        "Plated barrel",
        "barrel",
        (plated - plated.buffer(-0.018)) & board,
        -thick + 0.006,
        0.022,
        0.002,
        True,
    )
    pits = []
    tris = []
    for h in g.parts(art["vias"]):
        x, y = h.centroid.coords[0]
        r = (h.area / math.pi) ** 0.5
        ang = np.arange(24) * 2 * math.pi / 24
        q = np.c_[np.cos(ang), np.sin(ang)] * r
        levels = [
            (0.001, -0.007),
            (0.35, -0.0067),
            (0.62, -0.005),
            (0.80, 0.0007),
            (0.93, 0.008),
            (1.0, 0.011),
            (1.05, 0.011),
        ]
        a = np.array(
            [
                g.ring(
                    q * f + [x, y],
                    z + 0.0009 * (np.sin(3 * ang + x) + 0.46 * np.cos(5 * ang - y)) * (1 - f),
                )
                for f, z in levels
            ]
        )
        k, l, _ = a.shape
        i = np.arange(l * (k - 1))
        j = (i + 1) % l + i // l * l
        tris.append(np.c_[i, i + l, j + l, j] + len(pits) * k * l)
        pits.append(a.reshape(-1, 3))
    if pits:
        g.sub("via tents", "resinpit", np.vstack(pits), np.vstack(tris), True, 0, 70)
    g.prism("finish", "gold", bare, 0.012, 0.021, 0.0023, True, 0.00048)
    if not tin.is_empty:
        g.prism("Wetted land perimeters", "wetting", tin, 0.0115, 0.0425, 0.008, True, 0.00047)
        key = g.G[-1][0]
        v = g.meshes[key + "v"]
        k = v[:, 2] > 0.04
        u, j = v[k, 0], v[k, 1]
        v[k, 2] += 0.00165 * np.sin(u * 17.45 + j * 5.4) + 0.00103 * np.cos(j * 15 + u * 1.5)


def make_part(o, lands, base, hashes):
    ref = o["ref"]
    x, y, a = o["at"]
    kind = o.get("kind")
    if o["state"] != "fitted":
        return
    if kind in ("capacitor", "resistor"):
        L, W, H = body(o)
        T = o.get("end_mm", PACKAGES.get(o.get("pkg"), (0, 0, 0, L * 0.19))[3])
        if kind == "resistor" and "end_mm" not in o:
            T = min(0.183, T)
        if not (0 < T < L / 2) or o.get("tone", 2) not in (1, 2, 3, 4):
            raise ValueError(ref + " check end_mm / tone")
        if len(lands) != 2:
            raise ValueError(ref + " needs two end lands")
        lands = sorted(lands, key=lambda t: t.centroid.x)
        if not (lands[0].centroid.x < 0 < lands[1].centroid.x) or any(
            abs(t.centroid.y) > 0.25 * W for t in lands
        ):
            raise ValueError(ref + " check pad axis")
        g.passive(ref, x, y, a, kind == "capacitor", (L, W, H, T), lands, int(o.get("tone", 2)))
        return
    if kind == "cad":
        from parts_cad import add_cad

        add_cad(o, base, hashes)
        for t in lands:
            g.prism(
                ref + ".attach",
                "solder",
                world(t, o["at"]),
                0.025,
                o.get("joint_z", 0.112),
                0.007,
                True,
            )
        return
    if kind == "crystal":
        # Ceramic carrier, seam and a brushed lid. Keep the surrounding fillets visible.
        w, d, h = body(o)
        if len(lands) != 4 or min(w, d) <= 0.6 or h <= 0.35:
            raise ValueError(ref + " needs a four-land ceramic crystal package")
        g.block(ref + ".base", "crystal", x, y, a, 0.100, w, d, h - 0.24, 0.09, 0.026)
        g.block(ref + ".seal", "seal", x, y, a, h - 0.15, w - 0.062, d - 0.062, 0.095, 0.16, 0.021)
        g.block(
            ref + ".lid", "brushed", x, y, a, h - 0.069, w - 0.246, d - 0.246, 0.168, 0.221, 0.045
        )
        for t in lands:
            px, py = [math.copysign(size * 0.36, v) for size, v in zip((w, d), t.centroid.coords[0])]
            xx, yy = g.apply2(px, py, x, y, a)
            g.block(
                ref + ".lug", "leadplate", xx, yy, a, 0.053, 0.266 * w, 0.26 * d, 0.18, 0.052, 0.015
            )
            g.solder_conn(ref, t, x, y, a, (px, py), 0.27 * w, 0.27 * d, 0, 0.16)
        if o.get("mark"):
            g.stamp(str(o["mark"]), x, y, h + 0.101, min(w, d) * 0.131, a, "laserMetal")
        return
    if kind not in ("qfn", "inductor"):
        raise ValueError(f"{ref}: provide calibrated CAD or use prepared geometry")
    w, d, h = body(o)
    if kind == "inductor":
        g.block(ref + ".mold", "magcore", x, y, a, 0.109, w, d, h, 0.109, 0.047)
        for t in lands:
            pos = math.copysign(w * 0.425, t.centroid.x)
            xx, yy = g.apply2(pos, 0, x, y, a)
            g.block(
                ref + ".electrode",
                "electrode",
                xx,
                yy,
                a,
                0.078,
                0.164 * w,
                0.9 * d,
                0.45 * h,
                0.03,
                0.019,
            )
            g.solder_conn(ref, t, x, y, a, (pos, 0), w * 0.165, 0.87 * d, 0, min(h * 0.36, 0.32))
        if o.get("mark"):
            g.stamp(str(o["mark"]), x, y, h + 0.113, o.get("mark_mm", min(w, d) * 0.13), a)
        return
    g.block(ref + ".epoxy", "epoxy", x, y, a, 0.105, w, d, h, 0.092, 0.032)
    if "pin1_xy" in o or "pin1_local" in o:
        pin = o.get("pin1_local") or list(local(Point(o["pin1_xy"]), o["at"]).coords[0])
        pt = [math.copysign(0.37 * k, p) for k, p in zip([w, d], pin)]
        xx, yy = g.apply2(*pt, x, y, a)
        g.dome(ref + ".index", "dot", xx, yy, 0.106 + h, 0.042 * min(w, d), 0.006)
    for t in lands:
        cx, cy = t.centroid.coords[0]
        if abs(cx) < 0.39 * w and abs(cy) < 0.39 * d:
            g.prism(ref + ".paddle", "solder", world(t, o["at"]), 0.022, 0.119, 0.006, True)
            continue
        l, b, r, u = t.bounds
        if abs(cx) / w > abs(cy) / d:
            pos = (math.copysign(w / 2 - 0.068, cx), cy)
            dx, dy = min(0.195, (r - l) * 0.57), (u - b) * 0.76
        else:
            pos = (cx, math.copysign(d / 2 - 0.068, cy))
            dx, dy = (r - l) * 0.76, min(0.195, (u - b) * 0.57)
        xx, yy = g.apply2(*pos, x, y, a)
        g.block(ref + ".pin", "stamped", xx, yy, a, 0.074, dx, dy, 0.114, 0.016, 0.009)
        g.solder_conn(ref, t, x, y, a, pos, dx, dy, 0, 0.136)
    if o.get("mark"):
        lines = str(o["mark"]).splitlines()
        size = o.get("mark_mm", min(w, d) * (0.088 if len(lines) > 2 else 0.108))
        for i, line in enumerate(lines):
            u, v = g.apply2(0, ((len(lines) - 1) * 0.5 - i) * size * 1.36, x, y, a)
            g.stamp(line, u, v, h + 0.109, size if i == 0 else size * 0.79, a)
