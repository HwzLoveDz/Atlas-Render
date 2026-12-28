"""Emit the original ARC 36 two-sided visualization coupon. No EDA, font or CAD assets needed."""

from __future__ import annotations
import argparse
import csv
import io
import json
import math
from pathlib import Path
import zipfile
import numpy as np

W, H = 36.0, 25.2
MOUNTS = [(x, y) for x in (2.55, W - 2.55) for y in (2.55, H - 2.55)]
# Single-stroke lettering on a 4 by 6 grid. All coordinates below are in mm.
GLYPHS = {
    "A": "062046 1434",
    "B": "06003041423303 3344453606",
    "C": "4130100105163645",
    "D": "06003041453606",
    "E": "40000646 0333",
    "F": "400006 0333",
    "G": "41301001051636454323",
    "H": "0006 4046 0343",
    "I": "0040 2026 0646",
    "J": "004045361605",
    "K": "0006 4004 1346",
    "L": "000646",
    "M": "0600234046",
    "N": "06004640",
    "O": "103041453616050110",
    "P": "06003041423303",
    "Q": "103041453616050110 2446",
    "R": "06003041423303 2346",
    "S": "40100102133344453606",
    "T": "0040 2026",
    "U": "000516364540",
    "V": "002640",
    "W": "0006234640",
    "X": "0046 4006",
    "Y": "002340 2326",
    "Z": "00400646",
    "0": "103041453616050110 0541",
    "1": "022026 0646",
    "2": "01103041420646",
    "3": "003041423343453606 1333",
    "4": "4030030444 3036",
    "5": "4000033344453606",
    "6": "40100105163645443303",
    "7": "004016",
    "8": "103041423313020110 1304051636454433",
    "9": "0636454130100102133342",
    "/": "0640",
    "-": "0343",
    "+": "0343 2125",
    ".": "2526",
    ">": "114315",
    "<": "310335",
    " ": "",
}


def v(x):
    return f"{round(x * 100000):d}"


def xy(p):
    return f"X{v(p[0])}Y{v(p[1])}"


class Layer:
    def __init__(self, bottom=False):
        self.bottom = bottom
        self.ops = []
        self.aps = {}
        self.circles = []
        self.lines = []
        self.rects = []
        self.sel = None

    def near(self, x, y, r):
        if any(math.hypot(x - a, y - b) < d / 2 + r for a, b, d in self.circles):
            return True
        if any(abs(x - a) < w / 2 + r and abs(y - b) < h / 2 + r for a, b, w, h in self.rects):
            return True
        for (ax, ay), (bx, by), w in self.lines:
            dx, dy = bx - ax, by - ay
            t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            if math.hypot(x - ax - t * dx, y - ay - t * dy) < w / 2 + r:
                return True
        return False

    def pos(self, p):
        return xy((W - p[0], p[1]) if self.bottom else p)

    def ap(self, key):
        d = self.aps.setdefault(key, len(self.aps) + 10)
        if d != self.sel:
            self.ops.append(f"D{d}*")
            self.sel = d

    def dot(self, x, y, d):
        self.circles.append((x, y, d))
        self.ap(f"C,{d:.5f}")
        self.ops.append(self.pos((x, y)) + "D03*")

    def rect(self, x, y, w, h):
        self.rects.append((x, y, w, h))
        self.ap(f"R,{w:.5f}X{h:.5f}")
        self.ops.append(self.pos((x, y)) + "D03*")

    def path(self, width, *points):
        self.ap(f"C,{width:.5f}")
        self.ops.append(self.pos(points[0]) + "D02*")
        for a, b in zip(points, points[1:]):
            if math.dist(a, b) > 0.00002:
                self.lines.append((a, b, width))
                self.ops.append(self.pos(b) + "D01*")

    def arc(self, width, x, y, r, a, b, n):
        self.path(
            width,
            *[
                (x + r * math.cos(t), y + r * math.sin(t))
                for t in np.linspace(math.radians(a), math.radians(b), n + 1)
            ],
        )

    def text(self, s, x, y, height=1, weight=0.125, spacing=0.37):
        # x = left, y = baseline
        for c in s:
            for path in GLYPHS[c].split():
                pts = [
                    (x + int(path[i]) * height / 6, y + (6 - int(path[i + 1])) * height / 6)
                    for i in range(0, len(path), 2)
                ]
                self.path(weight, *pts)
            x += (4 / 6 + spacing) * height

    def box(self, x, y, w, h, rad=0.25, stroke=0.11):
        pts = []
        for u, v, a in [(1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)]:
            pts.extend(
                [
                    (
                        x + u * (w * 0.5 - rad) + rad * math.cos(t),
                        y + v * (h * 0.5 - rad) + rad * math.sin(t),
                    )
                    for t in np.linspace(math.radians(a), math.radians(a + 90), 6)
                ]
            )
        self.path(stroke, *pts, pts[0])

    def dump(self):
        return "\n".join(
            ["G04 ARC36 - photographic demonstration only*", "%FSLAX45Y45*%", "%MOMM*%", "%LPD*%"]
            + [f"%ADD{n}{k}*%" for k, n in self.aps.items()]
            + ["G01*"]
            + self.ops
            + ["M02*", ""]
        )


