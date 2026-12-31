"""Neutral bottom artwork conversion, CAD coordinates in millimeters. No material or light presets."""

import sys
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camlib import geo, drill_files
from reflow import finish
from step_finish import matte
from zipfile import ZipFile
import shapely as sh
import numpy as np
from shapely.geometry import Point


def coverage(paste, pads, slots):
    """Discount only registered plated slots, never circular vias or missing copper."""
    if paste.area <= 0:
        raise ValueError("钢网层为空，请检查板面或使用基础档")
    eligible = paste.difference(slots)
    if eligible.area <= 0:
        raise ValueError("钢网全部落在槽内，请检查坐标和单位")
    return (
        eligible.intersection(pads).area / eligible.area,
        paste.intersection(pads).area / paste.area,
        paste.area - eligible.area,
    )


def drill_number(raw, factor, fmt, zeros):
    if "." in raw or not raw.strip("+-0"):
        return float(raw) * factor
    if not fmt:
        raise ValueError("无法推断省零格式，需带小数点或明确 FILE_FORMAT 的钻孔")
    n, m = fmt
    digits = raw.lstrip("+-")
    if len(digits) > n + m or (len(digits) != n + m and not zeros):
        raise ValueError("钻孔坐标与 FILE_FORMAT 或省零设置不符")
    # In an Excellon header LZ means leading zeroes are present.
    if zeros == "LZ":
        digits = digits.ljust(n + m, "0")
    return (-1 if raw.startswith("-") else 1) * int(digits) * factor / (10**m)


