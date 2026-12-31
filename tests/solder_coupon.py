"""Generate an isolated, unwired top-side solder witness with the STEP interpreter.

Dimensions and part numbers are illustrative. Never use this as fabrication
data. No library files, external fonts, web access or design fixtures needed.
"""

import argparse
import csv
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.TCollection import TCollection_ExtendedString as Text
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorGen, XCAFDoc_ColorSurf

W, H, T = 40.0, 32.0, 1.2
TIN = (0.75, 0.75, 0.75)
MOULD = (0.09, 0.10, 0.12)
WHITE = (1.0, 1.0, 1.0)
# Single-stroke legends. Each pair is XY on a 4 x 6 grid.
GLYPHS = {
    "0": "103041453616050110",
    "1": "052620 0040",
    "2": "0516364544030040",
    "3": "0636454433233342413000",
    "4": "360242 3630",
    "5": "4606033342413000",
    "6": "36160501103041423303",
    "7": "064610",
    "8": "13334445361605041302011030414233",
    "9": "1041444536160504133344",
    "A": "000516364540 0343",
    "B": "000636454433032343423000",
    "C": "4536160501103041",
    "D": "00062645412000",
    "E": "46060040 0333",
    "F": "000646 0333",
    "G": "45361605011030414323",
    "H": "0006 0343 4046",
    "I": "0646 2620 0040",
    "J": "4641301001",
    "K": "0006 0346 0340",
    "L": "060040",
    "M": "0006234640",
    "N": "00064046",
    "O": "103041453616050110",
    "P": "00063645443303",
    "Q": "103041453616050110 2240",
    "R": "00063645443303 2340",
    "S": "453616050413334241301001",
    "T": "0646 2620",
    "U": "060110304146",
    "V": "062046",
    "W": "0600234046",
    "X": "0640 0046",
    "Y": "062346 2320",
    "Z": "06460040",
    "+": "0343 2521",
    "-": "0343",
    "/": "0046",
    ".": "2021",
    " ": "",
}


def xy(x, y):
    return f"X{round(x * 1e5)}Y{round(y * 1e5)}"


class Layer:
    def __init__(self):
        self.apertures = {}
        self.body = []

    def tool(self, code):
        idx = self.apertures.setdefault(code, 10 + len(self.apertures))
        self.body.append(f"D{idx}*")

    def flash(self, x, y, w, h=None):
        self.tool(f"C,{w:.5f}" if h is None else f"R,{w:.5f}X{h:.5f}")
        self.body.append(xy(x, y) + "D03*")

    def stroke(self, pts, width=0.08):
        self.tool(f"C,{width:.5f}")
        self.body.extend(xy(x, y) + ("D01*" if i else "D02*") for i, (x, y) in enumerate(pts))

    def label(self, x, y, s, h=0.67):
        unit = h / 6
        x -= unit * (len(s) * 6 - 2) / 2
        for char in s:
            for stroke in GLYPHS[char].split():
                self.stroke(
                    [
                        (x + int(stroke[i]) * unit, y + int(stroke[i + 1]) * unit)
                        for i in range(0, len(stroke), 2)
                    ],
                    unit * 0.81,
                )
            x += 6 * unit

    def data(self):
        return "\n".join(
            [
                "G04 ATLAS WITNESS - NOT FOR FABRICATION*",
                "%FSLAX35Y35*%",
                "%MOMM*%",
                *[f"%ADD{i}{a}*%" for a, i in self.apertures.items()],
                "G01*",
                *self.body,
                "M02*",
                "",
            ]
        )


def drills(rows):
    ds = sorted({d for x, y, d in rows})
    result = ["M48", "METRIC,TZ", *[f"T{i:02}C{d:.5f}" for i, d in enumerate(ds, 1)], "%", "G90"]
    for i, d in enumerate(ds, 1):
        result += [f"T{i:02}", *[f"X{x:.5f}Y{y:.5f}" for x, y, r in rows if r == d]]
    return "\n".join(result + ["M30", ""])


