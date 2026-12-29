"""Normalize one trusted BOM/CPL pair before tessellating STEP. Never guess missing parts."""

import csv
import io
import json
import math
import re
import unicodedata
import zipfile
from xml.etree.ElementTree import ParseError

from ..engine.tables import rows

ALIASES = {
    "ref": "ref|designator|reference|references|refdes|位号|器件位号|元件位号|元件编号",
    "lcsc": "lcsc|lcsc part|lcsc part number|lcsc part #|lcsc id|lcsc编号|立创编号|立创商城编号|立创料号|供应商编号|供应商料号|supplier part|supplier part number|supplier part #|jlcpcb part #",
    "description": "description|lcsc part name|物料描述|描述|品名|商品名称",
    "value": "value|val|参数|数值|值|阻值|电感量|标称值|comment",
    "marking": "top marking|device marking|marking|top mark|顶标|器件顶标|本体丝印|芯片丝印",
    "tolerance": "tolerance|精度|公差|误差",
    "mpn": "mpn|manufacturer part|manufacturer part number|manufacturer part #|制造商料号|原生制造商料号|制造商型号|厂家型号|型号|物料型号|料号|part number",
    "package": "package|footprint|封装|封装名称|供应商封装|封装名|封装型号",
    "fit": "fit|装配|装配状态|是否贴装|贴装|是否装配|是否焊接|populate|fitted|dnp",
    "side": "side|layer|层|层别|板面|所在层|贴装层|面",
    "x_mm": "x|x_mm|posx|mid x|center x|centre x|中心x|中心坐标x|x坐标|坐标x|参考点x|ref x|元件中心x",
    "y_mm": "y|y_mm|posy|mid y|center y|centre y|中心y|中心坐标y|y坐标|坐标y|参考点y|ref y|元件中心y",
    "deg": "deg|rotation|angle|rot|角度|旋转角度|旋转|旋转角|贴装角度",
}
UNITS = {
    "mm": 1.0,
    "mil": 0.0254,
    "in": 25.4,
    "inch": 25.4,
    "毫米": 1.0,
    "英寸": 25.4,
    "密耳": 0.0254,
}


def norm(s):
    return re.sub(r"[\s_()°\[\]-]+", "", unicodedata.normalize("NFKC", str(s)).lower().strip())


def measure(value, unit, where):
    m = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([a-z\u4e00-\u9fff]*)", value.lower().strip())
    if not m or (m[2] and m[2] not in UNITS) or (unit and m[2] and UNITS[unit] != UNITS[m[2]]):
        raise ValueError(f"{where} 坐标或单位冲突 {value!r}，请标明 mm、mil 或 in。")
    v = float(m[1]) * UNITS[m[2] or unit or "mm"]
    if not math.isfinite(v):
        raise ValueError(f"{where} 非有限坐标")
    return v


def sheet(p):
    if p.stat().st_size > 32 * 1024**2:
        raise ValueError("表格大于 32 MiB，请只保留当前装配表")
    if p.suffix.lower() == ".xlsx":
        try:
            return rows(p)
        except (
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
            ParseError,
            zipfile.BadZipFile,
        ) as exc:
            raise ValueError(f"{p.name} 需要单工作表、无公式的 XLSX 或 CSV。{exc}") from exc
    if p.suffix.lower() != ".csv":
        raise ValueError(f"{p.name} 需要 CSV 或 XLSX")
    raw = p.read_bytes()
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            s = raw.decode("gb18030")
        except UnicodeDecodeError:
            if raw.startswith(b"Altium Designer Pick and Place Locations"):
                # Some exports mix Windows-1252 and UTF-8 in human-readable
                # comments. Preserve bytes and use only the ASCII placement fields.
                s = raw.decode("latin-1")
            else:
                raise ValueError(f"{p.name} 请另存为 UTF-8 CSV") from None
    altium = s.startswith("Altium Designer Pick and Place Locations")
    if altium:
        rows_in = s.splitlines(keepends=True)
        start = next(
            (
                i
                for i, r in enumerate(rows_in[:32])
                if re.match(r'^"?Designator"?[,;\t]', r.strip(), re.I)
            ),
            None,
        )
        if start is None:
            raise ValueError(f"{p.name} 找不到 Altium 贴装表头 Designator")
        s = "".join(rows_in[start:])
    line = s.partition("\n")[0]
    try:
        return list(csv.reader(io.StringIO(s), delimiter=max(",;\t", key=line.count), strict=True))
    except csv.Error as exc:
        # Some Altium pick-and-place exports leave the inch sign unescaped in
        # the trailing description. Keep strict parsing for the identity and
        # placement columns. The last free-text column is never used.
        if altium:
            parsed = list(csv.reader(io.StringIO(s), delimiter=max(",;\t", key=line.count)))
            if (
                parsed
                and norm(parsed[0][-1]) == "description"
                and all(len(row) == len(parsed[0]) for row in parsed)
                and all('"' not in cell for row in parsed for cell in row[:-1])
            ):
                return [row[:-1] for row in parsed]
        raise ValueError(f"{p.name} CSV 格式错误 {exc}") from exc


