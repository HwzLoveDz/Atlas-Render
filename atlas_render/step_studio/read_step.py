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

    def walk(label, loc, parents=()):
        base = TDF_Label()
        if st.GetReferredShape_s(label, base):
            loc = loc.Multiplied(st.GetLocation_s(label))
            label = base
        names = parents + (name(label),)
        seq = TDF_LabelSequence()
        st.GetComponents_s(label, seq, False)
        if seq.Length():
            for j in range(1, seq.Length() + 1):
                yield from walk(seq.Value(j), loc, names)
        else:
            yield names, st.GetShape_s(label), loc

    roots = TDF_LabelSequence()
    st.GetFreeShapes(roots)
    data = {}
    items = []
    skipped = []
    gaps = []
    for k in range(1, roots.Length() + 1):
        for names, shape, loc in walk(roots.Value(k), TopLoc_Location()):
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
                        if not area <= 1e-10 or "Board~" in str(names) or len(gaps) >= 20:
                            raise ValueError(f"模型曲面无法三角化 {names} {area} mm²，请检查 STEP")
                        gaps.append([names[1].split("~")[0],area])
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
            for color, (v, f) in parts.items():
                if not f:
                    continue
                key = "o" + str(len(items))
                v = np.asarray(v, dtype="f4")
                data[key + "v"] = v
                data[key + "f"] = np.asarray(f, dtype="i4")
                items.append(
                    dict(key=key, names=names, rgb=color, lo=v.min(0).tolist(), hi=v.max(0).tolist())
                )
    if not items:
        raise ValueError("Empty STEP")
    np.savez(dst.with_suffix(".npz"), **data)
    dst.with_suffix(".json").write_text(
        json.dumps(
            dict(sha=hashlib.sha256(src.read_bytes()).hexdigest(), parts=items, empty=skipped, small_faces=gaps),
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
