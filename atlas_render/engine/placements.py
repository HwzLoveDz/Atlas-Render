"""Read the active board side from one clean JLC pick list. Never guess population from a missing BOM entry."""

import math
import re

from fab import digest
from tables import rows


def mm(s):
    v = re.fullmatch(r"\s*(-?(?:\d+(?:\.\d*)?|\.\d+))\s*(mm|mil|in)?\s*", str(s).lower())
    if not v:
        raise ValueError(f"Bad coordinate {s!r}")
    return float(v[1]) * {"mm": 1, "in": 25.4, "mil": 0.0254, None: 1}[v[2]]


def normalized(cfg, base):
    if cfg["mode"] == "bare":
        if any(
            cfg.get(k)
            for k in (
                "placements",
                "parts",
                "extra_parts",
                "fitted",
                "expected_refs",
                "remaining_fitted_confirmed",
                "dnp",
                "overrides",
                "tinned_only",
            )
        ):
            raise ValueError("Bare-board jobs must omit the assembly list")
        return [], {}
    if cfg["mode"] != "assembled":
        raise ValueError("mode must be bare or assembled")
    if cfg.get("xy_frame") not in ("top", "face") or cfg.get("angle_frame") not in ("top", "face"):
        raise ValueError("Set xy_frame and angle_frame to top or face. Verify a known pad.")
    side = cfg["side"]
    hashes = {}
    direct = cfg.get("parts", [])
    if "placements" in cfg:
        if direct:
            raise ValueError(
                "Choose placements or parts; use extra_parts to add missing DNP identities"
            )
        p = base / cfg["placements"]
        hashes["placements_sha256"] = digest(p)
        records = rows(p)
        if not records:
            raise ValueError("Empty placement table")
        columns = [v.strip() for v in records[0]]
        need = {"Designator", "Footprint", "Mid X", "Mid Y", "Rotation", "Layer"}
        if not need.issubset(columns) or len(columns) != len({s.casefold() for s in columns}):
            raise ValueError("Check pick list columns or supply normalized parts")
        direct = []
        for line in records[1:]:
            if not any(cell.strip() for cell in line):
                continue
            if len(line) > len(columns) and any(s.strip() for s in line[len(columns) :]):
                raise ValueError("Extra unlabelled placement fields")
            r = dict(zip(columns, line + [""] * max(0, len(columns) - len(line))))
            face = {"t": "top", "top": "top", "b": "bottom", "bottom": "bottom"}.get(
                r["Layer"].lower().strip()
            )
            if not face:
                raise ValueError("Unknown placement side")
            if face != side:
                continue
            ref = r["Designator"].strip()
            p = r["Footprint"].strip()
            item = {
                "ref": ref,
                "at": [mm(r["Mid X"]), mm(r["Mid Y"]), float(r["Rotation"])],
                "pkg": p,
                "mpn": r.get("Device", ""),
            }
            if bool(r.get("Pad X")) != bool(r.get("Pad Y")):
                raise ValueError(ref + ": Pad X and Pad Y must be supplied together")
            if r.get("Pad X") and r.get("Pad Y"):
                item["pin1_xy"] = [mm(r["Pad X"]), mm(r["Pad Y"])]
            if r.get("Pins"):
                item["pins"] = int(r["Pins"])
            match = re.fullmatch(r"([CR])(0201|0402|0603|0805|1206|1210)", p.upper())
            if match:
                item.update(kind="resistor" if match[1] == "R" else "capacitor", pkg=match[2])
            status = [
                r[k].strip().lower()
                for k in r
                if k.casefold()
                in (
                    "dnp",
                    "assembly",
                    "populate",
                    "fitted",
                    "mount",
                    "do not populate",
                    "是否贴装",
                    "是否焊接",
                )
                and r[k].strip()
            ]
            if status:
                raise ValueError(
                    "Normalize population fields explicitly before rendering "
                    + ref
                    + ": "
                    + str(status)
                )
            direct.append(item)
    items = [dict(o) for o in direct + cfg.get("extra_parts", [])]
    refs = [o["ref"] for o in items]
    if not refs or len({str(ref).casefold() for ref in refs}) != len(refs):
        raise ValueError("Missing or duplicate reference(s) on selected face")
    statuses = {}
    for status in ("dnp", "tinned_only"):
        for ref in cfg.get(status, []):
            if ref in statuses:
                raise ValueError("Conflicting or duplicate population for " + ref)
            statuses[ref] = status
    override = cfg.get("overrides", {})
    unknown = (set(override) | set(statuses)) - set(refs)
    if unknown:
        raise ValueError("Wrong side or unknown ref: " + str(sorted(unknown)))
    if "expected_refs" in cfg and sorted(refs) != sorted(cfg["expected_refs"]):
        raise ValueError("Actual placement list disagrees with expected_refs")
    if "fitted" in cfg and (
        len(cfg["fitted"]) != len(set(cfg["fitted"]))
        or set(cfg["fitted"]) != set(refs) - set(statuses)
    ):
        raise ValueError("Fitted list conflicts with population/placements")
    for item in items:
        ref = item["ref"]
        if not re.fullmatch(r"[\w+-]{1,32}", ref):
            raise ValueError("Use unique, short normalized references: " + ref)
        if "ref" in override.get(ref, {}):
            raise ValueError("Do not rename a placement inside overrides")
        item.update(override.get(ref, {}))
        if item.get("side", side) != side:
            raise ValueError("Mixed sides for " + ref)
        status = statuses.get(ref, "fitted")
        if item.get("state", status) != status:
            raise ValueError("Contradictory status for " + ref)
        if (
            status == "fitted"
            and "fitted" not in cfg
            and item.get("state") != "fitted"
            and cfg.get("remaining_fitted_confirmed") is not True
        ):
            raise ValueError("Verify population and set fitted or remaining_fitted_confirmed")
        item["state"] = status
        x, y, a = map(float, item["at"])
        if not all(map(math.isfinite, (x, y, a))):
            raise ValueError("Invalid placement " + ref)
        if side == "bottom" and cfg["xy_frame"] == "top":
            x = -x
            if "pin1_xy" in item:
                item["pin1_xy"] = [-item["pin1_xy"][0], item["pin1_xy"][1]]
        if side == "bottom" and cfg["angle_frame"] == "top":
            a = 180 - a
        offset = float(item.get("offset_deg", 0))
        if not math.isfinite(a + offset):
            raise ValueError("Invalid placement angle for " + ref)
        item["at"] = [x, y, (a + offset) % 360]
    return items, hashes
