"""Place a trusted, component-local STEP or tessellated asset in the active face coordinate system."""

import numpy as np
import solid as g
from fab import digest


def step_triangles(path, tolerance):
    try:
        from OCP.BRep import BRep_Tool
    except ImportError as exc:
        raise ValueError("STEP needs the optional geometry module. Run install.py --step.") from exc
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.TransferRoots():
        raise ValueError("STEP import failed: " + path.name)
    shape = reader.OneShape()
    task = BRepMesh_IncrementalMesh(shape, tolerance, False, 0.24, False)
    if not task.IsDone():
        raise ValueError("STEP meshing failed: " + path.name)
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    chunks = []
    while exp.More():
        face = TopoDS.Face_s(exp.Current())
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, loc)
        if mesh is None:
            raise ValueError("Missing STEP face tessellation")
        transform = loc.Transformation()
        pts = np.array(
            [mesh.Node(i + 1).Transformed(transform).Coord() for i in range(mesh.NbNodes())]
        )
        ix = np.array([mesh.Triangle(i + 1).Get() for i in range(mesh.NbTriangles())], dtype=int) - 1
        if face.Orientation() == TopAbs_REVERSED:
            ix = ix[:, ::-1]
        chunks.append(pts[ix])
        exp.Next()
    if not chunks:
        raise ValueError("STEP model contains no faces")
    return np.concatenate(chunks)


def load_piece(path, spec):
    suffix = path.suffix.lower()
    if suffix in (".step", ".stp"):
        return step_triangles(path, spec.get("tolerance_mm", 0.009))
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as archive:
            return archive[spec.get("key", "triangles")].astype(float)
    if suffix == ".stl":
        with path.open("rb") as f:
            f.seek(80)
            size = int.from_bytes(f.read(4), "little")
            if not size or 84 + 50 * size != path.stat().st_size:
                raise ValueError("Expected binary STL in mm")
            return np.fromfile(
                f, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")], count=size
            )["v"].astype(float)
    raise ValueError("Use STEP, numeric triangles.npz or binary STL")


def add_cad(o, base, hashes):
    ref = o["ref"]
    if not o.get("pieces"):
        raise ValueError("Missing CAD geometry for " + ref)
    if "bounds_mm" not in o:
        raise ValueError("Set bounds_mm=[X,Y,Z] for " + ref)
    limits = []
    for i, piece in enumerate(o["pieces"]):
        path = base / piece["file"]
        initial = digest(path)
        t = load_piece(path, piece)
        if digest(path) != initial:
            raise ValueError("CAD changed during build")
        hashes[f"{ref}.{i}"] = initial
        if t.ndim != 3 or t.shape[1:] != (3, 3) or not np.isfinite(t).all():
            raise ValueError("Invalid input triangles")
        m = np.array(piece.get("matrix", np.eye(4)), dtype=float)
        if (
            m.shape != (4, 4)
            or not np.allclose(m[3], [0, 0, 0, 1])
            or not np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), atol=0.00001)
        ):
            raise ValueError("Use a rigid 4x4 transform in mm")
        t = t @ m[:3, :3].T + m[:3, 3]
        if np.linalg.det(m[:3, :3]) < 0:
            t = t[:, ::-1]
        limits.extend([np.min(t, axis=(0, 1)), np.max(t, axis=(0, 1))])
        g.tri(
            f"{ref}.CAD{i}",
            piece["material"],
            g.place(t, *o["at"]),
            True,
            piece.get("bevel_mm", 0.007),
            45,
        )
    if not np.allclose(np.ptp(limits, axis=0), o["bounds_mm"], atol=o.get("tol_mm", 0.05)):
        raise ValueError(f"{ref}: CAD envelope disagrees with dimensions {np.ptp(limits, axis=0)}")
    low = np.min(limits, axis=0)[2]
    if low < -0.01 or low > o.get("joint_z", 0.112) + 0.012:
        raise ValueError(f"{ref}: check CAD seating, z_min={low}")
