"""Deterministic triangle geometry in mm. One process builds one board."""

import math
from math import pi, sin

import numpy as np
import shapely as sh

G = []
meshes = {}
stamps = []


def sub(name, mat, pts, faces, smooth=False, bevel=0, threshold=45):
    pts = np.asarray(pts).reshape(-1, 3)
    faces = np.asarray(faces)
    if not len(pts) or not len(faces):
        return
    if (
        faces.ndim != 2
        or faces.shape[1] not in [3, 4]
        or not np.isfinite(pts).all()
        or faces.min() < 0
        or faces.max() >= len(pts)
    ):
        raise ValueError("Invalid vertex array or indices for " + name)
    p = "m" + str(len(G))
    meshes[p + "v"] = pts.astype("f")
    meshes[p + "f"] = faces.astype("i")
    G.append([p, name, mat, smooth, bevel, threshold])


def tri(name, mat, t, smooth=False, bev=0, th=45, *, emit=sub):
    t = np.asarray(t).reshape(-1, 3, 3)
    if not len(t):
        return
    pt, ix = np.unique(t.reshape(-1, 3).round(6), axis=0, return_inverse=True)
    ix = ix.reshape(-1, 3)
    ix = ix[(ix[:, 0] != ix[:, 1]) & (ix[:, 1] != ix[:, 2]) & (ix[:, 2] != ix[:, 0])]
    emit(name, mat, pt, ix, smooth, bev, th)


def parts(g):
    return [j for j in sh.get_parts(g) if j.area > 1e-8 and hasattr(j, "exterior")]


def prism(name, mat, g, z1, z2=None, bevel=0, smooth=False, eps=0.001, *, emit=sub):
    if z2 is None:
        z2 = z1
    g = sh.orient_polygons(sh.make_valid(sh.set_precision(g, 0.00005)).simplify(eps))
    if g.geom_type not in ("Polygon", "MultiPolygon"):
        g = sh.union_all(parts(g))
    if g.is_empty:
        return
    gt = sh.get_parts(sh.constrained_delaunay_triangles(g))
    if not len(gt):
        return
    xy = sh.get_coordinates(gt).reshape(-1, 4, 2)[:, :3].copy()
    a, b = xy[:, 1] - xy[:, 0], xy[:, 2] - xy[:, 0]
    f = a[:, 0] * b[:, 1] < a[:, 1] * b[:, 0]
    xy[f] = xy[f, ::-1]
    top = np.zeros((len(xy), 3, 3))
    top[:, :, :2] = xy
    top[:, :, 2] = z2
    if z1 == z2:
        return tri(name, mat, top, emit=emit)
    bot = top[:, ::-1].copy()
    bot[:, :, 2] = z1
    q, idx = sh.get_coordinates(sh.get_rings(sh.get_parts(g)), return_index=True)
    i = np.where(idx[:-1] == idx[1:])[0]
    s = np.zeros((len(i), 4, 3))
    s[:, :, :2] = q[np.stack([i, i + 1, i + 1, i], 1)]
    s[:, :2, 2] = z1
    s[:, 2:, 2] = z2
    tri(
        name,
        mat,
        np.vstack([top, bot, s[:, [0, 1, 2]], s[:, [2, 3, 0]]]),
        smooth,
        bevel,
        48,
        emit=emit,
    )


def rot(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, s, 0], [-s, c, 0], [0.0, 0.0, 1.0]])


def place(pts, x, y, a=0, z=0):
    return np.array(pts) @ rot(a) + [x, y, z]


def rounded(w, h, r, n=7):
    r = max(0.0008, min(w / 2 - 0.0001, h / 2 - 0.0001, r))
    A = np.linspace(0, pi / 2, n, endpoint=True)
    return np.concatenate(
        [
            np.c_[
                sx * (w / 2 - r) + r * np.cos(A + j * pi / 2),
                sy * (h / 2 - r) + r * np.sin(A + j * pi / 2),
            ]
            for j, (sx, sy) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)])
        ]
    )


