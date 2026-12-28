"""Neutral bottom artwork conversion, CAD coordinates in millimeters. No material or light presets."""

import sys
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camlib import geo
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
    return (eligible.intersection(pads).area / eligible.area,
            paste.intersection(pads).area / paste.area, paste.area - eligible.area)


def drill(z):
    slots = []
    holes = []
    v = []
    pth = []
    for n in z.namelist():
        if not n.upper().endswith(".DRL"):
            continue
        text = z.read(n).decode()
        if "METRIC" not in text:
            raise ValueError("Only metric drill units supported")
        if "ICI,ON" in text or "G91" in text:
            raise ValueError("仅支持绝对坐标钻孔")
        tools = {a: float(b) for a, b in re.findall(r"(T\d+)C([\d.]+)", text)}
        for l in text.splitlines():
            if l in tools:
                d = tools[l]
            if l.startswith("X"):
                hit = re.fullmatch(r"X(-?[\d.]+)Y(-?[\d.]+)", l)
                if hit is None:
                    slot = re.fullmatch(r"X(-?[\d.]+)Y(-?[\d.]+)G85X(-?[\d.]+)Y(-?[\d.]+)",l)
                    if not slot:
                        raise ValueError("无法解析钻槽，请使用公制 G85")
                    x,y,u,w=map(float,slot.groups())
                    hole = sh.LineString([(x,y),(u,w)]).buffer(d/2,quad_segs=16)
                    holes.append(hole)
                    if Path(n).name.upper() == "DRILL_PTH_THROUGH.DRL":
                        slots.append(hole)
                    continue
                x, y = map(float, hit.groups())
                holes.append(Point(x, y).buffer(d / 2, quad_segs=16))
                if "Via" in n:
                    v.append((x, y, d))
                elif "NPTH" not in n:
                    pth.append((x, y, d))
    return sh.union_all(holes), v, pth, sh.union_all(slots)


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
                slices.append(sh.union_all(sh.polygons(tri.astype("f8")), grid_size=0.0001))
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
        drills, via, pth, slots = drill(z)
        if top:
            drills = orient(drills)
            via, pth = ([(-x,y,d) for x,y,d in rows] for rows in (via,pth))
        layers = ("GTL","GTS","GTP","GTO") if top else ("GBL","GBS","GBP","GBO")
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
    pb = sh.get_parts(paste)
    meta["pads"] = [list(g.bounds) for g in pb if g.area > 0.001]
    ratio, raw_ratio, excluded = coverage(paste, pads, orient(slots))
    meta.update(paste_coverage=round(ratio, 5), raw_overlap=round(raw_ratio, 5),
                plated_slot_paste_mm2=round(excluded, 6))
    if ratio < 0.95:
        raise ValueError(f"锡膏与开窗内铜面重合率 {meta['paste_coverage']:.2%}，要求至少 95%。请核查钢网、孔位、板面和版次")
    if Path("tables.json").exists():
        spec=json.loads(Path("tables.json").read_bytes())
        bom,cpl=spec['bom'],spec['cpl']
        refs={}
        dnps=sorted(k for k,b in bom.items() if b["fit"]=="DNP" and cpl.get(k,{}).get("side","T" if top else "B")==("T" if top else "B"))
        for ref in bounds:
            c=cpl[ref.upper()]
            b=bom[ref.upper()]
            xy = np.array([float(c["x_mm"]), float(c["y_mm"])])
            if top: xy[0] *= -1
            dev = float(np.linalg.norm(np.mean(bounds[ref], axis=0)[:2] - xy))
            refs[ref] = dict(
                mpn=b["mpn"],
                package=b["package"],
                xy=xy.tolist(),
                deg=float(c["deg"]) * (-1 if top else 1),
                offset=round(dev, 4),
            )
        meta.update(refs=refs, dnp=dnps, marks=spec["marks"])
    for key, g, h in [
        ("copper", gb.difference(opening).intersection(valid), 0.004),
        ("gold", pads, 0.007),
        ("silk", silk.intersection(valid).difference(opening), 0.016),
        ("paste", pads.intersection(paste), 0.013),
    ]:
        g = sh.set_precision(g, 0.0002).simplify(0.001)
        triangles = sh.get_parts(sh.constrained_delaunay_triangles(g))
        xy = (
            sh.get_coordinates(sh.orient_polygons(triangles))
            .reshape(-1, 4, 2)[:, :3, :]
            .reshape(-1, 2)
        )
        xy[:, 0] *= -1
        v, ix = np.unique(xy, axis=0, return_inverse=True)
        out[key + "v"] = np.column_stack((v, np.full(len(v), h))).astype("f4")
        out[key + "f"] = ix.reshape(-1, 3)[:, ::-1].astype("i4")
        meta["areas"][key] = round(g.area, 3)
    np.savez("films.npz", **out)
    Path("films.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf8")
    print(
        "CAM", len(bounds), meta["areas"], meta["paste_coverage"], meta["outside_copper"], flush=True
    )


if __name__ == "__main__":
    convert()