def identify(header, key):
    names = [norm(x) for x in ALIASES[key].split("|")]
    candidates = []
    for i, col in enumerate(header):
        name = norm(col)
        unit = ""
        if key in ("x_mm", "y_mm"):
            for suffix in UNITS:
                if name.endswith(suffix) and name[: -len(suffix)] in names:
                    unit = suffix
                    name = name[: -len(suffix)]
                    break
        if key == "deg":
            name = re.sub(r"(deg|度)$", "", name) if name.endswith("deg") and name != "deg" else name
        if name in names:
            candidates.append((names.index(name), i, unit))
    if candidates:
        candidates.sort()
        if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
            raise ValueError(f"重复表头 {key}")
        return candidates[0][1:]


def read(p, kind, *, optional=False):
    table = sheet(p)
    if not table:
        raise ValueError(f"{p.name} 文件为空")
    cols = table[0]
    bom = kind == "BOM"
    fields = ["ref", "mpn", "package", "fit"] if bom else ["ref", "side", "x_mm", "y_mm", "deg"]
    mapping = {k: identify(cols, k) for k in fields}
    # Some BOM templates store the C number in "LCSC Part Name".
    # Treat it as an ID only for a syntactically valid part number.
    alternate = next((i for i, h in enumerate(cols) if norm(h) == "lcscpartname"), None)
    to_pcb = next(
        (i for i, n in enumerate(cols) if norm(n) in ("topcb", "converttopcb", "转pcb", "转入pcb")),
        None,
    )
    missing = [
        k
        + " / "
        + {
            "ref": "位号",
            "mpn": "制造商料号",
            "package": "封装",
            "side": "层",
            "x_mm": "中心X(mm)",
            "y_mm": "中心Y(mm)",
            "deg": "旋转角度",
        }[k]
        for k, v in mapping.items()
        if not v
        and k != "fit"
        and not (bom and k == "mpn" and (optional or identify(cols, "lcsc") or alternate is not None))
    ]
    if missing:
        raise ValueError(
            f"{kind} {p.name} 缺列 "
            + ", ".join(missing)
            + f"。请参照 samples/FOC_Pocket2/{kind.lower()}.csv"
        )
    seen = {}
    data = {}
    notes = []
    if bom and not mapping["fit"]:
        notes.append("BOM 无装配列，表内位号均按实装核对；请显式标出 DNP。")
    if not bom and not mapping["x_mm"][1] and not mapping["y_mm"][1]:
        notes.append("CPL 无单位的数值按 mm 读取。")
    if bom:
        mapping.update(
            {
                key: identify(cols, key)
                for key in ("lcsc", "value", "marking", "tolerance", "description")
            }
        )
    for no, line in enumerate(table[1:], 2):
        if not any(str(s).strip() for s in line):
            continue
        where = f"{kind} {p.name} 第 {no} 行"
        rec = {
            k: str(line[m[0]]).strip() if m and m[0] < len(line) else "" for k, m in mapping.items()
        }
        refs = re.split(r"[\s,，、;；]+", rec["ref"]) if bom else [rec["ref"]]
        if not rec["ref"] or any(not re.fullmatch(r"[\w.+/-]+", x) for x in refs):
            raise ValueError(f"{where} 请填写独立位号，BOM 合并位号用逗号分开")
        if bom:
            if not rec["lcsc"] and alternate is not None and alternate < len(line):
                code = str(line[alternate]).strip().upper()
                if re.fullmatch(r"C[1-9][0-9]{2,8}", code):
                    rec["lcsc"] = code
            fit = rec["fit"].upper()
            if (
                to_pcb is not None
                and to_pcb < len(line)
                and norm(line[to_pcb]) in ("0", "no", "否", "false", "不转")
            ):
                fit = "EXCLUDE"
            if mapping["fit"] and norm(cols[mapping["fit"][0]]) == "dnp":
                if fit in ("YES", "Y", "TRUE", "1", "是", "X"):
                    fit = "DNP"
                elif fit in ("NO", "N", "FALSE", "0", "否"):
                    fit = "装配"
            # Hand-fitted modules and headers still require an explicit reference,
            # footprint, position and a matching STEP body. Do not invent a part number.
            if fit in ("HAND", "HAND-FITTED", "手焊", "手工装配"):
                rec["hand_fitted"] = True
                fit = "FIT"
            if fit in (
                "DNP",
                "DNI",
                "DNL",
                "NOT FITTED",
                "NO",
                "N",
                "FALSE",
                "0",
                "不装",
                "不装配",
                "不贴",
                "不贴装",
                "不焊接",
                "空贴",
                "否",
                "未装",
                "NC",
            ):
                rec["fit"] = "DNP"
            elif fit in ("PCB自制", "外置带线探头", "EXCLUDE", "机械", "非贴装"):
                rec["fit"] = "EXCLUDE"
            elif fit in (
                "",
                "1",
                "Y",
                "TRUE",
                "YES",
                "是",
                "装配",
                "自备装配",
                "贴装",
                "实装",
                "装",
                "焊接",
                "FIT",
                "FITTED",
                "SMT",
            ):
                rec["fit"] = "FIT"
            else:
                raise ValueError(f"{where} 未知装配状态 {fit}，请使用 FIT、DNP 或 EXCLUDE")
        else:
            s = norm(rec["side"])
            if s in (
                "bottom",
                "bottomlayer",
                "bot",
                "back",
                "b",
                "底层",
                "所选面",
                "背面",
                "bottomside",
            ):
                rec["side"] = "B"
            elif s in ("top", "toplayer", "front", "t", "顶层", "顶面", "正面", "topside"):
                rec["side"] = "T"
            else:
                raise ValueError(f"{where} 未知板面 {s}，请用 B 或 T")
            for k in ("x_mm", "y_mm"):
                rec[k] = measure(rec[k], mapping[k][1], where)
            try:
                deg = float(rec["deg"].rstrip("°度"))
            except ValueError:
                deg = math.nan
            if not math.isfinite(deg):
                raise ValueError(f"{where} 旋转角度应为有限数值")
            rec["deg"] = deg
        for ref in refs:
            key = ref.upper()
            if key in seen:
                n, prev = seen[key]
                raise ValueError(f"{where} 位号 {ref} 与第 {n} 行重复。{prev} ↔ {rec}")
            seen[key] = (no, rec)
            data[key] = dict(rec, ref=ref)
    if not data:
        raise ValueError(f"{p.name} 无数据行")
    return data, notes


