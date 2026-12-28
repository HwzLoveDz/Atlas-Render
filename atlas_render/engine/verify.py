"""Recheck a finished Cycles delivery and the exact local inputs. This cannot assess visual plausibility."""

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

# Only load worker modules from the installed engine, including in isolated mode.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def read(p):
    return json.loads(p.read_text("utf-8-sig"))


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def need(value, message):
    if not value:
        raise ValueError(message)


def audit_lands(src, job):
    """Compare the real tessellated top faces with the CAM areas, before shader/bevel effects."""
    import numpy as np
    import shapely as sh
    from assembly import map_finish
    from fab import layers
    from placements import normalized

    cfg = read(job)
    parts, _ = normalized(cfg, job.parent)
    art, _ = layers(cfg, job.parent)
    tin, bare, _, info = map_finish(art, parts, cfg["mode"])
    db = read(src)
    f = db["facts"]
    need(f["finish"] == info["finish"], "CAM apertures do not match prepared job")
    need(set(f["components"]) == {part["ref"] for part in parts}, "CAM and mesh identities differ")

    def surface(m, mesh, k, z):
        chunks = []
        for key, _, mat, *_ in m:
            if mat != k:
                continue
            tri = mesh[key + "v"][mesh[key + "f"]]
            tri = tri[tri[:, :, 2].min(axis=1) > z, :, :2]
            if len(tri):
                chunks.append(sh.make_valid(sh.coverage_union_all(sh.polygons(tri))))
        return sh.union_all(chunks) if chunks else sh.Polygon()

    with np.load(src.with_suffix(".npz"), allow_pickle=False) as data:
        silver = surface(db["objects"], data, "wetting", 0.032)
        visible = surface(db["objects"], data, "gold", 0.018)

    def by_area(ideal, actual, label):
        if ideal.is_empty:
            need(actual.is_empty, "Unexpected " + label)
            return 1.0
        ratio = ideal.intersection(actual).area / ideal.area
        extra = actual.difference(ideal).area / ideal.area
        need(
            ratio >= 0.998 and extra < 0.002,
            "Check triangulation, coverage and edge fit for " + label,
        )
        return ratio

    total = [by_area(tin, silver, "solder"), by_area(bare, visible, "exposed finish")]
    need(silver.intersection(visible).area < 0.001, "Solder and exposed metal conflict")
    result = []
    for kind, ideal, actual in [("gold", bare, visible), ("wetting", tin, silver)]:
        if ideal.is_empty:
            continue
        # Treat aggregate regions once each, including divided thermal windows and hand-solder lands.
        blocks = [p for p in sh.get_parts(ideal) if p.area > 1e-8]
        index = sh.STRtree(blocks)
        hits = {}
        for ref, key, xy, _ in info["mask_checks"]:
            if key != kind:
                continue
            selected = index.query(sh.Point(xy), predicate="intersects")
            need(len(selected) == 1, "Ambiguous finish for " + ref)
            ix = int(selected[0])
            if ix not in hits:
                p = blocks[ix]
                hits[ix] = p.intersection(actual).area / p.area
            need(hits[ix] >= 0.998, f"{ref}: incomplete {kind} coverage in mesh ({hits[ix]:.6f})")
            result.append(hits[ix])
    need(len(result) == len(f["mask_checks"]), "Lost mesh coverage samples")
    print(
        "CAM / mesh areas",
        len(result),
        "land checks. Min coverage",
        round(min(result, default=1.0), 7),
        "surface totals",
        [round(t, 7) for t in total],
    )
    return result


