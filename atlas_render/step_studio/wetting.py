"""Seating patches and contact-constrained solder skins, all dimensions in mm."""

import numpy as np
import shapely as sh


def meets(shape, foot, contact):
    """A positive patch above the measured seating level, inside the metal."""
    v = np.asarray(shape[0])
    rim = v[v[:, 2] > contact + 0.0005, :2] * [-1, 1]
    return len(rim) > 0 and bool(sh.contains_xy(foot, *rim.T).any())


def _islands(triangles):
    """Connect by coincident STEP vertices, including duplicates on face seams.

    Only join near the laminate. Two tines sharing a bridge far above the
    joint still have their own seating planes. Never join by XY proximity.
    """
    _, labels = np.unique(triangles.reshape(-1, 3).round(6), axis=0, return_inverse=True)
    labels = labels.reshape(-1, 3)
    parent = np.arange(int(labels.max()) + 1)
    # Parallel union/find on all edges, without visiting large STEP meshes in Python.
    while True:
        roots = parent[labels]
        lo = roots.min(axis=1)
        if (lo == roots.max(axis=1)).all():
            break
        np.minimum.at(parent, roots, lo[:, None])
        while not np.array_equal(parent, parent[parent]):
            parent = parent[parent]
    keys = parent[labels[:, 0]]
    order = keys.argsort()
    return np.split(order, np.flatnonzero(np.diff(keys[order])) + 1)


def patches(triangles, datum):
    """Return the contact outline and its actual low Z, before display lift."""
    z = -triangles[:, :, 2] - datum
    near = z.min(axis=1) <= 0.113001
    if not near.any():
        return
    triangles = triangles[near]
    z = z[near]
    for group in _islands(triangles):
        low = float(z[group].min())
        if low < -0.025001 or low > 0.075001:
            continue
        seated = group[z[group].max(axis=1) <= low + 0.038001]
        xy = triangles[seated, :, :2].astype(float)
        xy = xy[np.abs(np.linalg.det(xy[:, 1:] - xy[:, :1])) > 1e-9]
        if not len(xy):
            continue
        region = sh.union_all(sh.polygons(xy), grid_size=0.0002)
        for foot in sh.get_parts(region):
            if foot.area > 0.002:
                yield foot, low + datum


def single_foot(owners, aperture, levels):
    """Reject independent contacts. Allow tiny coplanar islands inside
    engravings on the underside of a continuous exposed pad."""
    if len(owners) == 1:
        return owners[0][1]
    ref, main = max(owners, key=lambda p: p[1].intersection(aperture).area)
    if not main.interiors or not sh.Polygon(main.exterior).covers(aperture.centroid):
        return
    details = [(r, p) for r, p in owners if p is not main]
    if sum(p.area for _, p in details) > 0.02 * main.intersection(aperture).area:
        return
    hull = sh.Polygon(main.exterior)
    for r, p in details:
        if r != ref or abs(levels[r, p] - levels[ref, main]) > 0.002 or not hull.covers(p):
            return
    return main


def contour(land, foot, top):
    """Follow the actual L/U contact. Clip every level to this copper island.

    Triangulate successive non-overlapping annuli. A single convex hull or
    rectangle across the arms would hide an internal notch or an open via.
    """
    patch = foot.intersection(land)
    if patch.area < 0.001 or not 0.043 < top < 1.0:
        return
    radius = min(0.30, 0.38 * np.sqrt(land.area))
    # Include an inset rim to intersect the terminal instead of just touching it.
    inner = patch.buffer(-0.006, quad_segs=5)
    if inner.is_empty:
        return
    shells = [land]
    for t in (1, 0.68, 0.44, 0.26, 0.13, 0.06, 0.022):
        shells.append(land.intersection(patch.buffer(radius * t, quad_segs=6)))
    shells.extend([patch, inner])
    # Node adjoining rings together first. This includes split edges where
    # the swelling fillet meets a slot or the side of an irregular window.
    lines = sh.union_all([s.boundary for s in shells], grid_size=0.000001)
    cells = sh.get_parts(sh.polygonize(sh.get_parts(lines)))
    cells = cells[sh.covers(land, sh.point_on_surface(cells))]
    facets = sh.get_parts(sh.constrained_delaunay_triangles(cells))
    if not len(facets):
        return
    xy = sh.get_coordinates(sh.orient_polygons(facets, exterior_cw=True)).reshape(-1, 4, 2)[:, :3]
    v, idx = np.unique(xy.reshape(-1, 2), axis=0, return_inverse=True)
    dist = sh.distance(sh.points(v), patch)
    f = np.clip(1 - dist / radius, 0, 1)
    z = 0.042 + (top - 0.042) * (0.19 * f + 0.81 * f**4)
    # The paste film has relief around 42.5 um. Sink the full boundary
    # (including cut-outs) into it, even if the entire foot covers the pad.
    n = len(v)
    verts = np.c_[-v[:, 0], v[:, 1], z]
    flat = verts.copy()
    flat[:, 2] = 0.025
    faces = idx.reshape(-1, 3)
    edges = np.concatenate([faces[:, [a, (a + 1) % 3]] for a in range(3)])
    _, first, count = np.unique(np.sort(edges, axis=1), axis=0, return_index=True, return_counts=True)
    if (count > 2).any():
        return
    a, b = edges[first[count == 1]].T
    walls = np.vstack([np.c_[a, a + n, b + n], np.c_[a, b + n, b]])
    faces = np.vstack([faces, faces[:, ::-1] + n, walls])
    return np.vstack([verts, flat]).tolist(), faces.tolist()


def location(shape, top):
    """Report design coordinates in the original top view, on both faces."""
    x, y = shape.centroid.coords[0]
    a, b, c, d = shape.bounds
    if top:
        x, a, c = -x, -c, -a
    return dict(xy_mm=[round(x, 5), round(y, 5)], bounds_mm=[round(q, 5) for q in (a, b, c, d)])


def ledger(apertures, active, dnp, omit, top):
    rows = []
    for i, aperture in enumerate(apertures):
        refs = sorted({r for r, _ in active.get(i, [])})
        excluded = sorted({r for r, _ in dnp.get(i, [])})
        state, reason = "unknown", "no-terminal"
        if i in omit:
            state, reason = "dnp", "unpopulated"
        elif refs:
            state, reason = "flat", "ambiguous-owner" if len(refs) > 1 or excluded else "no-metadata"
        elif excluded:
            reason = "ambiguous-owner"
        rows.append(
            dict(
                id=i + 1, refs=refs or excluded, state=state, reason=reason, **location(aperture, top)
            )
        )
    return rows
