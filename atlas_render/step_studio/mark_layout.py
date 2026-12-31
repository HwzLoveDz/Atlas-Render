"""Package lettering in viewed millimetres. No board name or designator-specific poses."""

import math
import re
from typing import NamedTuple

CRYSTAL = "XL7EL89COI-111YLC-16M"
ST_NOTE = (
    "https://www.st.com/resource/en/technical_note/"
    "tn1433-reference-device-marking-schematics-for-stm32-microcontrollers-and-"
    "microprocessors-stmicroelectronics.pdf#page=25"
)


class Block(NamedTuple):
    package: str
    side: float
    code: str
    size: float
    aspect: float
    # Left edge, first row centre, row pitch, relative to the package centre.
    mm: tuple[float, float, float]
    second: str = ""

    def fits(self, package):
        # Keep the boundary between the pin count and the dimensions (QFN-24_3x3).
        label = re.sub(r"[-_ ]+", "-", package.strip().upper().replace("×", "X"))
        label = re.sub(r"^([A-Z]+)-(?=\d)", r"\1", label)
        label = label.replace("-(", "(")
        side = rf"{int(self.side)}(?:\.0+)?"
        suffix = rf"(?:\({side}X{side}\)|-{side}X{side}|-L{side}-W{side}(?:-.*)?)?"
        return bool(re.fullmatch(self.package + r"(?:-EP)?" + suffix, label))


# Physical fits to the short codes and line arrangements, not lot-specific stamps.
# Each IC is read with its existing index at lower left. No inferred logos.
BLOCKS = {
    "STM32G473CEU6": Block(r"UFQFPN48", 7, "STM32G473\nCEU6", 0.78, 0.94, (-2.22, 1.23, 0.84)),
    "DRV8311HRRWR": Block(r"(?:W?QFN)24", 3, "8311H", 0.48, 0.92, (-0.89, 0.72, 0.54), "TI"),
    "TCAN3413DRBR": Block(r"(?:V?SON)8", 3, "3413", 0.49, 0.92, (-0.83, 0.74, 0.52), "TI"),
}


def square_centres(legend):
    """Independent square flashes on the actual, clipped silk, in camera-side axes."""
    import shapely as sh

    shapes = sh.get_parts(legend)
    area = sh.area(shapes)
    found = []
    for p in shapes[(area >= 0.055) & (area <= 0.49)]:
        if p.geom_type != "Polygon" or p.interiors:
            continue
        rect = p.minimum_rotated_rectangle
        if p.area < 0.92 * rect.area:
            continue
        a, b, c = list(rect.exterior.coords)[:3]
        w, h = math.dist(a, b), math.dist(b, c)
        if min(w, h) >= 0.89 * max(w, h):
            found.append([-p.centroid.x, p.centroid.y])
    return found


def orientation(face, squares):
    """Match a native mould recess to one nearby external silk square, also off-axis."""
    a = face["angle"]
    c, s = math.cos(a), math.sin(a)
    half = min(face["wh"]) / 2

    def corner(point, outside):
        dx, dy = (x - y for x, y in zip(point, face["xy"]))
        u, v = dx * c + dy * s, dy * c - dx * s
        lo, hi = sorted((abs(u), abs(v)))
        if outside:
            if not (half + 0.20 <= hi <= half + 1.0 and half - 0.65 <= lo <= half + 0.26):
                return None
        elif not (0.54 * half <= lo and hi <= 0.965 * half):
            return None
        return ("N" if v > 0 else "S") + ("E" if u > 0 else "W")

    dots = [k for p in face.get("recesses", ()) if (k := corner(p, False))]
    flashes = [k for p in squares if (k := corner(p, True))]
    if len(dots) != 1 or dots != flashes:
        return None
    rotation = math.degrees(a) + {"SW": 0, "NW": -90, "NE": 180, "SE": 90}[dots[0]]
    return dots[0], round(rotation, 3)


def _crystal(row, face, mount, package):
    # A 2016 can may contain very different frequencies, even from the same maker.
    value = re.sub(r"\s+", "", row.get("value", "")).upper()
    if value and not re.fullmatch(r"(?:16(?:\.0+)?M(?:HZ)?|16000KHZ|16000000HZ)", value):
        return None
    if not re.fullmatch(r"(?:SMD|XTAL|CRYSTAL)?20164P?", package):
        return None
    w, h = face["wh"]
    if face["role"] not in ("brushed", "nickel") or not (1.74 <= w <= 2.04 and 1.34 <= h <= 1.62):
        return None
    # Only resolve the half-turn of a measured, non-polar metal lid.
    a = math.degrees(face["angle"])
    turns = round((-mount["deg"] - a) / 180)
    if abs(-mount["deg"] - a - 180 * turns) > 2:
        return None
    return round(a + 180 * turns, 3) % 360


def refine(plan, population, films, faces):
    """Add verified details only after the assembly, print face and direction agree."""
    from .catalog import KNOWN_SKUS

    if plan["setting"] == "source":
        return
    for ref, item in plan["items"].items():
        row = population.get(ref.upper(), {})
        mpn = row.get("mpn", "").strip().upper()
        if mpn not in BLOCKS and mpn != CRYSTAL:
            continue
        sku = KNOWN_SKUS[mpn]
        if (
            row.get("fit", "FIT") != "FIT"
            or row.get("marking", "").strip()
            or row.get("lcsc", "").strip().upper() not in ("", sku)
            or item.get("sku") != sku
            or item.get("lookup") == "mismatch"
            or item.get("basis") in ("parts-file", "bom")
            or ref in films["marks"]
        ):
            continue
        face, mount = faces.get(ref), films["refs"].get(ref)
        if not face or not mount or face["coverage"] < 0.93 or mount["offset"] > 0.08:
            continue
        x, y = mount["xy"]
        if math.dist(face["xy"], (-x, y)) > 0.09:
            continue
        package = row.get("package", "")
        photo = "https://www.lcsc.com/product-detail/" + sku + ".html"
        if mpn == CRYSTAL:
            if item["family"] != "crystal" or item["basis"] != "unresolved":
                continue
            angle = _crystal(row, face, mount, re.sub(r"[-_ ]", "", package.upper()))
            if angle is None:
                continue
            plan["marks"][ref] = "YXC\n16.000"
            plan["styles"][ref] = dict(angle=angle, size=0.26, aspect=0.98)
            item.update(basis="product-photo", reference=photo, layout_source="metal-lid+cpl")
        else:
            block = BLOCKS[mpn]
            published = plan["catalog"].get(f"{sku} {mpn}", {}).get("device_marking")
            if (
                item["family"] != "chip"
                or face["role"] != "epoxy"
                or plan["marks"].get(ref) != block.code
                or (published and published != block.code)
                or not block.fits(package)
                or any(abs(length - block.side) > 0.1 for length in face["wh"])
                or ref in films.get("reflow", {}).get("profiles", {})
            ):
                continue
            match = orientation(face, films.get("legend_squares", ()))
            if not match:
                item["layout_fallback"] = "index-not-confirmed"
                continue
            corner, angle = match
            style = dict(angle=angle, size=block.size, aspect=block.aspect, block_mm=block.mm)
            if block.second:
                plan["marks"][ref] += "\n" + block.second
                item["secondary_basis"] = "product-photo"
            plan["styles"][ref] = style
            item.update(
                layout_source="step-recess+silkscreen",
                layout_reference=photo if block.second else ST_NOTE,
                native_corner=corner,
            )
        item["omitted_fields"] = ["year", "lot"]
