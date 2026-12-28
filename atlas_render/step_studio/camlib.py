def grab(z, s):
    return next(f for f in z.namelist() if f.upper().endswith("." + s))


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
        for prim in o.to_primitives():
            if prim.polarity_dark != prev:
                t = sh.union_all(shapes, grid_size=0.0001)
                g = g.union(t) if prev else g.difference(t)
                shapes = []
                prev = prim.polarity_dark
            shapes.append(convert(prim))
    t = sh.union_all(shapes, grid_size=0.0001)
    return g.union(t) if prev else g.difference(t)
