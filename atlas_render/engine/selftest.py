"""Build a tiny anonymous two-face Gerber witness. Optional --render uses an isolated Python bpy runtime."""

import argparse
import copy
import json
import os
import subprocess
import zipfile
import sys
from pathlib import Path

# Only load worker modules from the installed engine, including in isolated mode.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify import need, read, verify


def layer(pads, size):
    s = "%FSLAX45Y45*%\n%MOMM*%\n%LPD*%\n%ADD10R," + size + "*%\nD10*\n"
    for x, y in pads:
        s += f"X{round(x * 1e5)}Y{round(y * 1e5)}D03*\n"
    return s + "M02*\n"


def witness(td):
    pairs = [(x + q * 0.5, 2) for x in [2, 5, 8, 11] for q in (-1, 1)]
    with zipfile.ZipFile(td / "fixture.zip", "x") as f:
        for x in ("GT", "GB"):
            f.writestr("co." + x + "L", layer(pairs + [(12, 5)], "0.60X0.66"))
            f.writestr("ms." + x + "S", layer(pairs + [(12, 5)], "0.65X0.71"))
            f.writestr("pa." + x + "P", layer(pairs[:6], "0.53X0.60"))
            f.writestr("si." + x + "O", layer([(1, 4), (1.6, 4), (1.6, 5)], "0.44X0.87"))
    return {
        "identity": "Asymmetric calibration board",
        "side": "bottom",
        "mode": "assembled",
        "xy_frame": "top",
        "angle_frame": "top",
        "thickness_mm": 0.8,
        "finish": "enig",
        "palette": "black",
        "outline_mm": [[0, 0], [13, 0], [13, 6], [1.5, 6], [0, 4.5]],
        "size_mm": [13, 6],
        "cutouts_mm": [[[5, 4], [5, 5], [6.5, 5], [6.5, 4]]],
        "drills": {},
        "gerber": "fixture.zip",
        "fitted": ["R7"],
        "dnp": ["R1", "R4"],
        "tinned_only": ["R2"],
        "parts": [
            {"ref": k, "at": [x, 2, 0], "pkg": "0402", "kind": "resistor"}
            for x, k in [(2, "R1"), (5, "R2"), (8, "R7"), (11, "R4")]
        ],
    }


def run(a):
    scripts = Path(__file__).resolve().parent
    td = a.out.resolve()
    td.mkdir(parents=True, exist_ok=False)
    print("Selftest PID", os.getpid(), flush=True)
    cfg = witness(td)

    def build(name, c, fail=None):
        job = td / (name + ".json")
        job.write_text(json.dumps(c, indent=2), encoding="utf8")
        cmd = [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(scripts / "prepare.py"),
            str(job),
            "--out",
            str(td / name),
        ]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print("prepare", p.pid, name, flush=True)
        result = p.communicate()[0].decode("utf8", errors="replace")
        if fail:
            need(
                p.returncode and fail in result and not (td / name).exists(),
                name + ": unexpected response " + result,
            )
            return
        need(p.returncode == 0, name + ": " + result)
        return read(td / name / "board.json")["facts"]

    f = build("demo", cfg)
    need(
        f["components"]["R7"][:3] == [-8, 2, 180] and f["outline_bounds"] == [-13, 0, 0, 6],
        "bottom orientation",
    )
    need(
        f["fitted"] == ["R7"] and f["DNP"] == ["R1", "R4"] and f["tinned_only"] == ["R2"],
        "variant selection",
    )
    need(
        f["finish"]["matched_windows"] == 6 and f["finish"]["DNP_with_paste"] == {"R1": 2},
        "paste ownership",
    )
    need(len(f["mask_checks"]) == 8 and f["finish"]["bare_positions"] == 4, "empty land coverage")
    top = build("front", dict(cfg, side="top", palette="red", finish="hasl"))
    need(
        top["components"]["R7"][:3] == [8, 2, 0] and top["outline_bounds"] == [0, 0, 13, 6],
        "top orientation",
    )
    bare = build(
        "bare",
        dict(
            {k: v for k, v in cfg.items() if k not in ("parts", "fitted", "dnp", "tinned_only")},
            mode="bare",
        ),
    )
    need(not bare["components"] and bare["finish"]["tin_mm2"] == 0, "bare board")
    build("side", dict(cfg, xy_frame="face"), "bare pad anchor")
    build("conflict", dict(cfg, dnp=["R1", "R2", "R4"]), "Conflicting")
    build("extra", dict(cfg, dnp=["R1", "R4", "X1"]), "unknown ref")
    build("omitted", dict(cfg, parts=cfg["parts"][1:], dnp=["R4"]), "unmatched paste")
    build("scale", dict(cfg, size_mm=[13, 7]), "size_mm")
    bad = copy.deepcopy(cfg)
    bad["parts"][3]["pads_mm"] = [[-0.5, 0], [-0.5, 0]]
    build("duplicate", bad, "duplicate bare pad")
    build("ambiguous", dict(cfg, parts=cfg["parts"] * 2), "duplicate reference")
    build("undeclared", {k: v for k, v in cfg.items() if k != "fitted"}, "Verify population")
    if a.render:
        inputs = td / "demo/board.json"
        out = td / "proof"
        shots = ["hero", "flat", "@R1"]
        cmd = [
            str(a.renderer or sys.executable),
            "-I",
            "-B",
            "-X",
            "utf8",
            str(scripts / "render.py"),
            str(inputs),
            "--out",
            str(out),
            "--width",
            "520",
            "--samples",
            "5",
            "--device",
            "CPU",
            "--threads",
            "4",
            "--views",
            *shots,
        ]
        p = subprocess.Popen(cmd)
        print("render", p.pid, flush=True)
        need(p.wait() == 0, "Cycles proof failed")
        verify(out, inputs, job=td / "demo.json", views=shots)
        try:
            verify(out, inputs, standard=True)
        except ValueError as ex:
            need("standard-quality" in str(ex), "negative quality test")
        else:
            raise ValueError("Proof accepted as standard")
    print("PASS 3 geometry jobs and 8 expected failures. Witness:", td / "demo.json", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--render", action="store_true")
    p.add_argument("--renderer", type=Path)
    run(p.parse_args())