def zip_raw(entries):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_STORED) as z:
        for name, val in sorted(entries.items()):
            header = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            header.create_system = 3
            header.external_attr = 0o644 << 16
            z.writestr(header, val)
    return raw.getvalue()


def save_meshes(dest, pieces):
    archive = {}
    for name, tri in pieces.items():
        data = io.BytesIO()
        np.lib.format.write_array(
            data, np.array(tri, dtype="<f4").reshape(-1, 3, 3), version=(1, 0), allow_pickle=False
        )
        archive[name + ".npy"] = data.getvalue()
    dest.write_bytes(zip_raw(archive))


def cuboid(x, y, z, w, d, h):
    corners = np.array(
        [
            [x + w * i * 0.5, y + d * j * 0.5, z + k * h]
            for k in (0, 1)
            for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        ]
    )
    tris = []
    for a, b, c, d in [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]:
        tris.extend([corners[[a, b, c]], corners[[c, d, a]]])
    return tris


def connector(dest):
    """Independent visual model of a six-way side entry socket, drawn from primitives."""
    data = {}
    pieces = []

    def part(key, mat, bevel, *args):
        data[key] = cuboid(*args)
        pieces.append({"file": "socket.npz", "key": key, "material": mat, "bevel_mm": bevel})

    def pa(key, *args):
        part(key, "pa_black_matte", 0.048, *args)

    pa("floor", 0, -0.12, 0.16, 8.40, 4.02, 0.36)
    pa("back", 0, 1.414, 0.49, 8.38, 0.91, 2.18)
    pa("roof", 0, -0.08, 2.60, 8.4, 3.95, 0.46)
    for side in (-1, 1):
        u = side
        pa("side" + str(side), 3.855 * u, -0.366, 0.50, 0.69, 3.478, 2.12)
        pa("key" + str(side), 3.378 * u, -0.31, 0.5, 0.28, 3.41, 0.45)
        pa("runner" + str(side), 3.12 * u, -0.52, 3.032, 0.37, 2.92, 0.153)
        pa("retainer" + str(side), 4.17 * u, 0.80, 0.58, 0.40, 1.59, 1.93)
        part("bracket" + str(side), "ni_sn", 0.035, 4.235 * u, -0.49, 0.135, 0.192, 1.565, 1.975)
        part("foot" + str(side), "ni_sn", 0.033, 4.525 * u, -0.49, 0.068, 0.85, 1.628, 0.183)
        part("lip" + str(side), "ni_sn", 0.02, 4.31 * u, -0.55, 1.88, 0.23, 0.9, 0.229)
    pa("latch", 0, 0.56, 3.035, 2.76, 0.56, 0.204)
    pa("frontLip", 0, -1.88, 2.41, 2.8, 0.31, 0.23)
    for n in range(6):
        x = (n - 2.5) * 1.0
        part(f"contact{n}", "ni_au", 0.036, x, -0.035, 1.244, 0.268, 2.303, 0.302)
        part(f"tip{n}", "ni_au", 0.047, x, -1.161, 1.275, 0.217, 0.198, 0.23)
        part(f"back{n}", "ni_sn", 0.015, x, 1.922, 0.104, 0.259, 0.19, 1.38)
        part(f"tail{n}", "ni_sn", 0.019, x, 2.251, 0.079, 0.29, 0.826, 0.157)
        pa(f"web{n}", x, 1.41, 2.99, 0.31, 0.69, 0.126)
    save_meshes(dest / "socket.npz", data)
    return pieces


