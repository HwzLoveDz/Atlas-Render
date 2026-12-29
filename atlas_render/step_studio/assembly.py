"""Map STEP product and occurrence names to rendering groups, without moving XY."""

import re
from collections import defaultdict
from itertools import zip_longest

import numpy as np


_REF = re.compile(r"(?:[A-Za-z]{1,9}\d{1,6}[A-Za-z]?)(?=$|[\s:~_(])")
_BOARD = re.compile(
    r"(?:^|[\s_.~:-])(?:pcb|board|substrate|laminate|pcbboard|板体|电路板)(?:$|[\s_.~:-])", re.I
)


def designator(instances, names):
    # KiCad assigns the reference to the NAUO occurrence, not the shared PRODUCT.
    # Do not let a sub-assembly's screw or pin number replace its parent reference.
    # Resolve a component name before considering its child models. Some
    # exporters give the parent the reference and label every child NAUO1.
    for level in zip_longest(instances, names, fillvalue=""):
        for token in level:
            token = token.strip()
            m = _REF.match(token)
            if m and not re.fullmatch(
                r"(?:PCB|BOARD|NAUO|SOT|QFN|DIP|ISO|SOIC|STEP|PART|BODY|SOLID|PIN|LEDGE|FACE|SHAPE|COMPONENT|STM|ESP|ATMEGA|ESPRESSIF|RP|SOD|LQFP|TSSOP|DFN|BGA|QFP|QFN|MSOP|TQFP|WSON|TO|SC|HTSSOP|TSOP|SO|SOIC|MODULE|ICSOCKET)\d+",
                m[0],
                re.I,
            ):
                return m[0]
    return None


def _planar(part, arrays):
    """Require substantial planar top and underside, not just a wide bounding box."""
    k = part["key"]
    pts, faces = arrays[k + "v"], arrays[k + "f"]
    x, y, z = np.asarray(part["hi"]) - part["lo"]
    if not (min(x, y) >= 3 and 0.06 <= z <= min(8.0, min(x, y) * 0.45)):
        return False
    for level in (part["lo"][2], part["hi"][2]):
        plane = faces[(np.abs(pts[:, 2] - level) < 1e-5)[faces].all(axis=1)]
        if not len(plane):
            return False
        tri = pts[plane, :2].astype(float)
        a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        area = abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() * 0.5
        if area < 0.16 * x * y:
            return False
    return True


def seating_plane(parts):
    """Detect a common gap between the laminate and the assembly datum.
    Require a strong consensus across independent occurrences. A single floating
    part must never determine the solder height or relocate another component.
    """
    offsets = {}
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if not p.get("source_names") or not re.fullmatch(r"(?:C|R|D|Q|U|F|L|IC)\d+", ref, re.I):
            continue
        if p["lo"][2] >= -0.03 or p["hi"][2] > 0.025:
            continue
        offsets[ref] = min(-p["hi"][2], offsets.get(ref, float("inf")))
    if len(offsets) < 4:
        return 0.0
    samples = np.array(list(offsets.values()))
    datum = float(np.median(samples))
    if not 0.035 <= datum <= 0.16 or (np.abs(samples - datum) < 0.008).mean() < 0.75:
        return 0.0
    datum = round(datum, 5)
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if ref in offsets and abs(offsets[ref] - datum) < 0.008:
            p["seat_mm"] = round(offsets[ref], 5)
    return datum