def skin(name, mat, vs, closed=True, smooth=True, bevel=0, th=52, *, emit=sub):
    k, l, _ = vs.shape
    i = np.arange(l * (k - 1))
    j = (i + 1) % l + i // l * l
    f = np.c_[i, j, j + l, i + l]
    ff = np.vstack([f[:, [0, 1, 2]], f[:, [0, 2, 3]]])
    v = vs.reshape(-1, 3)
    if closed:
        t = np.arange(l)
        u = (t + 1) % l
        v = np.vstack([v, vs[0].mean(axis=0), vs[-1].mean(axis=0)])
        ff = np.vstack(
            [
                ff,
                np.c_[u, t, 0 * t + k * l],
                np.c_[t + (k - 1) * l, u + (k - 1) * l, 0 * t + k * l + 1],
            ]
        )
    emit(name, mat, v, ff, smooth, bevel, th)


def rrstack(name, mat, x, y, a, levels, bev=0, n=8, smooth=True, th=52, *, emit=sub):
    vs = []
    for z, w, h, r, *p in levels:
        u, v = p if p else (0.0, 0.0)
        q = rounded(w, h, r, n) + [u, v]
        vs.append(np.c_[q, np.full(len(q), z)])
    skin(name, mat, place(vs, x, y, a), True, smooth, bev, th, emit=emit)


def block(name, mat, x, y, a, z, w, h, t, r=0.04, b=0.02, *, emit=sub):
    rrstack(name, mat, x, y, a, [(z, w, h, r), (z + t, w, h, r)], b, 7, True, 43, emit=emit)


def dome(name, mat, x, y, z, r, h):
    levels = []
    for a1 in np.linspace(0, pi * 0.49, 7):
        levels.append((z + h * math.sin(a1), 2 * r * math.cos(a1), 2 * r * math.cos(a1), r))
    rrstack(name, mat, x, y, 0, levels)


def stamp(text, x, y, z, sz, angle=0, mat="mark", aspect=0.84):
    stamps.append([text, x, y, z, sz, angle, mat, aspect])


def ring(row, z):
    return np.c_[row, np.broadcast_to(z, len(row))]


def apply2(u, v, x, y, a):
    return (np.asarray([u, v, 0]) @ rot(a))[:2] + [x, y]


