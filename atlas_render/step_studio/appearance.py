"""Build the same component finish plan for command line, studio and agent runs."""

from collections import defaultdict
import re
from . import catalog
from .mark_layout import CRYSTAL
from .markings import CODES, PHOTOS, text_for


def family(ref, package):
    label = package.upper()
    ref = ref.upper()
    if re.search(
        r"TYPE[-_ ]?C(?=[^A-Z]|$)|USB[-_ ]?(?:TYPE[-_ ]?)?C(?:ONN)?(?:\d|\b|_)|USB_?C_RECEPTACLE|(?<![A-Z0-9-])UJ31-CH-G2-SMT-TR(?![A-Z0-9-])",
        label,
    ) or re.fullmatch(r"USBC\d+", ref):
        return "usb-c"
    if re.match(r"LED\d", ref) or re.search(r"(?:^|[_~ -])(?:LED(?:$|[ _0-9-])|WS28\d\d)", label):
        return "led"
    if re.search("SLIDE|MSK[0-9]|TOGGLE|DIP-SW|拨动", label):
        return "slide"
    if re.match(r"(SW|KEY|BTN|K|S|B)\d", ref) and (
        ref.startswith(("SW", "KEY", "BTN"))
        or re.search(r"T[AÁ]C|PUSH|TS-|TS24CA|ZX-QC|BUTTON|SW-|B3FS|轻触", label)
    ):
        return "button"
    if re.fullmatch(r"L\d+", ref) or re.search(r"(?:^|[~ ])IND[-_]|INDUCTOR", label):
        return "inductor"
    if re.fullmatch(r"R\d+", ref):
        return "resistor"
    if re.fullmatch(r"(?:U|IC|Q|D)\d+[A-Z]?", ref):
        return "chip"
    return "other"


def _spec(parts, part):
    name = parts[0]["names"][1].upper()
    device = dict(part)
    if not device.get("package"):
        device["package"] = name.split("~")[1] if "~" in name else name
    if not device.get("mpn"):
        # Exact token only: 'compatible with X' or a short footprint alias is insufficient.
        tokens = {k.strip().upper() for k in name.split("~")[1:]}
        codes = tokens.intersection(CODES.keys() | PHOTOS.keys() | catalog.KNOWN_SKUS.keys())
        if len(codes) == 1:
            device["mpn"] = codes.pop()
    return device