def normalize_assembly(parts, arrays, *, kicad=False):
    """Leave EasyEDA groups intact. Require one identifiable flat PCB for other exporters."""
    native = all(len(p["names"]) > 1 for p in parts) and any(
        p["names"][1].startswith("Board~") for p in parts
    )
    if native:
        board = [p for p in parts if p["names"][1].startswith("Board~")]
        if len({p["names"][1] for p in board}) != 1:
            raise ValueError("STEP 有多个 Board~，请单独导出主板装配")
        label = "EasyEDA"
        unnamed = 0
    else:

        def area(p):
            x, y, _ = np.asarray(p["hi"]) - p["lo"]
            return x * y

        # The board can be called <file>_PCB. A child module can itself contain a pcb.
        # Compare only independent leaves, and don't guess when top-level boards tie.
        pool = sorted(parts, key=area, reverse=True)
        candidates = []
        tested = set()
        for p in pool:
            path = tuple(p["branch"])
            if path not in tested and area(p) >= area(pool[0]) * 0.35 and _planar(p, arrays):
                candidates.append(p)
                tested.add(path)
        named = [
            p
            for p in candidates
            if any(_BOARD.search(x) for key in ("names", "instances") for x in (p[key][1:] or p[key]))
        ]
        clear = [
            p
            for p in named
            if not designator(p["instances"][1:-1], () if kicad else p["names"][1:-1])
        ]
        options = clear or named or candidates
        if not options or len({tuple(p["branch"]) for p in parts}) < 2:
            raise ValueError("需含独立板体与器件的装配 STEP（板面平行 XY），不能使用单个合并实体")
        selected = options[0]
        if (len(options) > 1 and area(options[1]) >= 0.62 * area(selected)) or (
            not named and (area(selected) < 0.95 * area(pool[0]) or len(candidates) > 1)
        ):
            raise ValueError("STEP 存在多个可能的主板，请只导出单板，或将板体命名为 PCB")
        board = [p for p in parts if p["branch"] == selected["branch"]]
        base = selected["lo"][2]
        cap = selected["hi"][2]
        if any(p["lo"][2] < base - 1e-4 or p["hi"][2] > cap + 1e-4 for p in board):
            raise ValueError("STEP 板体含有额外凸起，请单独导出 PCB 及器件")
        if not any(
            (p not in board and (p["hi"][2] > cap + 0.03 or p["lo"][2] < base - 0.03)) for p in parts
        ):
            raise ValueError("未找到凸出板面的装配器件，请导出带模型的 STEP")
        if not named:
            peers = {
                tuple(p["branch"])
                for p in parts
                if designator(p["instances"][1:] or p["instances"], p["names"][1:] or p["names"])
            }
            # Older KiCad exports use numeric instance IDs and a single unnamed
            # board ("COMPOUND"). Accept that case only with a dominant, flat
            # board and multiple independent components, never infer part IDs.
            old_kicad = (
                kicad and len(candidates) == 1 and len({tuple(p["branch"][:2]) for p in parts}) >= 4
            )
            if len(peers) < 2 and not old_kicad:
                raise ValueError("未能确认板体，请将板体命名为 PCB 并保留装配位号")
        aliases = {}
        used = defaultdict(set)
        for p in parts:
            names = p["names"]
            path = tuple(p["branch"])
            p["source_names"] = names
            if p in board:
                p["names"] = ["Assembly", "Board~PCB"]
                continue
            start = 1 if len(path) > 1 else 0
            ref = designator(p["instances"][start:], () if kicad else names[start:])
            if not ref:
                ref = aliases.setdefault(path[: start + 1], f"@part{len(aliases) + 1}")
            else:
                used[ref.upper()].add(path[: start + 1])
            p["names"] = ["Assembly", ref + "~" + "~".join(names[start:])]
        unnamed = len(aliases)
        label = "KiCad" if kicad else "STEP"
    low = min(p["lo"][2] for p in board)
    high = max(p["hi"][2] for p in board)
    if abs(low) > 1e-6:
        for p in parts:
            v = arrays[p["key"] + "v"]
            v[:, 2] -= low
            p["lo"], p["hi"] = v.min(0).tolist(), v.max(0).tolist()
    result = dict(
        adapter=label,
        z_origin_mm=round(low, 6),
        thickness_mm=round(high - low, 6),
        unnamed_groups=unnamed,
    )
    if not native:
        result.update(
            board_rule="name+planes"
            if named
            else ("dominant+planes+refs" if used else "dominant+planes+assembly"),
            ambiguous_refs=sorted(k for k, v in used.items() if len(v) > 1),
        )
    return result
