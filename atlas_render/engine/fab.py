"""Read one board face, without extracting ZIP members or assuming layer order."""

import hashlib
import math
import re
import warnings
import zipfile
from pathlib import Path

import gerbonara as gg
import shapely as sh
from gerbonara import graphic_primitives as gp
from gerbonara.utils import MM, approximate_arc
from shapely import LineString, Point, Polygon, box
from shapely.affinity import rotate, scale


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def curve(p):
    if isinstance(p, gp.Arc):
        return list(
            approximate_arc(p.cx, p.cy, p.x1, p.y1, p.x2, p.y2, p.clockwise, max_error=0.0006)
        )
    if isinstance(p, gp.Line):
        return [(p.x1, p.y1), (p.x2, p.y2)]
    raise ValueError(
        f"Unsupported outline primitive {type(p).__name__}. Supply a clean outline polygon."
    )


def region(p):
    if isinstance(p, gp.Rectangle):
        return rotate(
            box(p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2),
            p.rotation,
            use_radians=True,
        )
    if isinstance(p, gp.Circle):
        return Point(p.x, p.y).buffer(p.r, quad_segs=18)
    if isinstance(p, gp.ArcPoly):
        xy = []
        if any(p.arc_centers):
            for a, b, (cw, center) in p.segments:
                xy.extend(
                    [a, b] if cw is None else approximate_arc(*center, *a, *b, cw, max_error=0.0006)
                )
        else:
            xy = p.outline
        if len(xy) < 3:
            raise ValueError("Degenerate Gerber region")
        return Polygon(xy).buffer(0)
    pts = curve(p)
    if p.width <= 0:
        raise ValueError("Zero-width line in an area layer")
    if len(set(pts)) == 1:
        return Point(pts[0]).buffer(p.width / 2, quad_segs=14)
    return LineString(pts).buffer(p.width / 2, quad_segs=14)


def union(seq):
    return sh.union_all(seq, grid_size=0.00005) if len(seq) else Polygon()


def artwork(primitives):
    # Gerber polarity is sequential. A dark flash can fill an earlier clear region.
    result = Polygon()
    batch = []
    dark = True
    for p in primitives:
        if bool(p.polarity_dark) != dark:
            result = result.union(union(batch)) if dark else result.difference(union(batch))
            dark = bool(p.polarity_dark)
            batch = []
        batch.append(region(p))
    return result.union(union(batch)) if dark else result.difference(union(batch))


def outline(primitives):
    # Use the routed centre line, including internal slots. Never promote a bounding box to an outline.
    lines = []
    anchors = {}

    def snap(x, y):
        ix, iy = round(x / 0.002), round(y / 0.002)
        for i in range(ix - 1, ix + 2):
            for j in range(iy - 1, iy + 2):
                v = anchors.get((i, j))
                if v and math.dist(v, (x, y)) < 0.0019:
                    return v
        anchors[ix, iy] = (x, y)
        return x, y

    for p in primitives:
        if not p.polarity_dark:
            raise ValueError("Check outline polarity or use outline_mm")
        q = curve(p)
        q[0] = snap(*q[0])
        q[-1] = snap(*q[-1])
        if len(set(q)) >= 2:
            lines.append(LineString(q))
    polygons, cuts, dangles, invalid = sh.polygonize_full(lines)
    if polygons.is_empty or cuts.length + dangles.length + invalid.length > 0.002:
        raise ValueError(
            "Open, routed, duplicated or ambiguous outline. Correct the adapter or set outline_mm and cutouts_mm."
        )
    board = Polygon()
    for poly in sh.get_parts(polygons):
        board = board.symmetric_difference(Polygon(poly.exterior))
    if board.is_empty or not board.is_valid or board.geom_type != "Polygon":
        raise ValueError("Need a single verified board contour. Select a board explicitly.")
    return board