def drill(z, *, conflicts=None):
    slots = []
    holes = []
    v = []
    pth = []
    for n in drill_files(z):
        name = Path(n).name.upper()
        text = z.read(n).decode("utf-8-sig").upper()
        d = None
        units = set(re.findall(r"^(METRIC|INCH)(?:,|\s*$)", text, re.M))
        if len(units) != 1:
            raise ValueError("钻孔文件须明确标示一种单位 METRIC 或 INCH")
        factor = 25.4 if "INCH" in units else 1.0
        if re.search(r"(?:^M7[12]|^G9[23]|^R\d)", text, re.M):
            raise ValueError("钻孔只支持同单位的绝对坐标")
        if "ICI,ON" in text or "G91" in text:
            raise ValueError("仅支持绝对坐标钻孔")
        formats = set(re.findall(r"^;[ \t]*FILE_FORMAT\s*=\s*([1-6]):([1-7])\s*$", text, re.M))
        modes = set(re.findall(r"^(?:METRIC|INCH),(LZ|TZ)\b", text, re.M))
        if len(formats) > 1 or len(modes) > 1:
            raise ValueError("钻孔文件中存在多种 FILE_FORMAT 或省零设置")
        fmt = tuple(map(int, formats.pop())) if formats else None
        zeros = next(iter(modes), None)
        # Non-plated drills still cut the substrate, but cannot take solder
        # or a copper cap. Match whole role tokens, never e.g. "depth.drl".
        roles = re.findall(r"(?<![A-Z0-9])(VIAS?|PTH)(?![A-Z0-9])", name)
        via_file = bool(roles and roles[-1].startswith("VIA"))
        functions = re.findall(r"^[ \t]*;[^\r\n]*?TF\.FILEFUNCTION,\s*([A-Z_-]+)", text, re.M)
        blocked = bool(
            re.search(r"(?<![A-Z0-9])(?:NPTH|NON[\s_-]*(?:PTH|PLATED))(?![A-Z0-9])", name)
            or any(f in ("NONPLATED", "NON_PLATED", "NON-PLATED", "NPTH") for f in functions)
        )
        plated = "via" if via_file else "pth"
        nonplated = blocked
        kind = plated if not blocked and (roles or "PLATED" in functions) else "other"
        tool_types = {}
        tools = {}
        pending = kind
        x = y = None
        # Header TYPE records scope tool definitions. Only a TYPE record in
        # the coordinate section may further restrict hits on a selected tool.
        in_body = suppress_hits = False
        for row in text.splitlines():
            l = row.strip()
            if l in ("%", "M95"):
                in_body = True
            if header := re.match(r";\s*TYPE\s*=\s*(.*)", l):
                nonplated = blocked or header[1].strip() != "PLATED"
                if in_body:
                    suppress_hits = nonplated
                kind = "other" if nonplated else plated
                pending = kind
            if "TA.APERFUNCTION," in l:
                attr = re.sub(r"[ _-]", "", l.split("TA.APERFUNCTION,", 1)[1])
                if nonplated or any(k in attr for k in ("NONPLATED", "NPTH", "MECHANICALDRILL")):
                    pending = "other"
                elif "VIADRILL" in attr:
                    pending = "via"
                elif "COMPONENTDRILL" in attr:
                    pending = "pth" if "PLATED" in attr or kind == "pth" else "other"
                elif "PLATED" in attr:
                    pending = plated
                else:
                    pending = kind
            if definition := re.fullmatch(r"T(\d+)(?:[FS]\d+)*C(\d*\.\d+)(?:[FS]\d+)*", l):
                key = int(definition[1])
                if key in tools:
                    raise ValueError("钻孔刀具号重复 " + name)
                tools[key] = float(definition[2]) * factor
                tool_types[key] = pending
                pending = kind
            elif re.fullmatch(r"T\d+", l):
                in_body = True
                tool = int(l[1:])
                d = tools.get(tool)
                selected_kind = tool_types.get(tool, kind)
            if re.match(r"(?:G0?[123]|M15|M16|G0?0[XY])", l):
                raise ValueError("钻槽请导出 G85，暂不支持路径指令 " + name)
            if l.startswith(("X", "Y")):
                hole_type = "other" if suppress_hits or d is None else selected_kind
                if d is None or d <= 0:
                    raise ValueError("钻孔坐标缺少有效刀具 " + name)
                hit = re.fullmatch(
                    r"(?:X([+-]?[\d.]+))?(?:Y([+-]?[\d.]+))?(?:G85X([+-]?[\d.]+)Y([+-]?[\d.]+))?", l
                )
                if not hit:
                    raise ValueError("无法解析钻孔坐标或 G85 槽 " + name)
                a, b, u, w = [
                    None if q is None else drill_number(q, factor, fmt, zeros) for q in hit.groups()
                ]
                if a is not None:
                    x = a
                if b is not None:
                    y = b
                if x is None or y is None:
                    raise ValueError("钻孔的第一组坐标须同时包含 X 和 Y")
                if u is not None:
                    hole = sh.LineString([(x, y), (u, w)]).buffer(d / 2, quad_segs=16)
                    holes.append(hole)
                    if hole_type == "pth":
                        slots.append(hole)
                    x, y = u, w
                    continue
                holes.append(Point(x, y).buffer(d / 2, quad_segs=16))
                if hole_type == "via":
                    v.append((x, y, d))
                elif hole_type == "pth":
                    pth.append((x, y, d))
    if conflicts is not None and holes and (v or pth):
        # Overlapping round drills can be listed twice with contradictory
        # functions, or a slot can cross a nominal via. Do not fill either.
        index = sh.STRtree(holes)
        for x, y, d in v + pth:
            if len(index.query(Point(x, y), predicate="dwithin", distance=d * 0.5 - 1e-6)) > 1:
                conflicts.add((x, y, d))
    return sh.union_all(holes), v, pth, sh.union_all(slots)


def film_mesh(key, polygon, height, stepped):
    """Single-sided previews and closed volumes share one winding convention."""
    if __package__:
        from ..engine.solid import prism
    else:
        from solid import prism
    from shapely.affinity import scale

    face = scale(polygon, xfact=-1, origin=(0, 0))
    eps = {"copper": 0.0011, "silk": 0.00055, "gold": 0.00048, "paste": 0.00047}
    depth = {"silk": 0.0215, "gold": 0.009, "copper": 0.023, "paste": 0.031}
    geometry = []

    def collect(key, role, verts, faces, *_):
        geometry.append((verts.astype("f4"), faces.astype("i4")))

    if not face.is_empty:
        prism(
            key,
            key,
            face,
            height - (depth[key] if stepped else 0),
            height,
            eps=eps[key] if stepped else 0.001,
            emit=collect,
        )
    if not geometry:
        return np.empty((0, 3), dtype="f4"), np.empty((0, 3), dtype="i4")
    verts, faces = geometry[0]
    if stepped and key == "paste":
        # Ripple just the upper surface. The underside seats flat against metal.
        keep = verts[:, 2] > height - 0.0001
        x, y = verts[keep, :2].T
        verts[keep, 2] += 0.00165 * np.sin(x * 17.45 + y * 5.4) + 0.00103 * np.cos(y * 15 + x * 1.5)
    return verts, faces


