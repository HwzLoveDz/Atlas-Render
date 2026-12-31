"""Explicit, face-specific via finish declarations. Never infer filling from paste."""

import json
import re
import shapely as sh

FINISHES = ("auto", "open", "tented", "ink-plugged", "copper-capped")
FIELDS = {"side", "x_mm", "y_mm", "diameter_mm", "finish"}


def validate(data):
    if not isinstance(data, dict) or data.keys() - {
        "via_finish",
        "vias",
        "through_holes",
        "wettable_flanks",
    }:
        raise ValueError("工艺文件只接受 via_finish、vias、through_holes 和 wettable_flanks")
    mode = data.get("via_finish", "auto")
    if mode not in FINISHES or not isinstance(data.get("through_holes", True), bool):
        raise ValueError("请核对过孔处理类型和 through_holes 布尔值")
    refs = data.get("wettable_flanks", [])
    if not isinstance(refs, list) or any(
        not isinstance(k, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,31}", k) for k in refs
    ):
        raise ValueError("wettable_flanks 须为已确认具有可润湿侧翼的位号列表")
    refs = [k.upper() for k in refs]
    if len(set(refs)) != len(refs):
        raise ValueError("可润湿侧翼位号重复")
    entries = data.get("vias", [])
    if not isinstance(entries, list) or len(entries) > 20000:
        raise ValueError("vias 须为逐孔工艺列表")
    for item in entries:
        if (
            not isinstance(item, dict)
            or set(item) != FIELDS
            or item["side"] not in ("top", "bottom")
            or item["finish"] not in FINISHES
            or any(
                type(item[k]) not in (float, int) or not -1e6 < item[k] < 1e6
                for k in ("x_mm", "y_mm", "diameter_mm")
            )
            or item["diameter_mm"] <= 0
        ):
            raise ValueError(
                "逐孔工艺请填写 side、x_mm、y_mm、diameter_mm 和 finish，使用顶视毫米坐标"
            )
    return dict(data, wettable_flanks=refs)


def load(path, finish):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("工艺 JSON 中有重复字段")
        return dict(pairs)

    if path and path.stat().st_size > 4 * 1024**2:
        raise ValueError("工艺文件过大，请仅包含当前板面数据")
    data = validate(json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique) if path else {})
    if finish != "auto":
        if "via_finish" in data:
            raise ValueError("请勿同时在命令行和工艺文件中指定全局过孔工艺")
        data["via_finish"] = finish
    return data


def resolve(config, via, top, outline, copper, opening, pads, *, conflicts=()):
    """Keep CAM unchanged and build the presented finish independently."""
    default = config.get("via_finish", "auto")
    if not via and default != "auto":
        raise ValueError("没有明确标为 VIA 的钻孔，不能把 PTH 或 NPTH 当作过孔")
    overrides = {}
    side = "top" if top else "bottom"
    if config.get("vias"):
        tree = sh.STRtree([sh.Point(x, y) for x, y, d in via])
        for v in config["vias"]:
            if v["side"] != side:
                raise ValueError("工艺文件板面不符，请仅列出 " + side + " 面过孔")
            x = (-1 if top else 1) * v["x_mm"]
            y = v["y_mm"]
            found = [
                i
                for i in tree.query(sh.Point(x, y), predicate="dwithin", distance=0.015)
                if abs(via[i][2] - v["diameter_mm"]) <= 0.010001
            ]
            if len(found) != 1 or found[0] in overrides:
                raise ValueError(
                    f"过孔 ({v['x_mm']}, {y}) 未唯一匹配 VIA 或重复指定，请核对孔径、坐标与版次"
                )
            overrides[found[0]] = v["finish"]
    events = []
    relief = []
    sets = {key: [] for key in FINISHES}
    if default == "copper-capped" or "copper-capped" in overrides.values():
        copper_margin = copper.buffer(0.001)
        sh.prepare(copper_margin)
    for i, (x, y, d) in enumerate(via):
        mode = overrides.get(i, default)
        if mode not in ("ink-plugged", "copper-capped"):
            relief.append((x, y, d))
        if mode == "auto":
            continue
        if (x, y, d) in conflicts:
            raise ValueError("指定过孔与其他钻孔或槽重叠，无法确认工艺适用范围")
        c = sh.Point(x, y)
        bore = c.buffer(d / 2, quad_segs=16)
        if not outline.covers(bore):
            raise ValueError("工艺指定的过孔与外形或开槽冲突")
        # A cap may restore the bore inside a real annulus, never invent a pad
        # over a missing layer. Keep covered caps beneath the solder mask.
        if mode == "copper-capped":
            ring = c.buffer(d / 2 + 0.025).difference(c.buffer(d / 2 + 0.006))
            if not copper_margin.covers(ring):
                raise ValueError("填孔盖铜缺少完整铜环，请检查过孔或使用逐孔配置")
        sets[mode].append(bore)
        events.append(
            dict(
                xy_mm=[-x if top else x, y],
                diameter_mm=d,
                finish=mode,
                exposed_mm2=round(bore.intersection(opening).area, 6),
            )
        )
    cap = sh.union_all(sets["copper-capped"])
    if not cap.is_empty:
        # Bridge only the STEP tessellation tolerance within confirmed copper.
        pads = pads.union(cap.buffer(0.001).intersection(opening).intersection(cap.union(copper)))
    mask = opening
    if sets["tented"]:
        mask = mask.difference(sh.union_all(sets["tented"]).buffer(0.001))
    if sets["open"]:
        mask = mask.union(sh.union_all(sets["open"]).buffer(0.001))
    return dict(
        pads=pads,
        mask=mask,
        relief=relief,
        plug=sh.union_all(sets["ink-plugged"]),
        caps=cap,
        events=events,
    )
