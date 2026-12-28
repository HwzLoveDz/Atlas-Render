"""Convert one reviewed board and its population to portable numeric meshes. Read-only inputs."""

import argparse
import json
import os
import sys
from pathlib import Path

# Only load worker modules from the installed engine, including in isolated mode.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import solid
from assembly import make_part, make_pcb, map_finish
from fab import digest, layers
from placements import normalized
from spec import read_spec, validate_job


def prepare(job, out):
    initial = digest(job)
    cfg = read_spec(job)
    validate_job(cfg)
    if solid.G or solid.stamps or solid.meshes:
        raise RuntimeError("Start a fresh process for each geometry build")
    if not cfg.get("identity") or cfg.get("side") not in ("top", "bottom"):
        raise ValueError("Specify identity and side")
    if cfg.get("finish") not in ("enig", "hasl", "copper", "osp") or "palette" not in cfg:
        raise ValueError("Declare finish and palette explicitly")
    if cfg["palette"] not in ("green", "blue", "black", "white", "red", "purple"):
        raise ValueError("Unknown palette")
    before = digest(job.parent / cfg["gerber"])
    parts, hashes = normalized(cfg, job.parent)
    art, trace = layers(cfg, job.parent)
    if before != trace["gerber_sha256"]:
        raise ValueError("Gerber changed during load")
    tin, bare, lands, info = map_finish(art, parts, cfg["mode"])
    make_pcb(art, cfg["thickness_mm"], tin, bare)
    for o in parts:
        make_part(o, lands[o["ref"]], job.parent, hashes)
    for name in (
        "identity",
        "side",
        "mode",
        "palette",
        "ink_color",
        "finish",
        "thickness_mm",
        "custom_palette",
        "notes",
        "shots",
        "studio",
    ):
        if name in cfg:
            info["surface_finish" if name == "finish" else name] = cfg[name]
    info["components"] = {o["ref"]: [*o["at"], o.get("pkg"), o.get("mpn", "")] for o in parts}
    info["fitted"] = [o["ref"] for o in parts if o["state"] == "fitted"]
    info["model_basis"] = {
        o["ref"]: o.get("basis", "CAD" if o.get("kind") == "cad" else "parametric approximation")
        for o in parts
        if o["state"] == "fitted"
    }
    info["source"] = {**trace, **hashes, "job_sha256": initial}
    info["outline_bounds"] = list(art["board"].bounds)
    info["counts"] = {
        "bores": len(solid.parts(art["holes"])),
        "via_dimples": len(solid.parts(art["vias"])),
        "refs": len(parts),
        "fitted": len(info["fitted"]),
    }
    info["fabrication"] = {
        "legend_on_open_metal_mm2": round(art["silk"].intersection(tin | bare).area, 7),
        "tented_via_on_mask_opening_mm2": round(art["vias"].intersection(art["mask"]).area, 7),
    }
    for check, overlap in info["fabrication"].items():
        if overlap > 1e-5:
            info["source"]["warnings"].append(f"{check}: {overlap:.6f}. Check layer alignment.")
    if info["finish"]["DNP_with_paste"]:
        info["source"]["warnings"].append(
            "DNP has paste openings. Bare is a visualization convention; check the actual stencil independently."
        )
    if initial != digest(job) or before != digest(job.parent / cfg["gerber"]):
        raise ValueError("Source changed during build")
    if "placements" in cfg and digest(job.parent / cfg["placements"]) != hashes["placements_sha256"]:
        raise ValueError("CPL changed during build")
    out.mkdir(parents=True, exist_ok=False)
    np.savez(out / "board.npz", **solid.meshes)
    info["mesh_sha256"] = digest(out / "board.npz")
    (out / "board.json").write_text(
        json.dumps(
            {"objects": solid.G, "ink": solid.stamps, "facts": info},
            indent=1,
            ensure_ascii=False,
            allow_nan=False,
        ),
        "utf8",
    )
    print(out / "board.json", info["counts"], info["finish"], flush=True)
    for w in info["source"]["warnings"][:8]:
        print("REVIEW:", w)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", type=Path)
    p.add_argument(
        "--out", required=True, type=Path, help="Fresh directory for board.json and board.npz"
    )
    a = p.parse_args()
    print("prepare PID", os.getpid(), flush=True)
    if a.out.exists():
        p.error("Choose a fresh output directory")
    prepare(a.job.resolve(), a.out.resolve())
