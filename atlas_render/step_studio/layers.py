"""Neutral bottom artwork conversion, CAD coordinates in millimeters. No material or light presets."""

import sys
import json
import re
import csv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camlib import geo
from zipfile import ZipFile
import shapely as sh
import numpy as np
from shapely.geometry import Point


def drill(z):
    holes = []
    v = []
    pth = []
    for n in z.namelist():
        if not n.endswith(".DRL"):
            continue
        text = z.read(n).decode()
        if "METRIC" not in text:
            raise ValueError("Only metric drill units supported")
        tools = {a: float(b) for a, b in re.findall(r"(T\d+)C([\d.]+)", text)}
        for l in text.splitlines():
            if l in tools:
                d = tools[l]
            if l.startswith("X"):
                hit = re.fullmatch(r"X(-?[\d.]+)Y(-?[\d.]+)", l)
                if hit is None:
                    raise ValueError("unsupported Excellon slot")
                x, y = map(float, hit.groups())
                holes.append(Point(x, y).buffer(d / 2, quad_segs=16))
                if "Via" in n:
                    v.append((x, y, d))
                elif "NPTH" not in n:
                    pth.append((x, y, d))
    return sh.union_all(holes), v, pth


def read(path):
    with path.open("r", encoding="utf-8-sig") as f:
        return {p["ref"]: p for p in csv.DictReader(f)}


def convert():
    a = np.load("raw.npz")
    desc = json.loads(Path("raw.json").read_bytes())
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
        outline = geo(z, "GKO")
        err = max(abs(x - y) for x, y in zip(outline.bounds, body.bounds))
        if err > 0.08:
            raise ValueError(f"Outline mismatch {err} mm")
        drills, via, pth = drill(z)
        gb, opening, paste, silk = [geo(z, t) for t in ("GBL", "GBS", "GBP", "GBO")]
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
    meta["paste_coverage"] = round(paste.intersection(pads).area / paste.area, 5)
    if meta["paste_coverage"] < 0.95:
        raise ValueError("paste registration failed")
    if Path("cpl.csv").exists():
        bom = read(Path("bom.csv"))
        cpl = read(Path("cpl.csv"))
        spec = json.loads(Path("parts.json").read_bytes())
        refs = {}
        dnps = []
        for ref, c in cpl.items():
            if c["side"] != "B" or ref not in bom:
                continue
            b = bom[ref]
            if "DNP" in b["fit"]:
                dnps.append(ref)
                continue
            if ref not in bounds:
                continue
            xy = np.array([float(c["x_mm"]), float(c["y_mm"])])
            dev = float(np.linalg.norm(np.mean(bounds[ref], axis=0)[:2] - xy))
            refs[ref] = dict(
                mpn=b["mpn"],
                package=b["package"],
                xy=xy.tolist(),
                deg=float(c["deg"]),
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
