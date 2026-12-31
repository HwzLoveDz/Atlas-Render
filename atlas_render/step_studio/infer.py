"""Opt-in visual reconstruction. Never synthesize MPNs, assembly decisions or CPL angles."""

import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

REF = re.compile(r"^[A-Z]{1,12}\d{1,8}[A-Z]?$")
MAX_BYTES = 16 * 1024**2


def _number(n):
    if type(n) not in (float, int) or not -1e6 < n < 1e6:
        raise ValueError("飞针文件含无效坐标或角度")
    return float(n)


def _table(src, name, required):
    block = src.get(name, {})
    if not isinstance(block, dict):
        raise ValueError("飞针文件表结构无效")
    fields, rows = block.get("fields"), block.get("rows")
    if (
        not isinstance(fields, list)
        or not isinstance(rows, list)
        or len(rows) > 200000
        or not all(isinstance(k, str) for k in fields)
        or len(set(fields)) != len(fields)
        or not set(required) <= set(fields)
    ):
        raise ValueError("飞针文件缺少有效的 " + name + " 表或必需字段")
    for r in rows:
        if not isinstance(r, list) or len(r) != len(fields):
            raise ValueError("飞针记录列数不符")
        yield dict(zip(fields, r))


def _easyeda(raw):
    doc = json.loads(raw)
    if not isinstance(doc, dict):
        raise ValueError("飞针 JSON 必须包含 components 和 lengthUnit")
    scale = {"mm": 1.0, "mil": 0.0254}.get(str(doc.get("lengthUnit", "")).strip().lower())
    if not scale:
        raise ValueError("飞针文件单位必须为 mm 或 mil")
    rows = {}
    for r in _table(doc, "components", ("COMPONENT_NAME", "LAYER", "X_COORDINATE", "Y_COORDINATE")):
        ref = str(r["COMPONENT_NAME"]).strip().upper()
        if not REF.fullmatch(ref):
            continue
        layer = str(r["LAYER"]).upper()
        if ref in rows or layer not in ("T", "B"):
            raise ValueError("飞针位号重复或板面不明 " + ref)
        xy = [_number(r[k]) * scale for k in ("X_COORDINATE", "Y_COORDINATE")]
        angle = _number(r["ANGLE"]) if r.get("ANGLE") is not None else None
        rows[ref] = dict(side=layer, xy_mm=xy, deg=angle, pins=[])
    if "pins" in doc:
        for r in _table(doc, "pins", ("PIN_NAME", "PIN_X", "PIN_Y", "LAYER")):
            ref = str(r["PIN_NAME"]).split("_", 1)[0].upper()
            if ref in rows and str(r["LAYER"]).upper() == rows[ref]["side"]:
                rows[ref]["pins"].append([_number(r[k]) * scale for k in ("PIN_X", "PIN_Y")])
    return rows


def _ipc(raw):
    # IPC-D-356A pins are test points, never placement origins. Ignore
    # connectivity, tooling holes, conductor graphics and unassigned vias.
    from gerbonara.ipc356 import FileSettings, Inch, MM, TestRecord

    rows = {}
    settings = None
    for line in raw.decode("ascii", "replace").splitlines():
        if re.match(r"^P\s+UNITS\b", line):
            m = re.fullmatch(r"P\s+UNITS\s+CUST(?:\s+([012]))?\s*", line)
            if not m or settings is not None:
                raise ValueError("IPC-D-356 单位不明确")
            settings = FileSettings()
            settings.unit = MM if m[1] == "1" else Inch
        if not line.startswith(("317", "327", "367")):
            continue
        if not settings or not re.fullmatch(r"A\d\dX[+-]\d{6}Y[+-]\d{6}", line[38:57]):
            raise ValueError("IPC-D-356 缺少 UNITS 或位置字段不完整")
        p = TestRecord.parse(line, settings)
        ref = (p.ref_des or "").strip().upper()
        if not REF.fullmatch(ref) or line.startswith("367"):
            continue
        layer = {0: "*", 1: "T", 2: "B"}.get(p.access_layer)
        if not layer:
            raise ValueError("IPC 多层访问面不明确，请使用明确标注板面的飞针表")
        row = rows.setdefault(ref, dict(side=layer, xy_mm=None, deg=None, pins=[]))
        if row["side"] == "*":
            row["side"] = layer
        if layer not in ("*", row["side"]):
            raise ValueError("同一飞针位号出现在不同层 " + ref)
        row["pins"].append([settings.unit.convert_to(MM, v) for v in (p.x, p.y)])
    return rows