def print_data(p, *, include_contacts=False, include_finish=False):
    if not p:
        if include_finish:
            return {}, {}, [], {}, {}
        return ({}, {}, []) if include_contacts else ({}, {})
    try:
        obj = json.loads(p.read_text(encoding="utf-8-sig"))
        marks = obj["marks"]
        if not isinstance(marks, dict) or len({k.upper() for k in marks}) != len(marks):
            raise ValueError
        for v in marks.values():
            if (
                not isinstance(v, str)
                or len(v.split("\n")) > 2
                or any(
                    not 0 < len(line.strip()) <= 10 or len(line) > 10 or not line.isprintable()
                    for line in v.split("\n")
                )
            ):
                raise ValueError
        styles = obj.get("style", {})
        if not isinstance(styles, dict) or not styles.keys() <= marks.keys():
            raise ValueError
        for style in styles.values():
            if not isinstance(style, dict) or style.keys() - {
                "angle",
                "size",
                "bar",
                "index",
                "aspect",
            }:
                raise ValueError
            for key, a, b in (("size", 0.05, 2), ("angle", -360, 360), ("aspect", 0.6, 1.25)):
                if key in style and (
                    type(style[key]) not in (float, int) or not a <= style[key] <= b
                ):
                    raise ValueError
            if type(style.get("bar", False)) is not bool:
                raise ValueError
            if style.get("index", "none") not in ("none", "NW", "NE", "SW", "SE"):
                raise ValueError
        contacts = obj.get("warm_contacts", [])
        if (
            not isinstance(contacts, list)
            or any(not isinstance(ref, str) or not ref.strip() for ref in contacts)
            or len(set(r.upper() for r in contacts)) != len(contacts)
        ):
            raise ValueError
        sizes = obj.get("chip_sizes_mm", {})
        tones = obj.get("ceramic_tones", {})
        if not isinstance(sizes, dict) or not isinstance(tones, dict):
            raise ValueError
        for mpn, dims in sizes.items():
            if (
                not mpn.strip()
                or not isinstance(dims, list)
                or len(dims) != 3
                or not all(type(v) in (int, float) and 0.04 <= v <= 4.0 for v in dims)
            ):
                raise ValueError
        if len(set(r.upper() for r in tones)) != len(tones) or any(
            type(t) is not int or not 1 <= t <= 4 for t in tones.values()
        ):
            raise ValueError
        if include_finish:
            return marks, styles, contacts, sizes, tones
        return (marks, styles, contacts) if include_contacts else (marks, styles)
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            '顶标应为 JSON 对象，如 {"marks":{"U3":"CLG6"}}，每项最多两行，每行 1 至 10 个可打印字符。请核对 style、warm_contacts、chip_sizes_mm 和 ceramic_tones。'
        ) from None