class Coupon:
    def __init__(self):
        self.doc = TDocStd_Document(Text("MDTV-XCAF"))
        self.tool = XCAFDoc_DocumentTool.ShapeTool_s(self.doc.Main())
        self.colors = XCAFDoc_DocumentTool.ColorTool_s(self.doc.Main())
        self.root = self.tool.NewShape()
        TDataStd_Name.Set_s(self.root, Text("Atlas solder witness"))
        self.copper, self.mask, self.paste, self.silk, self.outline = (Layer() for _ in range(5))
        self.pth, self.vias, self.npth = [], [], []
        self.probes = []
        self.bom = [["位号", "制造商料号", "装配", "封装"]]
        self.cpl = [["位号", "层", "中心X(mm)", "中心Y(mm)", "旋转角度"]]
        self.catalog = {}
        self.shapes = {}

    def cell(self, index, ref, package, caption, fit="FIT"):
        self.ref = ref
        self.x = 5 + 10 * (index % 4)
        self.y = 23.4 - 9 * (index // 4) + (0.28 if index == 6 else 0)
        self.bom.append([ref, "WITNESS-" + ref, fit, package])
        self.cpl.append([ref, "顶层", self.x, self.y, 0])
        self.catalog[ref] = dict(name=caption, xy_mm=[self.x, self.y], package=package)
        self.silk.label(self.x, 19.42 - 9 * (index // 4), caption, 0.59)
        self.name = ref + "~" + package
        self.pin = 0

    def metal(self, x, y, z, w, h, t, color=TIN):
        solid = BRepPrimAPI_MakeBox(
            gp_Pnt(self.x + x - w / 2, self.y + y - h / 2, T + z), w, h, t
        ).Shape()
        self.shapes.setdefault((self.name, color), []).append(solid)

    def cylinder(self, x, y, z, d, t, color):
        axis = gp_Ax2(gp_Pnt(self.x + x, self.y + y, T + z), gp_Dir(0, 0, 1))
        self.shapes.setdefault((self.name, color), []).append(
            BRepPrimAPI_MakeCylinder(axis, d / 2, t).Shape()
        )

    def pad(self, x, y, w, h=None, paste=True, drill=None):
        x += self.x
        y += self.y
        self.copper.flash(x, y, w, h)
        self.mask.flash(x, y, w + 0.08, h + 0.08 if h else None)
        if paste:
            self.paste.flash(x, y, w - 0.06, h - 0.06 if h else None)
        if drill:
            self.pth.append((x, y, drill))
        self.pin += 1
        self.probes.append((self.ref, self.pin, x, y, drill))

    def board(self):
        self.outline.stroke([(0, 0), (W, 0), (W, H), (0, H), (0, 0)], 0.05)
        self.silk.label(9.4, 29.80, "ATLAS / SOLDER", 1.08)
        self.silk.label(23.85, 29.92, "WITNESS 01", 0.76)
        self.silk.stroke([(0.65, 28.6), (39.35, 28.6)], 0.115)
        for x in (10, 20, 30):
            for y in (9.55, 18.55, 27.55):
                self.silk.stroke([(x - 0.4, y), (x + 0.4, y)])
                self.silk.stroke([(x, y - 0.4), (x, y + 0.4)])
        self.silk.label(32, 29.96, "DNP", 0.64)
        self.cell_dnp()
        self.npth = [(38.55, 30.32, 1.18)]
        sheet = BRepPrimAPI_MakeBox(W, H, T).Shape()
        for x, y, d in self.pth + self.vias + self.npth:
            axis = gp_Ax2(gp_Pnt(x, y, -1), gp_Dir(0, 0, 1))
            drill = BRepPrimAPI_MakeCylinder(axis, d / 2, T + 2).Shape()
            sheet = BRepAlgoAPI_Cut(sheet, drill).Shape()
        self.shapes["Board~WITNESS", (0.02, 0.39, 0.24)] = [sheet]

    def cell_dnp(self):
        self.x, self.y = 35.2, 30.26
        self.ref, self.name, self.pin = "R3", "R3~0603", 0
        self.bom.append(["R3", "WITNESS-R3", "DNP", "0603"])
        self.cpl.append(["R3", "顶层", self.x, self.y, 0])
        for x in (-0.70, 0.70):
            self.pad(x, 0, 0.84, 0.94)
            self.metal(x, 0, 0, 0.32, 0.78, 0.39)
        self.metal(0, 0, 0.02, 1.12, 0.78, 0.34, MOULD)

    def save(self, folder):
        for (name, color), parts in self.shapes.items():
            compound = TopoDS_Compound()
            builder = BRep_Builder()
            builder.MakeCompound(compound)
            for p in parts:
                builder.Add(compound, p)
            group = self.tool.AddShape(compound, False)
            TDataStd_Name.Set_s(group, Text(name))
            tint = Quantity_Color(*color, Quantity_TOC_RGB)
            self.colors.SetColor(group, tint, XCAFDoc_ColorGen)
            if len(parts) > 1:
                faces = TopExp_Explorer(compound, TopAbs_FACE)
                while faces.More():
                    self.colors.SetColor(
                        self.tool.AddSubShape(group, faces.Current()), tint, XCAFDoc_ColorSurf
                    )
                    faces.Next()
            self.tool.AddComponent(self.root, group, TopLoc_Location())
        self.tool.UpdateAssemblies()
        writer = STEPCAFControl_Writer()
        writer.SetNameMode(True)
        writer.SetColorMode(True)
        if (
            not writer.Transfer(self.doc, STEPControl_AsIs)
            or writer.Write(str(folder / "Witness.step")) != IFSelect_RetDone
        ):
            raise RuntimeError("STEP export failed")
        for name, rows in (("bom", self.bom), ("cpl", self.cpl)):
            with (folder / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows(rows)
        with ZipFile(folder / "fab.zip", "x") as z:

            def write(name, content):
                z.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)

            for ext, layer in zip(
                ("GTL", "GTS", "GTP", "GTO", "GKO"),
                (self.copper, self.mask, self.paste, self.silk, self.outline),
            ):
                write("Witness." + ext, layer.data())
            for role, rows in (("PTH", self.pth), ("NPTH", self.npth), ("VIA", self.vias)):
                write("Drill_" + role + ".DRL", drills(rows))
            write("Witness.ipc", probe_file(self.probes))
        for name, d in (("layout", self.catalog), ("process", self.process)):
            (folder / (name + ".json")).write_text(json.dumps(d, indent=2) + "\n", "utf8")


def probe_file(rows):
    lines = ["C  ATLAS SOLDER WITNESS", "P  UNITS CUST 1"]
    for ref, pin, x, y, drill in rows:
        code = "317" if drill else "327"
        hole = f"D{round(drill * 1000):04}P" if drill else "      "
        access = "A00" if drill else "A01"
        lines.append(
            f"{code}{'N/C':17}{ref:<6}-{pin:<4} {hole}{access}X{round(x * 1000):+07d}Y{round(y * 1000):+07d}"
        )
    return "\n".join(lines + ["999", ""])


def passive(c, length, width, height, wrap, tone):
    for sign in (-1, 1):
        c.metal(sign * (length - wrap) / 2, 0, 0, wrap, width, height)
        c.pad(sign * length * 0.45, 0, wrap + 0.34, width + 0.18)
    c.metal(0, 0, 0.018, length - 2 * wrap, width, height - 0.036, tone)


def gull(c, n, radius, pitch, w, quad=False):
    size = 2 * radius - 0.05
    c.metal(0, 0, 0.19, size, size if quad else n * pitch, 0.84, MOULD)
    c.cylinder(
        -radius + 0.49,
        (radius if quad else n * pitch / 2) - 0.48,
        1.028,
        0.31,
        0.009,
        (0.22, 0.22, 0.22),
    )
    for sign in (-1, 1):
        for i in range(n):
            for flip in range(1 + int(quad)):

                def place(x, dx, dy):
                    p = (sign * x, (i - (n - 1) / 2) * pitch, dx, dy)
                    return (p[1], p[0], dy, dx) if flip else p

                for x, z, d, t in [
                    (radius + 0.52, 0.008, 0.54, 0.104),
                    (radius + 0.30, 0.103, 0.11, 0.395),
                    (radius + 0.10, 0.43, 0.48, 0.11),
                ]:
                    a, b, d1, d2 = place(x, d, w)
                    c.metal(a, b, z, d1, d2, t)
                c.pad(*place(radius + 0.54, 0.94, w + 0.16))


def flat(c, n, radius, quad):
    c.metal(0, 0, 0.113, radius * 2 - 0.016, radius * 2 - 0.016, 0.67, MOULD)
    c.cylinder(-radius + 0.40, radius - 0.40, 0.781, 0.24, 0.012, (0.23, 0.23, 0.23))
    for sign in (-1, 1):
        for i in range(n):
            y = (i - (n - 1) / 2) * 0.50
            x = sign * (radius - 0.185)
            c.metal(x, y, 0.02, 0.37, 0.245, 0.125)
            c.pad(sign * radius, y, 0.80, 0.30)
            if quad:
                c.metal(y, x, 0.02, 0.245, 0.37, 0.125)
                c.pad(y, sign * radius, 0.30, 0.80)
    if quad:
        c.metal(0, 0, 0.015, 1.55, 1.55, 0.116)
        c.pad(0, 0, 1.66, 1.66, paste=False)
        for i in (-0.40, 0.40):
            for j in (-0.40, 0.40):
                c.paste.flash(c.x + i, c.y + j, 0.68, 0.68)


def build(folder, faults=False):
    c = Coupon()
    c.cell(0, "R1", "0402", "R1 0402")
    passive(c, 1, 0.50, 0.32, 0.20, MOULD)
    c.cell(1, "C1", "0805", "C1 0805")
    passive(c, 2, 1.25, 1.1, 0.30, (0.66, 0.43, 0.27))
    c.cell(2, "Q1", "SOT-23", "Q1 SOT23")
    c.metal(0, 0, 0.19, 1.36, 2.88, 0.86, MOULD)
    for sign, y in [(-1, -0.95), (-1, 0.95), (1, 0)]:
        c.metal(sign * 1.1, y, 0.02, 0.46, 0.40, 0.12)
        c.metal(sign * 0.92, y, 0.12, 0.13, 0.40, 0.40)
        c.metal(sign * 0.77, y, 0.44, 0.34, 0.40, 0.11)
        c.pad(sign * 1.12, y, 0.95, 0.64)
    c.cell(3, "U1", "SOIC-8", "U1 SOIC8")
    gull(c, 4, 1.96, 1.27, 0.42)
    c.cell(4, "U2", "QFN-16", "U2 QFN16")
    flat(c, 4, 1.5, True)
    c.cell(5, "U7" if faults else "U3", "DFN-6", "U7 NO STEP" if faults else "U3 DFN6 WF")
    flat(c, 3, 1, False)
    c.cell(6, "U4", "TQFP-32", "U4 QFP32")
    gull(c, 8, 2.36, 0.55, 0.24, True)
    c.cell(7, "LED1", "LED-2835", "LED1 VIA PAD")
    c.metal(0, 0, 0.12, 3.43, 2.76, 0.56, WHITE)
    c.metal(0, 0, 0.68, 2.79, 2.23, 0.025, (0.91, 0.78, 0.53))
    c.metal(-1.65, -1.17, 0.68, 0.125, 0.38, 0.028, (0.02, 0.38, 0.13))
    for sign in (-1, 1):
        c.pad(sign * 1.31, 0, 1.77, 2.68)
        c.metal(sign * 1.10, 0, 0.02, 1.22, 2.55, 0.12)
        c.vias.append((c.x + sign * 1.915, c.y, 0.31))
    c.process = {
        "wettable_flanks": ["U3"],
        "vias": [
            {"x_mm": x, "y_mm": y, "diameter_mm": d, "side": "top", "finish": finish}
            for (x, y, d), finish in zip(c.vias, ("open", "copper-capped"))
        ],
    }
    c.silk.label(33.11, c.y - 2.45, "OPEN", 0.475)
    c.silk.label(36.91, c.y - 2.45, "CAP", 0.475)
    c.cell(8, "SW1", "SW-SMD", "SW1 CLIP")
    c.metal(0, 0, 0.24, 4.65, 3.2, 1.76, MOULD)
    c.metal(0, -1.71, 0.60, 2.21, 1.18, 0.88, (0.22, 0.23, 0.24))
    c.metal(0, 0.03, 2.0, 4.74, 2.93, 0.12, TIN)
    for sign in (-1, 1):
        c.metal(sign * 1.56, 0.20, 2.119, 0.64, 1.39, 0.016, MOULD)
        c.cylinder(sign * 1.56, 0.21, 2.12, 0.43, 0.047, (0.22, 0.22, 0.22))
    for sign in (-1, 1):
        c.metal(sign * 1.13, 1.87, 0.020, 0.38, 0.89, 0.161)
        c.metal(sign * 1.13, 1.51, 0.14, 0.38, 0.14, 0.56)
        c.pad(sign * 1.13, 1.98, 0.69, 1.22)
        # A folded hold-down with an L-shaped seating face 45 microns
        # above both electrical terminals. All four share one colour group.
        c.metal(sign * 2.46, -0.61, 0.065, 0.22, 1.15, 0.151)
        c.metal(sign * 2.875, -1.065, 0.065, 0.61, 0.24, 0.151)
        c.metal(sign * 2.37, -0.61, 0.198, 0.12, 1.15, 1.91)
        c.pad(sign * 2.78, -0.61, 1.43, 1.65, paste=not (faults and sign == 1))
    c.cell(9, "SW2", "SW-TH", "SW2 THT")
    c.metal(0, 0, 0.18, 4.1, 3.32, 1.31, MOULD)
    c.metal(0, 0, 1.49, 4.12, 3.4, 0.15, TIN)
    for x in (-1.61, 1.61):
        for y in (-1.23, 1.23):
            c.cylinder(x, y, 1.635, 0.42, 0.07, MOULD)
    c.cylinder(0, 0, 1.62, 2.26, 0.81, MOULD)
    for sign in (-1, 1):
        c.pad(sign * 2.72, 0, 1.87, drill=0.94, paste=False)
        c.metal(sign * 2.77, 0, -1.68, 0.31, 0.54, 0.99 + 1.68)
        c.metal(sign * 2.36, 0, 0.79, 0.74, 0.54, 0.20)
        metal = c.shapes[c.name, TIN]
        bend = BRepAlgoAPI_Fuse(metal.pop(), metal.pop())
        bend.SimplifyResult()
        metal.append(bend.Shape())
    c.cell(10, "J1", "PIN-TH", "J1 ROUND")
    for sign in (-1, 1):
        c.pad(sign * 1.27, 0, 1.91, drill=0.95, paste=False)
        c.cylinder(sign * 1.27, 0, -1.6, 0.58, 3.53, TIN)
    c.cell(11, "J2", "CONN-SMD", "J2 ANCHOR")
    c.metal(0, 0, 0.23, 5.39, 3.10, 1.97, WHITE)
    c.metal(0, -1.56, 0.54, 4.43, 0.025, 1.34, (0.05, 0.05, 0.05))
    for x in (-1.5, -0.5, 0.5, 1.5):
        c.pad(x, 1.93, 0.64, 1.51)
        c.metal(x, 1.74, 0.02, 0.33, 1.18, 0.15)
        c.metal(x, 1.46, 0.11, 0.33, 0.18, 0.47)
        c.metal(x, -1.60, 0.88, 0.32, 0.056, 0.22, (1.0, 1.0, 0.0))
    for x in (-2.87, 2.87):
        c.pad(x, -0.43, 1.23, 2.21)
        c.metal(x, -0.43, 0.02, 0.67, 1.56, 0.13)
        c.metal(x * 0.943, -0.43, 0.15, 0.19, 1.56, 0.92)
    c.board()
    if faults:
        # The IPC includes U7. The assembly intentionally has no model for it.
        c.shapes = {k: v for k, v in c.shapes.items() if not k[0].startswith("U7~")}
        c.process["wettable_flanks"] = []
    c.save(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--faults", action="store_true", help="Omit U7 geometry and one SW1 stencil window"
    )
    args = parser.parse_args()
    dest = args.folder.resolve()
    dest.mkdir(parents=True)
    build(dest, args.faults)