def passive(key, x, y, a, cap, dims, lands, tone=2, *, emit=sub):
    """Each land is in the local, face-up component frame, negative X then positive X."""
    L, W, H, T = dims
    if min(dims) <= 0 or 2 * T >= L or W < 0.1 or H < 0.1:
        raise ValueError("Bad passive dimensions for " + key)
    stand = min(0.105, 0.047 + 0.025 * L)
    r = min(W, H) * (0.142 if cap else 0.095)
    body = "ceramic" + str(tone) if cap else "alumina"
    w = W - 0.056 * W
    h = H - 0.049 * H
    if cap:
        block(
            key + ".dielectric",
            body,
            x,
            y,
            a,
            stand + 0.024 * H,
            L - 0.85 * T,
            w,
            h,
            r,
            0.83 * r,
            emit=emit,
        )
    else:
        block(
            key + ".base",
            body,
            x,
            y,
            a,
            stand + 0.009,
            L - min(0.1, L * 0.10),
            W - 0.028,
            H * 0.743,
            0.024,
            0.017,
            emit=emit,
        )
        block(
            key + ".overcoat",
            "resblack",
            x,
            y,
            a,
            stand + 0.714 * H,
            L - 1.67 * T,
            W - 0.014,
            0.271 * H,
            0.033,
            0.026,
            emit=emit,
        )
    for s in [-1, 1]:
        foot = lands[int(s > 0)]
        # slightly swollen metal end cap. revolve rounded rectangles along the long axis
        n = 7
        u = min(0.182, W * 0.15)
        offset = L / 2 - T
        sec = []
        for delta, ds in [
            (-0.13, -0.105),
            (-0.04, -0.04),
            (0, -0.012),
            (0.065, 0),
            (0.25, 0.002),
            (0.48, 0.003),
        ]:
            row = rounded(W + u * ds * 2, H + u * ds * 2, r, n)
            pos = offset + T * delta
            wave = (
                u
                * 0.305
                * np.sin(row[:, 0] * 5 / W + 0.3 * s + x)
                * np.cos(row[:, 1] * 4 / H + y)
                * max(0, 1 - delta * 2)
                if cap
                else 0
            )
            sec.append(np.c_[pos + np.broadcast_to(wave, len(row)), row])
        for q in np.linspace(0.025, pi / 2, 8):
            ds = u * (1 - np.cos(q))
            row = rounded(W - 2 * ds, H - 2 * ds, max(r - 0.7 * ds, 0.008), n)
            sec.append(np.c_[np.full(len(row), L / 2 - u * (1 - np.sin(q))), row])
        vv = np.array(sec) * [s, s, 1] + [0, 0, stand + H / 2]
        skin(key + ".NiSn", "nickel", place(vv, x, y, a), True, True, 0, 55, emit=emit)
        xl, yl, xh, yh = foot.bounds
        inner, outer = sorted([abs(xl), abs(xh)])
        inner = inner + 0.008
        outer = outer - 0.004
        edge = L / 2 - 0.012
        if outer < edge - 0.025 or inner > edge:
            raise ValueError("Check body, pitch or orientation at " + key)
        side = min(0.5 * (yh - yl), 0.5 * W + 0.12)
        colw = min(0.48 * W, 0.487 * (yh - yl))
        height = min(0.65 * H + 0.028, 0.91 * (outer - edge) + 0.10, 0.716) * (
            0.964 + 0.04 * sin(x + 3 * y + s)
        )
        if not cap:
            height = min(0.754 * H, 0.91 * (outer - edge) + 0.10)
        levels = []
        # inside of the component and the wet toe are separate: no surface floating over the end
        for z, il, ol, ww in [
            (0.021, inner, outer, side),
            (0.039, inner + 0.006, outer - 0.011, side - 0.004),
            (0.069, inner + 0.025, outer - 0.032, side - 0.012),
        ]:
            levels.append((z, ol - il, 2 * ww, 0.032, s * (il + ol) / 2, 0.0))
        for u1 in np.linspace(0.08, 1.0, 14):
            v1 = 1 - (1 - u1) ** 2.08
            il = inner + 0.025 + (max(inner + 0.03, L / 2 - T + 0.03) - inner - 0.025) * v1
            ol = (outer - 0.032) * (1 - v1) + edge * v1
            ww = (side - 0.012) * (1 - v1) + colw * v1
            levels.append(
                (
                    0.069 + (height - 0.069) * u1**1.14,
                    ol - il,
                    2 * ww,
                    min(0.055, (ol - il) * 0.24),
                    s * (ol + il) / 2,
                    0,
                )
            )
        vv = []
        for j, (z, ww, dd, corner, ox, oy) in enumerate(levels):
            p0 = rounded(ww, dd, max(corner, min(ww * 0.45, dd * 0.31, 0.151)), 11)
            p0 = np.vstack(
                [
                    np.linspace(
                        p0[jj],
                        p0[(jj + 1) % len(p0)],
                        18 if (jj + 1) % 11 == 0 else 1,
                        endpoint=False,
                    )
                    for jj in range(len(p0))
                ]
            )
            sidefrac = p0[:, 1] / (dd / 2)
            front = np.clip((p0[:, 0] * s / (ww / 2) + 1) * 0.5, 0, 1)
            wave = 0.047 * np.sin(2.15 * sidefrac + x * s) + 0.016 * np.cos(6.85 * sidefrac + y)
            elevation = z - (z - 0.021) * (0.285 * sidefrac**2 + wave)
            zw = j / (len(levels) - 1)
            curve = (0.042 - 0.091 * (sidefrac**2)) * np.sin(pi * zw) * min(0.85, W) * front
            vv.append(np.c_[p0[:, 0] + ox + s * curve, p0[:, 1], elevation])
        skin(key + ".fillet", "solder", place(vv, x, y, a), True, True, 0, 72, emit=emit)


def solder_conn(name, g, x, y, a, toe, footw, footd, pc, height, side=0.9, *, emit=sub):
    # Rectangular pin and flange fillet. All contours are constrained by aperture position.
    l, b, r, t = g.bounds
    cx = (l + r) / 2
    cy = (t + b) / 2
    w = r - l
    d = t - b
    endx, endy = toe
    h = height
    levels = []
    for j in range(11):
        m = j / 10
        f = 1 - (1 - m) ** 2.32
        z = 0.021 + (h - 0.021) * (m**1.17)
        ww = w * (1 - f) + footw * f
        dd = d * (1 - f) + footd * f
        levels.append(
            (
                z,
                ww,
                dd,
                min(ww, dd) * (0.19 + 0.065 * (1 - m)),
                cx * (1 - f) + endx * f,
                cy * (1 - f) + endy * f,
            )
        )
    rrstack(name + ".wet", "solder", x, y, a, levels, 0, 6, True, 54, emit=emit)
