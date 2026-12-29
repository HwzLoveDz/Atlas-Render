"""Resolve PCB films by unambiguous filenames. Coordinates are always in mm."""

import re
from gerbonara.utils import MM

# Match only a final, complete layer token. A fabrication drawing, an internal
# plane or a similarly named backup must not be used as copper or board outline.
NAMES = {
    "GTL": ("F_CU",),
    "GBL": ("B_CU",),
    "GTP": ("F_PASTE",),
    "GBP": ("B_PASTE",),
    "GTS": ("F_MASK",),
    "GBS": ("B_MASK",),
    "GTO": ("F_SILKSCREEN", "F_SILKS"),
    "GBO": ("B_SILKSCREEN", "B_SILKS"),
    "GKO": ("EDGE_CUTS",),
}


def matches(z, s):
    suffix = tuple("." + x for x in (("GKO", "GM1", "GML", "GM") if s == "GKO" else (s,)))
    candidates = []
    for path in z.namelist():
        name = path.upper().replace("\\", "/").rsplit("/", 1)[-1]
        if name.startswith("._"):
            continue
        if name.endswith(suffix) or (
            name.endswith(".GBR")
            and any(
                re.search(r"(?:^|[-_. ])" + layer + r"\.GBR$", name) for layer in NAMES.get(s, ())
            )
        ):
            candidates.append(path)
    if s == "GKO" and len(candidates) == 2:
        # In an Altium pair .GM contains the generated board outline. The
        # numbered mechanical layer may include text or dimension strokes.
        indexed = {p.upper(): p for p in candidates}
        for k, file in indexed.items():
            if k.endswith(".GM") and k + "1" in indexed:
                if all(
                    b"TF.GenerationSoftware,Altium Limited,Altium Designer" in z.read(q)[:256]
                    for q in candidates
                ):
                    return [file]
    return candidates


def grab(z, s):
    candidates = matches(z, s)
    if len(candidates) != 1:
        raise ValueError(f"Gerber 需要且只能有一份 .{s}，实际 {len(candidates)}")
    return candidates[0]


SIDES = {"top": ("GTL", "GTS", "GTO", "GTP"), "bottom": ("GBL", "GBS", "GBO", "GBP")}


def available_sides(z):
    return [s for s, layers in SIDES.items() if all(matches(z, key) for key in layers)]


def drill_files(z):
    for name in z.namelist():
        if name.upper().endswith(".DRL"):
            yield name
        elif name.upper().endswith((".TXT", ".XLN", ".EXC")):
            # Altium uses TXT for both NC drills and text reports. Recognize
            # the Excellon header instead of parsing every text attachment.
            with z.open(name) as f:
                prefix = f.read(128).removeprefix(b"\xef\xbb\xbf").strip().upper()
            if re.match(rb"M48(?:\s|$)", prefix):
                yield name


def check_layers(z, requested):
    if requested == "auto":
        available = available_sides(z)
        requested = (
            available[0]
            if len(available) == 1
            else "bottom"
            if "bottom" in available or not matches(z, "GTL")
            else "top"
        )
    layers = {s: grab(z, s) for s in (*SIDES[requested], "GKO")}
    if not any(drill_files(z)):
        raise ValueError("缺少钻孔 DRL 或带 M48 文件头的 Excellon 钻孔文件")
    return requested, layers


def geo(z, s):
    return layer(z, grab(z, s))


import shapely as sh
import gerbonara as gg
from gerbonara.utils import approximate_arc
from gerbonara import graphic_primitives as gp
from shapely.geometry import Point, LineString, Polygon, box
from shapely.affinity import rotate


def convert(g):
    if isinstance(g, gp.Rectangle):
        return rotate(
            box(g.x - g.w / 2, g.y - g.h / 2, g.x + g.w / 2, g.y + g.h / 2),
            g.rotation,
            use_radians=True,
        )
    if isinstance(g, gp.Circle):
        return Point(g.x, g.y).buffer(g.r, quad_segs=14)
    if isinstance(g, gp.ArcPoly):
        if any(g.arc_centers):
            a = []
            for p, q, (cw, center) in g.segments:
                if cw is None:
                    a.extend([p, q])
                else:
                    a.extend(approximate_arc(*center, *p, *q, cw, max_error=0.0006))
        else:
            a = g.outline
        return Polygon(a).buffer(0) if len(a) >= 3 else Polygon()
    if isinstance(g, gp.Arc):
        pts = list(approximate_arc(g.cx, g.cy, g.x1, g.y1, g.x2, g.y2, g.clockwise, max_error=0.0006))
    else:
        pts = [(g.x1, g.y1), (g.x2, g.y2)]
    return LineString(pts).buffer(g.width / 2, quad_segs=10)


def layer(z, f):
    gb = gg.GerberFile.from_string(z.read(f).decode("utf8"))
    g = Polygon()
    shapes = []
    prev = True
    for o in gb.objects:
        for prim in o.to_primitives(unit=MM):
            if prim.polarity_dark != prev:
                t = sh.union_all(shapes, grid_size=0.0001)
                g = g.union(t) if prev else g.difference(t)
                shapes = []
                prev = prim.polarity_dark
            shapes.append(convert(prim))
    t = sh.union_all(shapes, grid_size=0.0001)
    return g.union(t) if prev else g.difference(t)