def probe(archive, path=None):
    """Read only one recognized file. Never extract the ZIP or retain net names."""
    if path is not None:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("飞针文件超过 16 MiB")
        name, raw = path.name, path.read_bytes()
    else:
        with ZipFile(archive) as z:
            files = [
                f
                for f in z.infolist()
                if not f.is_dir()
                and (
                    Path(f.filename).name.lower() == "flyingprobetesting.json"
                    or Path(f.filename).suffix.lower() in (".ipc", ".ipc356", ".d356", ".356")
                )
            ]
            if not files:
                return "none", {}
            if len(files) > 1 or files[0].file_size > MAX_BYTES:
                raise ValueError("飞针资料超过 16 MiB 或有多个候选，请用 --probe 指定同版资料")
            name, raw = files[0].filename, z.read(files[0])
    if name.lower().endswith(".json"):
        kind, rows = "FlyingProbeTesting", _easyeda(raw)
    else:
        kind, rows = "IPC-D-356", _ipc(raw)
    if not rows:
        raise ValueError("未读出有效飞针位号，请核对文件格式")
    return kind, rows


def reconstruct(parts, top, source):
    """Use face-oriented, named STEP groups. Emit only review information."""
    kind, probes = source
    side = "T" if top else "B"
    groups = {}
    for part in parts:
        name = part["names"][1].split("~")[0]
        if name == "Board" or part["lo"][2] >= -0.01:
            continue
        ref = name.upper()
        if not REF.fullmatch(ref) or ref in groups and groups[ref][0]["names"][1] != part["names"][1]:
            raise ValueError("辅助重建需要明确且唯一的 STEP 位号，请核对 " + name)
        groups.setdefault(ref, []).append(part)
    if not groups:
        raise ValueError("没有可用于辅助重建的 STEP 位号")
    bom, cpl, placements = {}, {}, {}
    for ref, items in sorted(groups.items()):
        lo = [min(p["lo"][i] for p in items) for i in range(2)]
        hi = [max(p["hi"][i] for p in items) for i in range(2)]
        if top:
            lo[0], hi[0] = -hi[0], -lo[0]
        mid = [(a + b) * 0.5 for a, b in zip(lo, hi)]
        p = probes.get(ref)
        xy, angle, basis = mid, None, "step-only"
        if p:
            if p["side"] not in (side, "*"):
                raise ValueError("飞针与 STEP 板面冲突 " + ref)
            if p["xy_mm"] is not None:
                xy, angle, basis = p["xy_mm"], p["deg"], "step+probe-origin"
                if math.dist(xy, mid) > max(0.50, 0.12 * max(b - a for a, b in zip(lo, hi))):
                    raise ValueError("飞针与 STEP 装配中心不符 " + ref)
            else:
                if not any(
                    all(a - 0.35 <= v <= b + 0.35 for a, b, v in zip(lo, hi, pt)) for pt in p["pins"]
                ):
                    raise ValueError("飞针引脚与 STEP 不重合 " + ref)
                basis = "step+probe-pin"
        # A library name is not an order code. Use only unambiguous family
        # tokens to select the actual contact style, with no replacement body.
        tokens = items[0]["names"][1].upper().split("~")[1:]
        package = next(
            (
                m[0]
                for t in tokens
                if (
                    m := re.search(
                        r"(?<![A-Z])(?:[VTUWH]*QF[P]?N|[VTUWH]*DFN|WSON|SON|SOT)(?=$|[^A-Z])", t
                    )
                )
            ),
            "",
        )
        bom[ref] = dict(ref=ref, fit="UNKNOWN", mpn="", package=package, lcsc="")
        cpl[ref] = dict(ref=ref, side=side, x_mm=xy[0], y_mm=xy[1], deg=angle)
        placements[ref] = dict(basis=basis, xy_mm=[round(q, 5) for q in xy], deg=angle)
    matched = sum(v["basis"] != "step-only" for v in placements.values())
    if probes and not matched:
        raise ValueError("飞针和 STEP 没有同面重合位号，请核对板面、单位和版次")
    unknown = sorted(k for k, p in probes.items() if k not in groups and p["side"] in (side, "*"))
    pins = [dict(ref=k, xy_mm=pt) for k in unknown for pt in probes[k]["pins"]]
    summary = dict(
        source=kind,
        placements=placements,
        matched=matched,
        unmodelled=unknown,
        population="unknown",
        visual_only=True,
    )
    notes = ["辅助重建仅供外观预览。按 STEP 中的模型显示，未确认实装、空贴或物料型号。"]
    if unknown:
        notes.append(
            "飞针有记录但所选面无模型，保留原始焊盘 "
            + ", ".join(unknown[:24])
            + (f" 等 {len(unknown)} 项" if len(unknown) > 24 else "")
        )
    if matched < len(groups):
        notes.append(f"{len(groups) - matched} 个位号只有 STEP 几何，未得到飞针交叉核对")
    return dict(
        bom=bom,
        cpl=cpl,
        bottom=sorted(groups),
        hand_fitted=[],
        marks={},
        print_style={},
        warm_contacts=[],
        chip_sizes_mm={},
        ceramic_tones={},
        excluded=[],
        notes=notes,
        inferred=True,
        unmodelled_pins=pins,
    ), summary