def marks_file(p):
    return print_data(p)[0]


def normalize(bom, cpl, parts, side="B"):
    b, bn = read(bom, "BOM")
    c, cn = read(cpl, "CPL")
    marks, styles, contacts, sizes, tones = print_data(parts, include_finish=True)
    ignored = sorted(k for k, v in b.items() if v["fit"] == "EXCLUDE")
    wanted = {k for k, v in b.items() if v["fit"] == "FIT"}
    absent = wanted - c.keys()
    missing = {k for k, v in c.items() if v["side"] == side} - b.keys()
    if absent or missing:
        raise ValueError(
            "BOM / CPL 位号不一致。缺少 CPL "
            + str(sorted(absent))
            + "，所选面缺少 BOM "
            + str(sorted(missing))
            + "。请给完整坐标或所选面配对表。"
        )
    bottom = {k for k in wanted if c[k]["side"] == side}
    if not bottom:
        raise ValueError("没有所选面实装器件，请检查层名和装配列")
    for k in sorted(bottom):
        if b[k].get("hand_fitted") and not b[k]["package"]:
            raise ValueError(f"BOM 手焊件 {k} 需要封装")
        if (
            not b[k].get("hand_fitted")
            and not b[k]["mpn"]
            and not re.fullmatch(r"C[1-9][0-9]{2,8}", b[k].get("lcsc", "").upper())
        ):
            raise ValueError(f"BOM {k} 缺少制造商料号或有效立创编号")
        if not b[k]["package"]:
            bn.append(f"BOM {k} 封装列为空，保留 STEP 外形，不替换封装材质。")
    for missing_mpn in sorted(set(sizes) - {b[ref]["mpn"] for ref in bottom}):
        bn.append(f"外观尺寸未匹配到所选面实装料号 {missing_mpn}")
    for ref in tones:
        if ref.upper() not in bottom or not re.fullmatch(r"C\d+", ref.upper()):
            raise ValueError(f"陶瓷色号 {ref} 没有匹配的所选面实装电容")
    for ref in marks:
        if ref.upper() not in bottom:
            raise ValueError(f"顶标 {ref} 没有匹配的所选面实装位号")
    for ref in contacts:
        if ref.upper() not in bottom or not ref.upper().startswith(("J", "CN")):
            raise ValueError(f"触点外观 {ref} 没有匹配的所选面实装连接器")
    return dict(
        bom=b,
        cpl=c,
        bottom=sorted(bottom),
        hand_fitted=sorted(k for k in bottom if b[k].get("hand_fitted")),
        marks=marks,
        print_style=styles,
        warm_contacts=contacts,
        chip_sizes_mm=sizes,
        ceramic_tones={r.upper(): t for r, t in tones.items()},
        excluded=ignored,
        notes=bn + cn,
    )


def match(data, visible):
    lookup = {x.upper(): x for x in visible}
    if len(lookup) != len(visible):
        raise ValueError("STEP 位号大小写重复")
    want = set(data["bottom"])
    if want != set(lookup):
        raise ValueError(
            f"所选面装配不一致。STEP 缺失 {sorted(want - lookup.keys())}，未计划或空贴却有模型 {sorted(lookup.keys() - want)}。请核对同版资料和 DNP。"
        )
    return lookup


def filter_population(parts, bom, cpl):
    """Remove only named DNP instances from the transient tessellation index."""
    groups = {}
    for part in parts:
        name = part["names"][1]
        ref = name.split("~", 1)[0].upper()
        if ref == "BOARD" or bom.get(ref, {}).get("fit") != "DNP":
            continue
        groups.setdefault(ref, set()).add(name)
    board_top = max(
        (p["hi"][2] for p in parts if p["names"][1].startswith("Board~") and "hi" in p), default=None
    )
    for ref, names in groups.items():
        if len(names) != 1:
            raise ValueError(f"空贴位号 {ref} 对应多个 STEP 实例")
        if (
            board_top is not None
            and cpl.get(ref, {}).get("side") == "B"
            and any(p["names"][1] in names and p["hi"][2] > board_top + 0.01 for p in parts)
        ):
            raise ValueError(f"空贴位号 {ref} 的 CPL 底面与 STEP 顶面冲突")
        if cpl.get(ref, {}).get("side") == "T" and any(
            p["names"][1] in names and p["lo"][2] < -0.01 for p in parts
        ):
            raise ValueError(f"空贴位号 {ref} 的 CPL 顶面与 STEP 底面冲突")
    removed = {name for names in groups.values() for name in names}
    return [p for p in parts if p["names"][1] not in removed], sorted(groups)
