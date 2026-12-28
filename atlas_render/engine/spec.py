"""Sanity checks shared by geometry, photography and audit workers (stdlib only)."""

import json
import math
import re


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field: " + key)
        result[key] = value
    return result


def _number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Not a finite JSON number: " + token)
    return value


def read_spec(path):
    data = json.loads(
        path.read_text("utf-8-sig"),
        object_pairs_hook=_object,
        parse_constant=_number,
        parse_float=_number,
    )
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def validate_job(job):
    for key in ("identity", "gerber", "side", "mode", "palette", "finish"):
        if not isinstance(job.get(key), str) or not job[key].strip():
            raise ValueError(f"Declare {key} explicitly")
    t = job.get("thickness_mm")
    if type(t) not in (int, float) or not 0.1 <= t <= 20:
        raise ValueError("Specify thickness_mm in the range 0.1–20 mm")
    for key in ("notes", "expected_refs", "fitted", "dnp", "tinned_only"):
        items = job.get(key, [])
        if not isinstance(items, list) or not all(isinstance(v, str) for v in items):
            raise ValueError(key + " must be a list of strings")
    for key in ("shots", "studio", "overrides", "layers"):
        if key in job and not isinstance(job[key], dict):
            raise ValueError(f"Expected a JSON object for {key}")
    for key in ("open_vias", "large_opening_checked", "remaining_fitted_confirmed"):
        if key in job and type(job[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    colors = job.get("custom_palette", ["000000"] * 3)
    if (
        not isinstance(colors, list)
        or len(colors) != 3
        or not all(
            isinstance(k, str) and re.fullmatch(r"[0-9a-fA-F]{6}", k)
            for k in [*colors, job.get("ink_color", "ffffff")]
        )
    ):
        raise ValueError("Use three RRGGBB values for custom_palette and one for ink_color")
    if "size_mm" in job and not (
        isinstance(job["size_mm"], list)
        and len(job["size_mm"]) == 2
        and all(type(v) in (float, int) and v > 0 for v in job["size_mm"])
    ):
        raise ValueError("Use positive [width,height] for size_mm")