def verify(out, src, look=None, job=None, standard=False, views=None, scene=False):
    from PIL import Image

    r = read(out / "render.json")
    f = read(src)["facts"]
    l = read(look) if look else {}
    src_expected = {"mesh_sha256": sha(src.with_suffix(".npz")), "metadata_sha256": sha(src)}
    if look:
        src_expected["look_sha256"] = sha(look)
    if l.get("font"):
        src_expected["font_sha256"] = sha(Path(l["font"]))
    need(src_expected == r["sha256"], "Input, look or font mismatch")
    need(
        f.get("mesh_sha256", src_expected["mesh_sha256"]) == src_expected["mesh_sha256"],
        "Mismatched geometry",
    )
    if job:
        spec = read(job)
        hashes = f["source"]
        need(sha(job) == hashes["job_sha256"], "Different job")
        for key in ("gerber", "placements"):
            if key in spec:
                need(sha(job.parent / spec[key]) == hashes[key + "_sha256"], "Changed " + key)
        parts = {o["ref"]: o for o in spec.get("parts", []) + spec.get("extra_parts", [])}
        for ref, o in spec.get("overrides", {}).items():
            parts.setdefault(ref, {}).update(o)
        for key, h in hashes.items():
            if "." not in key:
                continue
            ref, n = key.rsplit(".", 1)
            need(sha(job.parent / parts[ref]["pieces"][int(n)]["file"]) == h, "Changed CAD " + key)
        audit_lands(src, job)
    for k, key in [
        ("identity", "identity"),
        ("side", "side"),
        ("mode", "mode"),
        ("finish", "surface_finish"),
    ]:
        need(r[k] == f.get(key, l.get(key)), "Wrong " + k)
    need(sha(out / "board.blend") == r["blend_sha256"], "Scene differs from reopened file")
    empty = set(f.get("DNP", []))
    tinned = set(f.get("tinned_only", []))
    refs = set(f["components"])
    fitted = refs - empty - tinned
    qa = r["qa"]
    need(not (empty & tinned) and (empty | tinned) <= refs, "Invalid population sets")
    need(
        sorted(fitted) == qa["fitted"] and sorted(empty) == sorted(qa["dnp"]),
        "Assembly mismatch after reload",
    )
    need(sorted(fitted) == sorted(f.get("fitted", fitted)), "Fitted set mismatch")
    checks = f.get("mask_checks", []) + l.get("check_pads", [])
    need(qa["finish_probes"] == len(checks), "Incomplete site checks")
    for ref, kind, xy, fraction in checks:
        need(
            ref in refs
            and kind == ("gold" if ref in empty else "wetting")
            and 0.998 <= fraction <= 1.00001,
            "Bad finish check for " + ref,
        )
    if "mask_checks" in f:
        need(refs == {p[0] for p in f["mask_checks"]}, "Missing pad checks")
        if r["mode"] == "assembled":
            need(f["finish"]["matched_windows"] == f["finish"]["paste_windows"], "Unmatched paste")
        else:
            need(not refs and f["finish"]["tin_mm2"] == 0, "Bodies/solder on bare preview")
    need(set(p[0] for p in checks) >= empty | tinned, "Empty/tinned positions have no finish checks")
    need(r["scene_only"] == scene, "Specify --scene-only solely for a deliberate scene-only run")
    w, h = r["resolution"]
    need(w * 3 == h * 4 and r["samples"] >= 1, "Check render parameters")
    if standard:
        need(
            not scene and w >= 2880 and h >= 2160 and r["samples"] >= 48 and r["stage"] == "standard",
            "Expected standard-quality PNG",
        )
    if views:
        need(set(views) == set(r["shots"]), "Requested view set differs")
    files = set()
    for key, cam in r["shots"].items():
        need(re.fullmatch(r"@?[\w+-]{1,39}", key), "Invalid shot name")
        files.add(key.lstrip("@") + ".png")
        if key in ("hero", "flat"):
            rect = cam["board_extent_in_frame"]
            need(
                rect
                and all(math.isfinite(x) and 0 < x < 1 for x in rect)
                and rect[2] > rect[0]
                and rect[3] > rect[1],
                "Framing error",
            )
    need(files and len(files) == len(r["shots"]), "No shots or name collision")
    need((set() if scene else files) == set(r["images"]), "Missing image(s)")
    for file, record in r["images"].items():
        path = out / file
        need(sha(path) == record["sha256"], "Changed image " + file)
        with Image.open(path) as im:
            need(
                im.format == "PNG" and list(im.size) == [w, h] and im.mode == "RGB",
                "Check image format",
            )
            im.verify()
        with Image.open(path) as im:
            need(max(hi - lo for lo, hi in im.getextrema()) >= 12, "Blank/flat image " + file)
    print(
        "PASS",
        r["identity"],
        r["side"],
        r["mode"],
        "scene" if scene else r["stage"],
        w,
        h,
        "max samples",
        r["samples"],
        "fitted",
        len(fitted),
        "DNP",
        sorted(empty),
        "tinned only",
        sorted(tinned),
        "finish probes",
        len(checks),
        "images",
        list(r["images"]),
    )
    for msg in r.get("warnings", []) + r.get("notes", []):
        print("REVIEW:", msg)
    if r["palette"] != f.get("palette", l.get("palette")):
        print("REVIEW: mask color is a requested visualization variant.")
    return r


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--input", required=True, type=Path, help="The exact board.json used for rendering"
    )
    p.add_argument("--look", type=Path)
    p.add_argument("--job", type=Path, help="Also recheck source hashes for a prepare.py job")
    p.add_argument(
        "--standard", action="store_true", help="Require full-size, 48+ maximum samples, actual PNGs"
    )
    p.add_argument("--scene-only", action="store_true")
    p.add_argument("--views", nargs="+")
    a = p.parse_args()
    verify(a.out, a.input, a.look, a.job, a.standard, a.views, a.scene_only)