def via_relief(out, via, mask, outline, *, fine=True):
    """Drape a shallow resist film only where the actual opening allows it.

    CAM xy is reflected once, after the clips. A nearby pad touching an edge
    of the via cannot turn the entire tent into a dark, fully exposed bore.
    """
    if __package__:
        from .packages import trim_mesh
    else:
        from packages import trim_mesh
    n = 24
    angle = np.arange(n) * 2 * np.pi / n
    unit = np.column_stack((np.cos(angle), np.sin(angle)))
    levels = (
        [(0.35, -0.0067), (0.62, -0.005), (0.80, 0.0007), (0.93, 0.008), (1.0, 0.011), (1.05, 0.011)]
        if fine
        else [(1.05, 0.010)]
    )
    indices = []
    for j in range(len(levels)):
        for k in range(n):
            a = 1 + n * j + k
            b = 1 + n * j + (k + 1) % n
            if j:
                indices.extend([(a - n, a, b), (a - n, b, b - n)])
            else:
                indices.append((0, a, b))
    faces = np.asarray(indices, dtype=np.int32)
    vv, ff = [], []
    total = 0
    counts = {"covered": 0, "partial": 0, "open": 0}
    sh.prepare(mask)
    sh.prepare(outline)
    for x, y, diameter in via:
        radius = 0.5 * diameter
        bore = Point(x, y).buffer(radius, quad_segs=16)
        if mask.covers(bore) or not outline.covers(bore):
            counts["open"] += 1
            continue
        noise = 0.0009 * (np.sin(3 * angle - x) + 0.46 * np.cos(5 * angle - y))
        rings = [np.c_[unit * (radius * r) + [x, y], z + noise * (1.0 - r)] for r, z in levels]
        v = np.vstack([[x, y, -0.007 if fine else 0.005], *rings])
        f = faces
        disk = Point(x, y).buffer(1.06 * radius, quad_segs=16)
        status = "covered"
        if mask.intersects(disk) or not outline.covers(disk):
            # Clip the full flank, including the rim that overlaps the copper.
            piece = disk.intersection(outline).difference(mask)
            result = trim_mesh(v, f, piece) if not piece.is_empty else None
            if not result:
                counts["open"] += 1
                continue
            v, f = result
            if mask.intersection(bore).area > 1e-7:
                status = "partial"
        counts[status] += 1
        v[:, 0] *= -1
        vv.append(v)
        ff.append(f[:, ::-1] + total)
        total += len(v)
    if vv:
        out["tentv"] = np.vstack(vv).astype("f4")
        out["tentf"] = np.vstack(ff).astype("i4")
    return counts


def substrate(out, desc, arrays, body, outline, drills, via):
    """Reconstruct only a planar extrusion with matching native and CAM outlines.

    The STEP exporter often represents tented vias by a continuous surface.
    Remove those circles from both sides of the comparison; any other missing
    cutout, different board contour or irregular stack keeps the native body.
    """
    pieces = [p for p in desc["parts"] if p["names"][1].split("~", 1)[0] == "Board"]
    if len(pieces) != 1 or outline.geom_type != "Polygon":
        return
    points = arrays[pieces[0]["key"] + "v"]
    depth = float(points[:, 2].max())
    if (
        not 0.20 <= depth <= 8
        or not np.logical_or(abs(points[:, 2]) < 1e-5, abs(points[:, 2] - depth) < 1e-5).all()
    ):
        return
    via_openings = sh.union_all([Point(x, y).buffer(d / 2, quad_segs=16) for x, y, d in via])
    target = outline.difference(drills)
    if target.geom_type != "Polygon" or target.is_empty:
        return
    tolerance = 0.025
    if (
        target.difference(body.buffer(tolerance, quad_segs=4)).area > 1e-6
        or body.difference(target.buffer(tolerance, quad_segs=4)).difference(via_openings).area > 1e-6
    ):
        return
    # Keep all drilled walls, even below the small caps over tented vias.
    from shapely.affinity import scale

    if __package__:
        from ..engine.solid import prism
    else:
        from solid import prism
    geometry = scale(target, xfact=-1, origin=(0, 0))

    def surface(key, role, v, f, *_):
        out[key + "v"] = v.astype("f4")
        out[key + "f"] = f.astype("i4")

    prism("substrate", "laminate", geometry, -depth + 0.028, -0.028, emit=surface)
    if "substratev" not in out:
        return
    return dict(
        thickness_mm=round(depth, 6),
        registration_limit_mm=tolerance,
        through_cutouts=len(target.interiors),
        via_drills=len(via),
    )