def plan(parts, population, setting, data=None, profiles=None):
    marks = {} if not data else dict(data["marks"])
    styles = {} if not data else {k: dict(v) for k, v in data.get("print_style", {}).items()}
    output = dict(setting=setting, marks=marks, styles=styles, items={}, catalog={}, images=0)
    if setting == "source":
        # Only the explicitly labelled bodies need the same donor legend cleanup.
        for ref in marks:
            package = population.get(ref.upper(), {}).get("package", "")
            kind = family(ref, package)
            if kind in ("chip", "resistor"):
                output["items"][ref] = dict(family=kind, package=package, basis="parts-file")
        return output
    grouped = defaultdict(list)
    for p in parts:
        ref = p["names"][1].split("~")[0]
        if ref != "Board" and p["lo"][2] < -0.01:
            grouped[ref].append(p)
    pending = []
    for ref, group in grouped.items():
        row = population.get(ref.upper(), {})
        if row.get("fit", "FIT") != "FIT":
            continue
        model = _spec(group, row)
        label = (
            model["package"]
            + " "
            + model.get("mpn", "")
            + " "
            + model.get("description", "")
            + " "
            + group[0]["names"][1]
        )
        kind = family(ref, label)
        if ref.startswith("@"):
            # Older STEP assemblies contain a footprint but no designator.
            # Keep local package finishes separate from any BOM identification.
            if kind in ("usb-c", "led"):
                output["items"][ref] = dict(
                    family=kind, package=model["package"], basis="step-geometry"
                )
            continue
        if data and re.fullmatch(r"Y\d+", ref.upper()) and model.get("mpn", "").upper() == CRYSTAL:
            kind = "crystal"
        if kind == "other" and ref not in marks and not model.get("marking"):
            continue
        dx, dy = [max(p["hi"][i] for p in group) - min(p["lo"][i] for p in group) for i in [0, 1]]
        # Avoid querying unmarked passives. Shape and stencil handling remain local.
        if (
            kind == "resistor"
            and re.search(r"(?<!\d)(?:01005|0201|0402)(?!\d)", model["package"])
            and not (ref in marks or model.get("marking"))
        ):
            continue
        mpn = model.get("mpn", "").upper()
        code = model.get("lcsc", "").upper().strip()
        if not code:
            code = catalog.KNOWN_SKUS.get(mpn) or PHOTOS.get(mpn, ("", ""))[1]
        pair = (code, mpn) if catalog.SKU.fullmatch(code) else None
        pending.append((ref, kind, model, pair, dx, dy))
    priorities = {"usb-c": 0, "button": 1, "inductor": 2, "led": 3, "chip": 4, "resistor": 5}

    def priority(item):
        ref, kind, _, pair, width, height = item
        return priorities.get(kind, 6), -(width * height), pair[0], ref

    pairs = [p[3] for p in sorted((p for p in pending if p[3]), key=priority)]
    if pairs and setting == "auto":
        count = len({sku for sku, _ in pairs})
        print(
            f"联网查询 · 优先用缓存，按公开编号核对 {count} 种物料（--offline 仅用本地）", flush=True
        )
    records = catalog.lookup(pairs, setting == "offline")
    output["catalog"] = {f"{k[0]} {k[1]}": v for k, v in records.items()}
    output["images"] = len({sku for (sku, _), d in records.items() if d.get("photo_hash")})
    for ref, kind, model, pair, dx, dy in pending:
        evidence = records.get(pair, {})
        info = {"family": kind, "package": model["package"]}
        if pair:
            info["origin"] = "bom" if model.get("lcsc") else "exact-model"
            info["lookup"] = evidence.get("status", "unavailable")
            info["sku"] = pair[0]
            if not pair[1] and evidence.get("status") in ("cache", "live"):
                model["mpn"] = evidence["mpn"]
                info["origin"] = "catalog-by-sku"
        mpn = model.get("mpn", "").upper()
        if (
            kind == "inductor"
            and evidence.get("status") in ("cache", "live")
            and evidence.get("tone") in ("graphite", "silver")
        ):
            info["tone"] = evidence["tone"]
        if kind == "inductor" and evidence.get("status") != "mismatch" and mpn == "FTC201610S1R0MBCA":
            info["tone"] = "graphite"
        if kind == "inductor" and mpn in PHOTOS and evidence.get("status") != "mismatch":
            info["tone"] = "silver"
        if (
            kind == "button"
            and evidence.get("status") != "mismatch"
            and (
                mpn == "YZA-032-5.0W"
                or re.search(
                    r"\bwhite (?:button|plunger|stem|actuator)\b", evidence.get("summary", ""), re.I
                )
            )
        ):
            info["actuator"] = "ivory"
        if kind == "button" and evidence.get("status") != "mismatch" and mpn == "TS-1088R-02026":
            info["tone"] = "graphite"
        if kind == "button" and re.search(
            r"\bblack (?:button|plunger|stem|actuator)\b", evidence.get("summary", ""), re.I
        ):
            info["tone"] = "graphite"
        if kind == "button" and evidence.get("status") != "mismatch":
            sku = info.get("sku")
            if not (sku or mpn or model.get("lcsc")) and re.search(
                r"(?:^|~)B3FS-4052P(?:$|~)", grouped[ref][0]["names"][1], re.I
            ):
                info.update(
                    tone="graphite",
                    finish_basis="step-model",
                    finish_reference="https://omronfs.omron.com/en_US/ecb/products/pdf/en-b3fs_4.pdf#page=2",
                )
            # A dark centre in a verified product photo supports a dark
            # actuator. A silver reading alone cannot establish a white cap.
            if evidence.get("tone") == "graphite" and not info.get("actuator"):
                info["tone"] = "graphite"
                info["finish_basis"] = "photo-tone"
            if sku == catalog.KNOWN_SKUS.get(mpn) and sku:
                # Checked catalogue views distinguish the cap, housing and frame.
                if mpn in ("TS-1003ST-26", "ZX-QC66-4.3TP"):
                    info.update(tone="graphite", finish_basis="product-photo")
                    if mpn == "TS-1003ST-26":
                        info["frame"] = "dark"
                elif mpn == "TS24CA":
                    info.update(plunger="side", housing="ivory", finish_basis="product-photo")
                if info.get("finish_basis") == "product-photo":
                    info["finish_reference"] = "https://www.lcsc.com/product-detail/" + sku + ".html"
        if kind == "led":
            info["rgb"] = bool(re.search("WS28|SK68|RGB|2020-4P", mpn + " " + model["package"], re.I))
        output["items"][ref] = info
        if ref in marks:
            info["basis"] = "parts-file"
            continue
        text, basis, source = text_for(kind, model, evidence, dx, dy)
        info["basis"] = basis
        if source:
            info["reference"] = source
        if text:
            marks[ref] = text
            if basis == "manufacturer" and mpn == "MA600AGQE-0000-Z" and text == "CLG":
                # CLGY / LLLL. Leave the date and lot positions empty.
                info["omitted_fields"] = ["year", "lot"]
                styles[ref] = {
                    "bar": True,
                    "size": 0.60,
                    "aspect": 0.925,
                    "reserved_rows": 2,
                    "reserved_columns": 4,
                }
                profile = (profiles or {}).get(ref, {})
                if profile.get("index_source") == "step-chamfer+silkscreen":
                    styles[ref]["angle"] = {"NW": 0, "SW": 90, "SE": 180, "NE": 270}[
                        profile["mould_index"]
                    ]
            elif kind in ("resistor", "inductor"):
                styles[ref] = {"size": min(dx, dy) * 0.64, "aspect": 0.91}
            elif kind == "chip":
                styles[ref] = {"size": min(1.05, max(0.39, 0.21 * min(dx, dy))), "aspect": 0.94}
    return output