def layers(cfg, base):
    archive = (base / cfg["gerber"]).resolve()
    selected = {}
    messages = []

    def face(g):
        return scale(g, -1, 1, origin=(0, 0)) if cfg["side"] == "bottom" else g

    with zipfile.ZipFile(archive) as z, warnings.catch_warnings(record=True) as warns:
        all_files = [f for f in z.infolist() if not f.is_dir()]

        def read(role, ext=None, optional=False):
            given = cfg.get("layers", {}).get(role, "*")
            if given is None and optional:
                selected[role] = None
                return []
            matches = [
                f
                for f in all_files
                if (f.filename == given if given != "*" else f.filename.lower().endswith("." + ext))
            ]
            if not matches and optional and given == "*":
                selected[role] = None
                return []
            if len(matches) != 1:
                raise ValueError(
                    f"{role}: expected one layer, got {len(matches)}. Specify layers.{role} by exact ZIP member name."
                )
            entry = matches[0]
            if entry.file_size > 128 * 1024**2:
                raise ValueError("Layer exceeds memory limit, adapt it separately.")
            selected[role] = entry.filename
            text = z.read(entry).decode(cfg.get("encoding", "utf-8-sig"))
            if role.startswith("drill") and "G85" in text:
                text = expand_slots(text)
            f = (
                gg.ExcellonFile.from_string(text)
                if role.startswith("drill")
                else gg.GerberFile.from_string(text)
            )
            return [p for obj in f.objects for p in obj.to_primitives(MM)]

        if "outline_mm" in cfg:
            board = Polygon(cfg["outline_mm"], cfg.get("cutouts_mm", []))
            if not board.is_valid or board.is_empty:
                raise ValueError("Invalid outline_mm or cutouts")
        else:
            board = outline(read("outline", "gko"))
        prefix = "gt" if cfg["side"] == "top" else "gb"
        cu = artwork(read("copper", prefix + "l")) & board
        mask = artwork(read("mask", prefix + "s")) & board
        silk = artwork(read("silk", prefix + "o", True)) & board
        paste = artwork(read("paste", prefix + "p", True)) & board
        if cfg.get("mask_polarity", "openings") == "covered":
            mask = board - mask
        elif cfg.get("mask_polarity", "openings") != "openings":
            raise ValueError("Unknown mask polarity")
        if cu.is_empty or (mask.area > board.area * 0.8 and not cfg.get("large_opening_checked")):
            raise ValueError("Check copper registration and solder mask polarity.")
        if not selected["silk"]:
            messages.append("No silkscreen layer supplied on selected face.")
        drill_roles = cfg.get("drills")
        if drill_roles is None:
            lookup = {
                "drill_pth_through.drl": "plated",
                "drill_npth_through.drl": "nonplated",
                "drill_pth_through_via.drl": "vias",
            }
            drill_roles = {}
            for f in all_files:
                key = Path(f.filename).name.lower()
                if not key.endswith((".drl", ".xln", ".exc")):
                    continue
                if key not in lookup or lookup[key] in drill_roles:
                    raise ValueError("List plated, nonplated and via drill members explicitly.")
                drill_roles[lookup[key]] = f.filename
            if not drill_roles:
                raise ValueError(
                    "No drill data identified. Use drills={} only for a verified undrilled board."
                )
        if set(drill_roles) - {"plated", "nonplated", "vias"}:
            raise ValueError("Check drills mapping")
        holes = {}
        for key in ("plated", "nonplated", "vias"):
            entries = drill_roles.get(key, [])
            if isinstance(entries, str):
                entries = [entries]
            parts = []
            for j, e in enumerate(entries):
                name = f"drill-{key}-{j}"
                cfg.setdefault("layers", {})[name] = e
                parts.extend(region(p) for p in read(name, "drl"))
            holes[key] = union(parts)
            if parts and not holes[key].intersects(board):
                raise ValueError("Drill and board do not overlap")
        messages.extend(sorted({str(w.message)[:240] for w in warns}))
    if "size_mm" in cfg:
        l, b, r, t = board.bounds
        if (
            len(cfg["size_mm"]) != 2
            or max(abs(a - b) for a, b in zip([r - l, t - b], cfg["size_mm"])) > 0.04
        ):
            raise ValueError(f"Outline in mm {(r - l, t - b)} does not match expected size_mm")
    # Via drill files can be a subset of PTH. Keep only actual tented dimples, not double cut bores.
    via = holes["vias"]
    plated = holes["plated"] - via
    tented = []
    for h in sh.get_parts(via):
        if not h.intersects(board):
            continue
        if mask.covers(h.centroid) or not board.contains(h) or cfg.get("open_vias", False):
            plated = plated.union(h)
        else:
            tented.append(h)
    recess = union(tented)
    if plated.intersection(holes["nonplated"]).area > 0.0001:
        raise ValueError("Ambiguous plated and nonplated drill overlap")
    bores = plated.union(holes["nonplated"])
    art = dict(
        board=board, cu=cu, mask=mask, silk=silk, paste=paste, holes=bores, plated=plated, vias=recess
    )
    return {k: face(sh.set_precision(v, 0.00005)) for k, v in art.items()}, dict(
        gerber_sha256=digest(archive), layers=selected, warnings=messages
    )


def expand_slots(text):
    """Expand absolute EasyEDA G85 slots into equivalent routed moves."""
    if "METRIC" not in text or "ICI,ON" in text or "G91" in text:
        raise ValueError("G85 需要公制绝对坐标")
    xy = r"(X[-+]?[0-9.]+Y[-+]?[0-9.]+)"
    return re.sub("^"+xy+"G85"+xy+r"\r?$", r"G00\1\nM15\nG01\2\nM16\nG05", text, flags=re.M)