def drill(points, diameter):
    return "\n".join(
        ["M48", "METRIC,TZ", f"T01C{diameter:.4f}", "G90", "%", "T01"]
        + [f"X{x:.5f}Y{y:.5f}" for x, y in sorted(points)]
        + ["M30", ""]
    )


def rotate(x, y, a):
    t = math.radians(a)
    return (x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t))


def logo(layer, x, y, size):
    def line(*points):
        layer.path(0.128 * size, *[(x + u * size, y + v * size) for u, v in points])

    line((0, 0.02), (0.46, 0.94), (0.58, 0.94), (1.04, 0.02))
    line((0.20, 0.365), (0.695, 0.365))
    layer.dot(x + 0.516 * size, y + 0.056 * size, 0.146 * size)


class Board:
    def __init__(self, name, bottom, via_set):
        self.name = name
        self.bottom = bottom
        self.vias = via_set
        self.cu, self.mask, self.ink, self.paste = (Layer(bottom) for i in range(4))
        self.placements = []
        self.overrides = {}
        self.probes = {}
        self.states = {"fitted": [], "dnp": [], "tinned_only": []}
        self.apertures = []
        for x, y in MOUNTS:
            self.gold(x, y, 3.45)
            self.ink.arc(0.115, x, y, 1.96, 0, 360, 56)
        for y in (7.25, 8.70, 10.15, 11.60, 13.05, 14.50, 15.95, 17.40):
            x = 1.39 if bottom else W - 1.39
            self.cu.rect(x, y, 2.31, 0.94)
            self.mask.rect(x, y, 2.39, 1.02)

    def gold(self, x, y, d):
        self.cu.dot(x, y, d)
        self.mask.dot(x, y, d + 0.075)

    def via(self, x, y):
        self.vias.add((round(W - x if self.bottom else x, 4), round(y, 4)))

    def fit(self, ref, pkg, x, y, angle, lands, state="fitted", **extra):
        self.placements.append(
            [
                ref,
                pkg,
                round(W - x if self.bottom else x, 5),
                y,
                (180 - angle) % 360 if self.bottom else angle,
                "B" if self.bottom else "T",
                len(lands),
            ]
        )
        self.states[state].append(ref)
        if extra:
            self.overrides[ref] = extra
        self.probes[ref] = []
        for u, v, w, h in lands:
            u, v = rotate(u, v, angle)
            a, b = x + u, y + v
            if angle % 180 == 90:
                w, h = h, w
            self.cu.rect(a, b, w, h)
            self.mask.rect(a, b, w + 0.075, h + 0.075)
            self.apertures.append((a, b, w, h))
            self.probes[ref].append((a, b))
            if state != "dnp":
                self.paste.rect(a, b, w * 0.90, h * 0.92)

    def passive(self, ref, x, y, angle=0, size="0402", state="fitted", **extra):
        length, w, h = {
            "0402": (1, 0.54, 0.57),
            "0603": (1.6, 0.74, 0.87),
            "0805": (2, 0.91, 1.29),
            "1206": (3.2, 1.04, 1.71),
        }[size]
        self.fit(
            ref,
            ref[0] + size,
            x,
            y,
            angle,
            [(-length * 0.5, 0, w, h), (length * 0.5, 0, w, h)],
            state,
            **extra,
        )

    def ic(self, ref, x, y, n, width, mark):
        lands = []
        for i in range(n):
            d = (i - (n - 1) / 2) * 0.5
            for sign in (-1, 1):
                lands += [(width * 0.5 * sign, d, 0.86, 0.273), (d, width * 0.5 * sign, 0.273, 0.86)]
        c = (width - 2.3) / 4
        lands.extend([(i * c, j * c, c * 1.76, c * 1.76) for i in (-1, 1) for j in (-1, 1)])
        self.fit(
            ref,
            f"QFN-{4 * n}",
            x,
            y,
            0,
            lands,
            kind="qfn",
            body_mm=[width, width, 0.84],
            mark=mark,
            pin1_local=[-width / 2, width / 2],
            window_mm=[width + 0.96] * 2,
            apertures=len(lands),
        )
        t = width / 2 + 0.57
        for a, b in [(-1, -1), (-1, 1), (1, 1), (1, -1)]:
            self.ink.path(
                0.115,
                (x + a * (t - 0.53), y + b * t),
                (x + a * t, y + b * t),
                (x + a * t, y + b * (t - 0.53)),
            )
        self.ink.dot(x - t, y + t - 0.91, 0.34)
        for i in range(n):
            d = (i - (n - 1) / 2) * 0.5
            for a in [0, 90, 180, 270]:
                turn = (i - (n - 1) / 2) * 0.19
                end = 1.54 + abs(turn) * 0.86
                pts = [
                    (width / 2, d),
                    (width / 2 + 0.52, d),
                    (width / 2 + 0.52 + abs(turn), d + turn),
                    (width / 2 + end, d + turn),
                ]
                rot = [rotate(u, v, a) for u, v in pts]
                self.cu.path(0.145, *[(x + u, y + v) for u, v in rot])
                if (i + a // 90) % 3 == 0:
                    self.via(x + rot[-1][0], y + rot[-1][1])

    def job(self):
        return dict(
            identity="ARC 36 / A1 / " + self.name,
            side=self.name,
            mode="assembled",
            gerber="arc36.zip",
            size_mm=[W, H],
            thickness_mm=1.0,
            finish="enig",
            palette="green",
            custom_palette=["0f4b47", "062b2c", "0b3b3c"],
            placements="placement.csv",
            xy_frame="top",
            angle_frame="top",
            expected_refs=[r[0] for r in self.placements],
            **self.states,
            overrides=self.overrides,
            notes=[
                "Original visual calibration coupon. The traces are illustrative. Do not manufacture."
            ],
            shots={
                "hero": {"offset": [-13, -41, 68], "roll": 6, "depth": 0.135},
                "flat": {"ortho": True},
                **(
                    {
                        "@J1": {
                            "offset": [-10, -36, 16],
                            "span": 14,
                            "depth": 0.22,
                            "target": [9.7, 2.1, 1.54],
                            "roll": 4,
                        }
                    }
                    if not self.bottom
                    else {}
                ),
            },
        )


def top_graphics(t, dest):
    ink, cu, mask = t.ink, t.cu, t.mask
    # Both faces share a board outline and drill coordinates.
    for m in (cu, mask):
        logo(m, 5.7, 21.28, 2.55)
        m.text("ATLAS", 9.52, 21.76, 1.56, 0.260, 0.485)
    ink.text("ARC 36", 20.51, 22.06, 1.25, 0.19, 0.30)
    ink.text("A1", 29.04, 22.06, 1.02, 0.165, 0.27)
    ink.path(0.114, (28.11, 21.61), (28.65, 23.49))
    ink.path(0.115, (5.58, 20.44), (30.43, 20.44))
    t.ic("U1", 16, 12.65, 10, 6, "ATLAS\nARC36\n  A1")
    t.ic("U2", 25.94, 9.1, 5, 3.5, "P06")
    ink.text("U1", 10.53, 15.59, 0.61, 0.108)
    ink.text("U2", 28.74, 5.99, 0.56, 0.11)
    # Socket facing the lower board edge. Leads are different materials than the shell.
    lands = [(n - 2.5, 2.36, 0.50, 1.09) for n in range(6)] + [
        (d * 4.46, -0.49, 1.27, 1.945) for d in (-1, 1)
    ]
    t.fit(
        "J1",
        "SOCKET-6",
        9.70,
        2.28,
        0,
        lands,
        kind="cad",
        bounds_mm=[9.90, 4.794, 3.171],
        pads_mm=[a[:2] for a in lands],
        pieces=connector(dest),
        joint_z=0.118,
    )
    ink.text("J1", 15.10, 1.23, 0.76, 0.128)
    ink.dot(6.80, 5.38, 0.33)
    for n in range(6):
        x = 7.2 + n
        y = 5.53 + min(n, 5 - n) * 0.27
        direction = 1 if n >= 3 else -1
        clen = (n if n < 3 else 5 - n) * 0.34 + 0.23
        cu.path(
            0.19,
            (x, 4.64),
            (x, y),
            (x + direction * clen, y + clen),
            (x + direction * clen, 6.9 + clen),
        )
        t.via(x + direction * clen, 6.9 + clen)
    # Index marks and test contacts. This copper is deliberately not an electrical design.
    for n, (y, label) in enumerate(
        zip([7.25 + 1.45 * i for i in range(8)], ["0", "V", "A", "B", "C", "D", "-", "+"])
    ):
        ink.text(label, 32.47, y - 0.30, 0.6, 0.115, 0.25)
        end = 31.7 - 0.8 * (n % 2)
        cu.path(
            0.27 if n in (0, 7) else 0.184, (34.7, y), (32.58, y), (32.14, y + 0.43), (end, y + 0.43)
        )
        t.via(end, y + 0.43)
    ink.path(0.115, (33.87, 18.39), (35.52, 18.39))
    ink.dot(34.84, 18.94, 0.32)
    # Power area
    t.fit(
        "L1",
        "L3225",
        26.37,
        16.78,
        0,
        [(-1.48, 0, 1.24, 2.38), (1.48, 0, 1.24, 2.38)],
        kind="inductor",
        body_mm=[3.42, 2.98, 1.81],
        pitch_mm=2.96,
        mark="2R2",
        mark_mm=0.53,
    )
    ink.text("L1", 25.83, 18.85, 0.62, 0.113)
    for i in range(2):
        t.passive("C" + str(1 + i), 23.64 + 1.9 * i, 13.27, 90, "0805", tone=3 + i)
        t.passive("C" + str(3 + i), 6.67 + 1.89 * i, 15.30, 90, "0805", tone=1 + i * 2)
        t.passive("C" + str(5 + i), 30.11, 15.88 + 1.82 * i, 0, "0603", tone=2 + i)
        t.passive("R" + str(i + 1), 5.49 + 2.58 * i, 11.99, 0, "0603")
        t.passive("R" + str(i + 3), 5.49 + 2.58 * i, 10.72, 0, "0603")
    ink.text("R1", 4.77, 13.00, 0.50, 0.102)
    ink.text("C3", 6.21, 17.42, 0.54, 0.102)
    for i in range(4):
        x = 21.80
        t.passive("C" + str(i + 7), x, 11.37 + i * 1.1, 0, "0402", tone=1 + i)
        t.passive(
            "R" + str(i + 5), 16.24 + i * 1.18, 6.50, 90, "0402", state="dnp" if i == 3 else "fitted"
        )
        t.passive("R" + str(i + 9), 10.39, 11.07 + i * 1.06, 0, "0402")
    ink.text("DNP", 19.09, 4.73, 0.54, 0.108, 0.26)
    ink.path(0.097, (19.05, 5.56), (19.05, 7.49), (20.48, 7.49), (20.48, 5.56))
    for i in range(3):
        t.passive("C" + str(i + 11), 12.06 + 1.53 * i, 18.41, 90, "0603", tone=(i + 2) % 4 + 1)
        t.passive("R" + str(i + 13), 22.41, 16.17 + i * 1.29, 0, "0603")
        t.passive("C" + str(i + 14), 29.68, 7.95 + i * 1.18, 0, "0402", tone=3)
    t.passive("C17", 13.9, 6.6, 90, "0603", tone=3)
    t.passive("R16", 6.43, 8.95, 0, "0603")
    t.passive("C18", 8.92, 8.95, 0, "0603", tone=4)
    for i in range(2):
        t.passive("R" + str(i + 17), 22.04 + i * 1.1, 8.71, 90, "0402")
    t.passive("R19", 2.13, 17.71, 0, "0603", state="tinned_only")
    ink.text("R19", 1.31, 18.74, 0.53, 0.095)
    # Four Kelvin-style plated terminals and a fine-pitch pad row.
    for n in range(4):
        x = 2.07
        y = 8.14 + 2.38 * n
        t.gold(x, y, 1.44)
        cu.path(0.22, (x, y), (3.2, y), (3.94, y + 0.74))
        t.via(3.94, y + 0.74)
    for n in range(7):
        x = 18.18 + n * 1.79
        cu.rect(x, 1.505, 1.125, 1.92)
        mask.rect(x, 1.505, 1.2, 1.995)
        end = 3.0 + 0.53 * (n % 2)
        cu.path(0.202, (x, 1.56), (x, end), (x + 0.65, end + 0.65))
        t.via(x + 0.65, end + 0.65)
    ink.path(0.11, (17, 2.68), (17, 0.64), (17.28, 0.64))
    ink.text("01", 15.23, 2.7, 0.6, 0.106)
    # A ceramic resonator with a brushed metal package.
    lands = [(i * 1.24, j * 0.91, 0.88, 0.78) for i in (-1, 1) for j in (-1, 1)]
    t.fit(
        "Y1",
        "XTAL3225",
        18.87,
        18.37,
        0,
        lands,
        kind="crystal",
        body_mm=[3.20, 2.5, 0.86],
        pads_mm=[p[:2] for p in lands],
        mark="24.000",
    )
    ink.dot(17.25, 16.84, 0.24)
    ink.path(0.105, (27.43, 12.21), (30.67, 12.21))
    ink.text("VIN", 27.73, 13.06, 0.63, 0.12, 0.327)
    for x, y in [(4.97, 16.36), (3.13, 5.86), (32.92, 5.28), (31.53, 20.28)]:
        t.gold(x, y, 0.68)
    for n in range(4):
        yy = 5.2 + n * 0.38
        xx = 22.0 + n * 0.52
        cu.path(0.169, (30.89, yy), (xx + 1.26, yy), (xx, yy + 1.26), (xx, 7.64))
    for j in range(6):
        yy = 14.56 + 0.59 * j
        x = 10.4 + 0.44 * j
        cu.path(0.155, (13, yy), (x, yy), (x - 2.23, yy + 2.23), (4.54 + 0.35 * j, yy + 2.23))
    for i in range(3):
        x = 17.19 + i * 0.52
        cu.path(0.158, (x, 15.5), (x, 16.22 + i * 0.295), (x + 1.02, 17.24 + i * 0.295))
        y = 10.86 + i * 0.42
        cu.path(0.164, (8.54, y), (9.52, y), (10.25, y + 0.73), (13, y + 0.73))
    # intentional step-shaped pours for the two power rails
    for yy in (15.51, 18.57):
        cu.path(
            0.63, (21.1, yy), (23.31, yy), (24.32, 16.88), (27.95, 16.88), (29.21, yy), (30.36, yy)
        )
    for xx in (5.47, 8.08):
        cu.path(0.235, (xx, 10.11), (xx, 12.58), (xx + 0.74, 13.32), (xx + 0.74, 15.9))
    cu.path(0.43, (20.53, 12.9), (22, 12.9), (22.96, 13.86), (25.26, 13.86))
    for x, y in [(x, 19.94) for x in (3.78, 8.79, 19.52, 21.14, 26.95, 30.11)] + [
        (4.51, 14),
        (3.93, 10.84),
        (5.39, 15.32),
        (6.0, 9.89),
        (8.4, 17.50),
        (9.62, 14.9),
        (14, 4.6),
        (10.96, 8.67),
        (29.64, 13.96),
        (28.19, 14),
        (31.09, 14.08),
        (28.6, 18.74),
        (11.23, 16.28),
    ]:
        t.via(x, y)


def bottom_graphics(t):
    ink, cu, mask = t.ink, t.cu, t.mask
    # Side seen directly from the back. Placement data itself is emitted in top coordinates.
    for i in range(8):
        y = 7.25 + 1.45 * i
        ink.text(["0", "V", "A", "B", "C", "D", "-", "+"][i], 3.13, y - 0.30, 0.6, 0.115, 0.25)
        cu.path(0.187, (1.8, y), (4.96, y), (5.72, y - 0.76))
        t.via(5.72, y - 0.76)
    ink.path(0.11, (5.5, 20), (30.5, 20))
    ink.path(0.11, (5.5, 5.13), (30.5, 5.13))
    ink.text("ARC 36", 5.67, 21.63, 1.12, 0.19, 0.318)
    ink.text("REV A1", 14.11, 21.8, 0.84, 0.123, 0.378)
    ink.text("2026", 26.61, 21.83, 0.86, 0.139, 0.3)
    for layer in (cu, mask):
        logo(layer, 8.02, 11.29, 3.29)
    ink.text("ATLAS", 12.92, 11.86, 1.83, 0.26, 0.365)
    ink.text("R E N D E R", 12.94, 10.03, 0.623, 0.108, 0.59)
    for radius, beg, end in [
        (6.23, 35, 130),
        (6.58, 47, 137),
        (6.9, 102, 140),
        (6.23, 217, 318),
        (6.58, 228, 326),
        (6.9, 258, 320),
    ]:
        cu.arc(0.124, 14.99, 12.76, radius, beg, end, 38)
    for n in range(19):
        a = math.radians(38 + 5 * n)
        m = 0.64 if n % 3 == 0 else 0.28
        ink.path(
            0.122, *[(14.99 + r * math.cos(a), 12.76 + r * math.sin(a)) for r in (5.81 - m, 5.81)]
        )
    for i in range(7):
        x = 17.82 - 1.79 * i
        t.gold(x, 2.22, 1.06)
        ink.text(str(i + 1), x - 0.20, 3.26, 0.56, 0.099)
        cu.path(0.2, (x, 2.2), (x, 4.00 + (i % 2) * 0.38), (x + 0.62, 4.62 + (i % 2) * 0.38))
    for j in range(5):
        t.passive(
            "R" + str(20 + j), 30.69, 10.05 + 1.17 * j, 0, "0402", state="dnp" if j == 1 else "fitted"
        )
        t.passive("C" + str(19 + j), 22.68 + j * 1.4, 7.52, 90, "0603", tone=1 + j % 4)
    for i in range(4):
        t.passive("C" + str(24 + i), 23.34 + i * 1.59, 17.82, 90, "0603", tone=2 + i % 3)
    t.ic("U3", 25.73, 12.68, 6, 4, "ARC\n18")
    ink.text("U3", 27.57, 15.86, 0.55, 0.10)
    for n in range(4):
        x = 33.63
        y = 8.14 + 2.38 * n
        t.gold(x, y, 1.44)
        cu.path(0.22, (x, y), (32.7, y), (31.96, y + 0.74))
    ink.text("SIGNAL", 22.85, 2.87, 0.83, 0.147, 0.372)
    ink.path(0.138, (22.82, 2.09), (28.05, 2.09), (29.05, 3.09))
    for a in range(6):
        y0 = 6.49 + a * 0.47
        cu.path(0.149, (5.6, y0), (8.14 + a * 0.53, y0), (10.1 + a * 0.53, y0 - 1.96))
        cu.path(
            0.153,
            (24, 16.4 + 0.49 * a),
            (18.33 + a * 0.51, 16.4 + 0.49 * a),
            (16.85 + a * 0.51, 14.92 + 0.49 * a),
        )
    for x, y in [(6.33, 17.69), (8.06, 7.27), (20.04, 11.29), (20.04, 13.82), (30.91, 19.02)]:
        t.gold(x, y, 0.67)


def generate(dest):
    dest.mkdir(parents=True, exist_ok=False)
    via = set()
    front = Board("top", False, via)
    back = Board("bottom", True, via)
    top_graphics(front, dest)
    bottom_graphics(back)

    def clear(x, y):
        if min(x, y, W - x, H - y) < 0.65:
            return False
        if any(math.hypot(x - a, y - b) < 2.13 for a, b in MOUNTS):
            return False
        if (x < 3.15 or x > 32.83) and 6.12 < y < 18.37:
            return False
        if 7.48 < W - x < 11.97 and 10.51 < y < 15.31:
            return False
        if 16.25 < x < 30.97 and y < 3.14:
            return False
        for t, u in ((front, x), (back, W - x)):
            if t.mask.near(u, y, 0.274) or t.ink.near(u, y, 0.235):
                return False
        return True

    for x in (9.2, 12.84, 14.11, 15.2, 15.95, 16.7, 17.6, 18.07, 20.02, 23.36, 24.98, 27.17, 28.84):
        for y in (5.95, 10.31, 15.14, 19.91):
            if int(x * y) % 5 == 0:
                via.add((x, y))
    for y in (5.68, 18.81):
        for x in (3.81, 5.4, 8.1, 21.16, 31.73, 32.82):
            via.add((x, y))
    dr = []
    for x, y in sorted(via):
        if clear(x, y) and all(math.dist(p, (x, y)) > 0.545 for p in dr):
            dr.append((x, y))
            front.cu.dot(x, y, 0.51)
            back.cu.dot(W - x, y, 0.51)
    outline = Layer()
    outline.box(W / 2, H / 2, W, H, 2.49, 0.1)
    files = {
        "ARC36.GKO": outline.dump(),
        "Drill_PTH_Through.DRL": drill(MOUNTS, 2.13),
        "Drill_PTH_Through_Via.DRL": drill(dr, 0.238),
    }
    out = io.StringIO(newline="")
    rows = csv.writer(out, lineterminator="\n")
    rows.writerow(["Designator", "Footprint", "Mid X", "Mid Y", "Rotation", "Layer", "Pins"])
    for board in (front, back):
        for layer, ext in zip((board.cu, board.mask, board.ink, board.paste), "LSOP"):
            files["ARC36.G" + ("B" if board.bottom else "T") + ext] = layer.dump()
        rows.writerows(board.placements)
        (dest / (board.name + ".json")).write_text(
            json.dumps(board.job(), indent=2) + "\n", encoding="utf8", newline="\n"
        )
    (dest / "placement.csv").write_bytes(out.getvalue().encode("ascii"))
    (dest / "arc36.zip").write_bytes(zip_raw(files))
    opt = front.job()
    for key in (
        "placements",
        "expected_refs",
        "xy_frame",
        "angle_frame",
        "overrides",
        "dnp",
        "tinned_only",
        "fitted",
        "shots",
    ):
        opt.pop(key)
    opt.update(mode="bare", identity="ARC 36 / A1 / bare")
    (dest / "bare.json").write_text(json.dumps(opt, indent=2) + "\n", encoding="utf8", newline="\n")
    print("ARC 36", len(front.placements), "front,", len(back.placements), "back,", len(dr), "vias")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    generate(parser.parse_args().dest)