def laminate_face(triangles):
    # Mesh edges already have coincident vertices. Rounding during a cascaded
    # union can turn a long shared edge into a slit that bisects a solder pad.
    return sh.union_all(sh.polygons(np.asarray(triangles, dtype="f8")))


def convert():
    a = np.load("raw.npz")
    desc = json.loads(Path("raw.json").read_bytes())
    top = desc.get("top", False)

    def orient(g):
        from shapely.affinity import scale

        return scale(g, xfact=-1, origin=(0, 0)) if top else g

    bounds = {}
    slices = []
    for p in desc["parts"]:
        ref = p["names"][1].split("~")[0]
        if ref == "Board":
            k = p["key"]
            v = a[k + "v"]
            f = a[k + "f"]
            tri = v[f[np.max(abs(v[:, 2][f]), axis=1) < 0.00001], :2]
            if len(tri):
                slices.append(laminate_face(tri))
        elif p["lo"][2] < -0.01:
            curr = bounds.setdefault(ref, [p["lo"], p["hi"]])
            curr[0] = np.minimum(curr[0], p["lo"]).tolist()
            curr[1] = np.maximum(curr[1], p["hi"]).tolist()
    body = sh.union_all(slices).buffer(0)
    out = {}
    meta = {"bounds": bounds}
    with ZipFile("fab.zip") as z:
        # GKO stroke width is not part of the routed dimensions.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
        from fab import outline as routed_outline, gg, MM
        from camlib import grab

        layer = gg.GerberFile.from_string(z.read(grab(z, "GKO")).decode("utf8"))
        outline = orient(routed_outline([p for o in layer.objects for p in o.to_primitives(MM)]))
        err = max(abs(x - y) for x, y in zip(outline.bounds, body.bounds))
        if err > 0.08:
            raise ValueError(f"板框中心线和 STEP 边界偏差 {err} mm")
        conflicts = set()
        drills, via, pth, slots = drill(z, conflicts=conflicts)
        if top:
            drills = orient(drills)
            via, pth = ([(-x, y, d) for x, y, d in rows] for rows in (via, pth))
            conflicts = {(-x, y, d) for x, y, d in conflicts}
        if conflicts:
            pth = [row for row in pth if row not in conflicts]
        layers = ("GTL", "GTS", "GTP", "GTO") if top else ("GBL", "GBS", "GBP", "GBO")
        gb, opening, paste, silk = [orient(geo(z, t)) for t in layers]
    meta.update(
        edge_delta_mm=err,
        via=via,
        pth=pth,
        areas={},
        outside_copper=round(gb.difference(body.buffer(0.06).union(drills.buffer(0.06))).area, 4),
    )
    valid = body.difference(drills)
    pads = gb.intersection(opening).intersection(valid)
    from process import resolve

    spec = json.loads(Path("tables.json").read_bytes()) if Path("tables.json").exists() else {}
    finish_plan = resolve(
        spec.get("process", {}), via, top, outline, gb, opening, pads, conflicts=conflicts
    )
    if spec and via:
        treatments = {tuple(ev["xy_mm"]): ev["finish"] for ev in finish_plan["events"]}
        meta["via_in_pad"] = []
        sh.prepare(paste)
        sh.prepare(opening)
        for x, y, d in via:
            if sh.contains_xy(paste, x, y) and sh.contains_xy(opening, x, y):
                pt = (-x if top else x, y)
                meta["via_in_pad"].append(
                    dict(xy_mm=pt, diameter_mm=d, finish=treatments.get(pt, "auto"))
                )
    pb = sh.get_parts(paste)
    meta["pads"] = [list(g.bounds) for g in pb if g.area > 0.001]
    slot_mask = orient(slots)
    ratio, raw_ratio, excluded = coverage(paste, pads, slot_mask)
    if finish_plan["events"]:
        meta["via_finishes"] = finish_plan["events"]
        meta["original_paste_overlap"] = round(ratio, 5)
        pads = finish_plan["pads"]
        ratio = coverage(paste, pads, slot_mask)[0]
        plugs = finish_plan["plug"]
        if not plugs.is_empty:
            out["plugv"], out["plugf"] = film_mesh("copper", plugs, 0.011, True)
    meta.update(
        paste_coverage=round(ratio, 5),
        raw_overlap=round(raw_ratio, 5),
        plated_slot_paste_mm2=round(excluded, 6),
    )
    if ratio < 0.95:
        raise ValueError(
            f"锡膏与开窗内铜面重合率 {meta['paste_coverage']:.2%}，要求至少 95%。请核查钢网、孔位、板面和版次"
        )
    if spec:
        bom, cpl = spec["bom"], spec["cpl"]
        refs = {}
        dnps = sorted(
            k
            for k, b in bom.items()
            if b["fit"] == "DNP"
            and cpl.get(k, {}).get("side", "T" if top else "B") == ("T" if top else "B")
        )
        for ref in bounds:
            c = cpl[ref.upper()]
            b = bom[ref.upper()]
            xy = np.array([float(c["x_mm"]), float(c["y_mm"])])
            if top:
                xy[0] *= -1
            dev = float(np.linalg.norm(np.mean(bounds[ref], axis=0)[:2] - xy))
            refs[ref] = dict(
                mpn=b["mpn"],
                package=b["package"],
                xy=xy.tolist(),
                deg=float(c["deg"]) * (-1 if top else 1) if c["deg"] is not None else None,
                offset=round(dev, 4),
            )
        meta.update(refs=refs, dnp=dnps, marks=spec["marks"], print_style=spec.get("print_style", {}))
        meta["warm_contacts"] = spec.get("warm_contacts", [])
    visual_paste = pads.intersection(paste)
    if spec or desc.get("unpopulated"):
        bodies, through_joints = [], []
        visual_paste, joints, lifts, report = finish(
            pads,
            paste,
            meta,
            desc,
            a,
            spec,
            matte,
            bodies=bodies,
            silk=silk,
            through_joints=through_joints,
        )
        meta["reflow"] = report
        if spec:
            Path("reflow.json").write_text(
                json.dumps(dict(joints=joints, lifts=lifts, bodies=bodies, through=through_joints)),
                "utf8",
            )
    stepped = bool(spec)
    if stepped:
        board = substrate(out, desc, a, body, outline, drills, via)
        if board:
            meta["substrate"] = board
            meta["drill_walls"] = via
            valid = outline.difference(drills)
    meta["via_mask"] = via_relief(
        out, finish_plan["relief"], finish_plan["mask"], outline, fine=stepped
    )
    if not finish_plan["caps"].is_empty:
        valid = valid.union(finish_plan["caps"])
        gb = gb.union(finish_plan["caps"])
    for event in finish_plan["events"]:
        if event["finish"] in ("ink-plugged", "copper-capped"):
            key = event["finish"]
            meta["via_mask"][key] = meta["via_mask"].get(key, 0) + 1
    legend = silk.intersection(valid).difference(opening)
    if stepped:
        meta["barrels"] = [
            (x, y, d)
            for x, y, d in sorted(set(pth) - set(via))
            if d > 0.08
            and body.distance(Point(x, y)) > d * 0.39
            and pads.intersection(Point(x, y).buffer(d * 0.59)).area > 0.12 * d * d
        ]
        if via:
            caps = sh.union_all([Point(x, y).buffer(d * 0.51) for x, y, d in via])
            legend = silk.intersection(valid.union(caps).intersection(outline)).difference(opening)
        if spec.get("auto_indices"):
            from mark_layout import square_centres

            meta["legend_squares"] = square_centres(legend)
    for key, g, h in [
        ("copper", gb.difference(opening).intersection(valid), 0.011 if stepped else 0.004),
        ("gold", pads, 0.021 if stepped else 0.007),
        ("silk", legend, 0.034 if stepped else 0.016),
        ("paste", visual_paste, 0.0425 if stepped else 0.013),
    ]:
        out[key + "v"], out[key + "f"] = film_mesh(key, g, h, stepped)
        meta["areas"][key] = round(g.area, 3)
    if "reflow" in meta:
        meta["areas"]["paste"] = round(meta["reflow"]["original_stencil_mm2"], 3)
    np.savez("films.npz", **out)
    Path("films.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf8")
    print(
        "CAM", len(bounds), meta["areas"], meta["paste_coverage"], meta["outside_copper"], flush=True
    )


if __name__ == "__main__":
    convert()
