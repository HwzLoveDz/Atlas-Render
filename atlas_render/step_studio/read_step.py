"""Neutral STEP to triangles. Preserve source coordinates, groups, and linear RGB."""

from pathlib import Path
import sys
import json
import hashlib
import numpy as np
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorSurf, XCAFDoc_ColorGen
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.Quantity import Quantity_Color


def name(label):
    a = TDataStd_Name()
    return a.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), a) else ""


def _recover_plane(face, area, loc):
    """Tessellate a missed planar face from its trimmed wire. Do not fill holes or gaps."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FORWARD, TopAbs_WIRE, TopAbs_EDGE
    from OCP.TopExp import TopExp
    import shapely as sh

    surface = BRepAdaptor_Surface(face)
    if surface.GetType() != GeomAbs_Plane or not 0 < area < 0.01:
        return None
    forward = TopoDS.Face_s(face.Oriented(TopAbs_FORWARD))
    wires = TopExp_Explorer(forward, TopAbs_WIRE)
    if not wires.More():
        return None
    walk = BRepTools_WireExplorer(TopoDS.Wire_s(wires.Current()), forward)
    wires.Next()
    if wires.More():
        return None
    points = []
    endpoints = []
    error_budget = 0.0
    while walk.More():
        edge = walk.Current()
        curve = BRepAdaptor_Curve(edge)
        a, b = curve.FirstParameter(), curve.LastParameter()
        if edge.Orientation() == TopAbs_REVERSED:
            a, b = b, a
        count = 1 if curve.GetType() == GeomAbs_Line else 48
        # STEP may join a trimmed arc and a straight edge using a vertex
        # tolerance larger than the chord error. Follow those shared endpoints
        # explicitly rather than connecting two unrelated curve parameters.
        vertex = TopExp.FirstVertex_s(edge, True)
        last = TopExp.LastVertex_s(edge, True)
        if endpoints and not endpoints[-1].IsSame(vertex):
            return None
        if not endpoints:
            first = vertex
        endpoints.append(last)
        pa, pb = BRep_Tool.Pnt_s(vertex), BRep_Tool.Pnt_s(last)
        for t, point, vert in ((a, pa, vertex), (b, pb, last)):
            error = point.Distance(curve.Value(t))
            if error > min(0.025, BRep_Tool.Tolerance_s(vert) + 1e-7):
                return None
            error_budget += 0.5 * error * pa.Distance(pb)
        points.append(pa.Transformed(loc.Transformation()).Coord())
        points.extend(
            curve.Value(x).Transformed(loc.Transformation()).Coord()
            for x in np.linspace(a, b, count, endpoint=False)[1:]
        )
        walk.Next()
    # WireExplorer can stop early on malformed topology. Every edge must
    # participate in the closed loop. Never patch a missing section.
    check = TopExp_Explorer(forward, TopAbs_EDGE)
    count_edges = 0
    while check.More():
        count_edges += 1
        check.Next()
    if (
        count_edges != len(endpoints)
        or len(points) < 3
        or len(points) > 2048
        or not endpoints[-1].IsSame(first)
    ):
        return None
    plane = surface.Plane().Position().Transformed(loc.Transformation())
    axes = np.array([plane.XDirection().Coord(), plane.YDirection().Coord()])
    origin = np.asarray(points[0])
    boundary = sh.Polygon((np.asarray(points) - origin) @ axes.T)
    if not boundary.is_valid or abs(boundary.area - area) > min(0.0001, area * 0.002 + error_budget):
        return None
    out, faces = [], []
    for tri in sh.constrained_delaunay_triangles(boundary).geoms:
        ids = np.arange(len(out), len(out) + 3)
        if tri.exterior.is_ccw == (face.Orientation() == TopAbs_REVERSED):
            ids = ids[::-1]
        faces.append(ids)
        out.extend((np.asarray(tri.exterior.coords)[:3] @ axes + origin).tolist())
    if not faces:
        return None
    return out, np.asarray(faces), float(boundary.area)


def convert(src, dst):
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    rd = STEPCAFControl_Reader()
    rd.SetColorMode(True)
    rd.SetNameMode(True)
    if rd.ReadFile(str(src.resolve())) != IFSelect_RetDone or not rd.Transfer(doc):
        raise ValueError("Invalid STEP")
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    def rgb(shape):
        c = Quantity_Color()
        if any(ct.GetColor(shape, k, c) for k in [XCAFDoc_ColorSurf, XCAFDoc_ColorGen]):
            return tuple(round(q, 5) for q in (c.Red(), c.Green(), c.Blue()))

    def walk(label, loc, parents=(), instances=(), branch=()):
        occurrence = name(label)
        base = TDF_Label()
        if st.GetReferredShape_s(label, base):
            loc = loc.Multiplied(st.GetLocation_s(label))
            label = base
        names = parents + (name(label),)
        instances = instances + (occurrence,)
        seq = TDF_LabelSequence()
        st.GetComponents_s(label, seq, False)
        if seq.Length():
            for j in range(1, seq.Length() + 1):
                yield from walk(seq.Value(j), loc, names, instances, branch + (j,))
        else:
            yield names, instances, branch, st.GetShape_s(label), loc

    roots = TDF_LabelSequence()
    st.GetFreeShapes(roots)
    data = {}
    items = []
    skipped = []
    skipped_instances = []
    gaps = []
    recovered = []
    for k in range(1, roots.Length() + 1):
        for names, instances, branch, shape, loc in walk(
            roots.Value(k), TopLoc_Location(), branch=(k,)
        ):
            col = rgb(shape)
            parts = {}
            BRepMesh_IncrementalMesh(shape, 0.006, False, 0.17, False)
            it = TopExp_Explorer(shape, TopAbs_FACE)
            while it.More():
                face = TopoDS.Face_s(it.Current())
                it.Next()
                color = rgb(face) or col
                sub = TopLoc_Location()
                poly = BRep_Tool.Triangulation_s(face, sub)
                if poly is None:
                    BRepMesh_IncrementalMesh(face, 0.002, False, 0.08, False)
                    poly = BRep_Tool.Triangulation_s(face, sub)
                    if poly is None:
                        from OCP.GProp import GProp_GProps
                        from OCP.BRepGProp import BRepGProp

                        prop = GProp_GProps()
                        BRepGProp.SurfaceProperties_s(face, prop)
                        area = abs(prop.Mass())
                        restored = _recover_plane(face, area, loc)
                        if restored is not None:
                            verts, faces = parts.setdefault(color, ([], []))
                            faces.extend((restored[1] + len(verts)).tolist())
                            verts.extend(restored[0])
                            recovered.append(
                                dict(
                                    part=names[min(1, len(names) - 1)].split("~")[0],
                                    source_mm2=area,
                                    mesh_mm2=restored[2],
                                )
                            )
                            continue
                        if not area <= 1e-10 or "Board~" in str(names) or len(gaps) >= 20:
                            raise ValueError(f"模型曲面无法三角化 {names} {area} mm²，请检查 STEP")
                        gaps.append([names[min(1, len(names) - 1)].split("~")[0], area])
                        continue
                tr = loc.Multiplied(sub).Transformation()
                verts, faces = parts.setdefault(color, ([], []))
                n = len(verts) - 1
                verts.extend(
                    poly.Node(i).Transformed(tr).Coord() for i in range(1, poly.NbNodes() + 1)
                )
                rev = face.Orientation() == TopAbs_REVERSED
                for i in range(1, poly.NbTriangles() + 1):
                    a, b, c = poly.Triangle(i).Get()
                    faces.append((a + n, c + n, b + n) if rev else (a + n, b + n, c + n))
            if not parts:
                skipped.append(names)
                skipped_instances.append(instances)
            for color, (v, f) in parts.items():
                if not f:
                    continue
                key = "o" + str(len(items))
                v = np.asarray(v, dtype="f4")
                data[key + "v"] = v
                data[key + "f"] = np.asarray(f, dtype="i4")
                items.append(
                    dict(
                        key=key,
                        names=names,
                        instances=instances,
                        branch=branch,
                        rgb=color,
                        lo=v.min(0).tolist(),
                        hi=v.max(0).tolist(),
                    )
                )
    if not items:
        raise ValueError("Empty STEP")
    if __package__:
        from .assembly import normalize_assembly
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from assembly import normalize_assembly
    with src.open("rb") as stream:
        header = stream.read(2048).split(b"ENDSEC;")[0].lower()
    kicad = b"kicad electronic assembly" in header or b"kicad to step converter" in header
    assembly = normalize_assembly(items, data, kicad=kicad)
    if kicad:
        if __package__:
            from .assembly import designator
        else:
            from assembly import designator
        skipped = [
            ["Assembly", designator(labels[1:], ()) or "anonymous"] for labels in skipped_instances
        ]
    if recovered:
        assembly["retessellated_planes"] = recovered
    np.savez(dst.with_suffix(".npz"), **data)
    dst.with_suffix(".json").write_text(
        json.dumps(
            dict(
                sha=hashlib.sha256(src.read_bytes()).hexdigest(),
                parts=items,
                empty=skipped,
                small_faces=gaps,
                assembly=assembly,
            ),
            ensure_ascii=False,
        ),
        "utf8",
    )
    print(
        "raw",
        len(items),
        "empty",
        len(skipped),
        "triangles",
        sum(len(a) for k, a in data.items() if k.endswith("f")),
    )


if __name__ == "__main__":
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
