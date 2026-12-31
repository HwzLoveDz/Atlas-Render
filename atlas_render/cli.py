"""Atlas Render • turn reviewed manufacturing inputs into traceable PCB renders."""

import argparse
from collections import deque
from datetime import datetime
from importlib.metadata import version
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from . import __version__
from .gallery import load_run, receipt, write_gallery

PACKAGE = Path(__file__).resolve().parent
ENGINE = PACKAGE / "engine"
SAMPLE = PACKAGE / "examples" / "arc36"
GEO = Path(sys.executable)
STUDIO = Path(sys.prefix).parent / "studio" / "Scripts" / "python.exe"
FLAGS = ["-I", "-B", "-X", "utf8"]
PRESETS = {"proof": (1120, 8), "final": (2880, 48)}
EXAMPLES = ("top", "bottom", "bare")
# Top, underside and bare copper do not share a placement list.
DEMO_VIEWS = {"top": ["hero", "flat", "@J1"], "bottom": ["hero", "flat"], "bare": ["flat"]}


def new_output(candidate, prefix):
    out = candidate or Path("renders") / (prefix + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    if out.exists() or out.is_symlink():
        raise ValueError(f"Output exists. Choose another --out. No overwrite: {out}")
    return out.resolve()


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def studio_environment(folder, threads=4):
    # Never load a user's add-ons or overwrite their Blender preferences.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BLENDER_", "PYTHON"))}
    for part in ("config", "scripts", "datafiles"):
        p = Path(folder) / part
        p.mkdir(exist_ok=True)
        env["BLENDER_USER_" + part.upper()] = str(p)
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS=str(threads))
    return env


def doctor(step):
    if sys.prefix == sys.base_prefix or not PACKAGE.is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError(
            "Run the installed CLI via atlas.cmd. Set up the managed environments with Install.cmd."
        )
    if not STUDIO.is_file():
        raise ValueError("Studio environment missing. Run Install.cmd.")
    import gerbonara
    import numpy
    import shapely
    from PIL import Image

    if not hasattr(shapely, "constrained_delaunay_triangles") or not gerbonara or not Image:
        raise ValueError("Geometry dependencies do not expose the expected APIs")
    packages = {
        name: version(name) for name in ("atlas-render", "gerbonara", "numpy", "shapely", "Pillow")
    }
    required = {
        "atlas-render": __version__,
        "gerbonara": "1.5.0",
        "numpy": "2.4.6",
        "shapely": "2.1.2",
        "Pillow": "12.3.0",
    }
    if packages != required or numpy.__version__ != packages["numpy"]:
        raise ValueError(f"Unexpected package versions: {packages}. Run Install.cmd.")
    installed = find_spec("OCP") is not None
    if installed:
        from OCP.STEPControl import STEPControl_Reader

        if not STEPControl_Reader or version("cadquery-ocp-novtk") != "7.9.3.1.1":
            raise ValueError("Unexpected STEP support. Reinstall with --step.")
    elif step:
        raise ValueError("For STEP support run Install.cmd --step")
    print(
        "Geometry:",
        packages,
        "STEP:",
        "enabled" if installed else "optional (not installed)",
        flush=True,
    )
    probe = """
import bpy, numpy, pathlib, sys
assert sys.prefix != sys.base_prefix and pathlib.Path(sys.prefix).resolve() == pathlib.Path(sys.argv[1]).resolve()
assert numpy.__version__ == '1.26.4'
assert tuple(bpy.app.version) == (4, 5, 3)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.engine = 'CYCLES'
print('Studio: Blender', bpy.app.version_string, '/ Cycles / NumPy', numpy.__version__)
"""
    with tempfile.TemporaryDirectory(prefix="atlas-doctor-") as tmp:
        subprocess.run(
            [STUDIO, *FLAGS, "-c", probe, STUDIO.parent.parent],
            cwd=tmp,
            check=True,
            env=studio_environment(tmp),
        )
    if not all(
        (SAMPLE / f).is_file()
        for f in ["top.json", "bare.json", "bottom.json", "socket.npz", "placement.csv", "arc36.zip"]
    ):
        raise ValueError("Incomplete ARC 36 assets. Run Install.cmd.")
    print("PASS · Atlas Render", __version__, "· two isolated interpreters + ARC 36")


def worker(name, *args, threads=4, log=None):
    runtime = STUDIO if name == "render" else GEO
    if not runtime.is_file():
        raise ValueError("Missing local runtime. Run Install.cmd.")
    command = [str(runtime), *FLAGS, str(ENGINE / (name + ".py")), *map(str, args)]
    with tempfile.TemporaryDirectory(prefix="atlas-worker-") as tmp:
        env = studio_environment(tmp, threads)
        last = deque(maxlen=14)
        with subprocess.Popen(
            command,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf8",
            errors="replace",
        ) as p:
            print(f"{name} · pid {p.pid}", flush=True)
            try:
                for line in p.stdout:
                    last.append(line)
                    if log:
                        log.write(line)
                        log.flush()
                    if line.startswith(
                        (
                            "PASS",
                            "REVIEW:",
                            "Rendering ",
                            "Saved and verified",
                            "render ",
                            "prepare ",
                            "Selftest ",
                        )
                    ):
                        print("  " + line.rstrip(), flush=True)
                if p.wait():
                    raise ValueError(f"{name} failed ({p.returncode})\n" + "".join(last).strip())
            except BaseException:
                if p.poll() is None:
                    p.terminate()
                    p.wait()
                raise


def prepare(job, folder, strict=False, log=None):
    worker("prepare", job, "--out", folder, log=log)
    facts = read(folder / "board.json")["facts"]
    print(
        f"  {facts['identity']} · {facts['counts']} · {facts['finish']['matched_windows']}/{facts['finish']['paste_windows']} paste windows matched",
        flush=True,
    )
    if strict and facts["source"]["warnings"]:
        raise ValueError("Input warnings in strict mode. Review the newly prepared board.json.")
    return facts


def verify(out, job, look, views, standard=False, scene=False, log=None):
    args = [
        out / "images",
        "--input",
        out / "geometry" / "board.json",
        "--job",
        job,
        "--views",
        *views,
    ]
    if standard:
        args.append("--standard")
    if scene:
        args.append("--scene-only")
    if look:
        args.extend(["--look", look])
    worker("verify", *args, log=log)


def shoot(opts, out, example=None):
    job = SAMPLE / (example + ".json") if example else opts.job.resolve(strict=True)
    views = opts.views or (DEMO_VIEWS[example] if example else ["hero", "flat"])
    look = opts.look.resolve(strict=True) if opts.look else None
    width, samples = PRESETS[opts.quality]
    width = opts.width if opts.width is not None else width
    samples = opts.samples if opts.samples is not None else samples
    standard = not opts.scene_only and width >= 2880 and samples >= 48
    if opts.quality == "final" and not standard:
        raise ValueError("Final requires width >=2880, samples >=48 and actual images")
    if not (
        128 <= width <= 12288 and width % 4 == 0 and 1 <= samples <= 4096 and 1 <= opts.threads <= 256
    ):
        raise ValueError("Use width 128–12288 divisible by 4, samples 1–4096, threads 1–256.")
    out.mkdir(parents=True, exist_ok=False)
    print(f"Output: {out}", flush=True)
    with (out / "build.log").open("x", encoding="utf8") as log:
        facts = prepare(job, out / "geometry", opts.strict, log)
        for view in views:
            if view.startswith("@") and view[1:] not in facts["components"]:
                raise ValueError(f"Missing reference {view} on selected face")
        args = [
            out / "geometry" / "board.json",
            "--out",
            out / "images",
            "--width",
            width,
            "--samples",
            samples,
            "--threads",
            opts.threads,
            "--device",
            opts.device,
            "--exposure",
            opts.exposure,
            "--ev-bias",
            opts.ev_bias,
            "--views",
            *views,
        ]
        if look:
            args.extend(["--look", look])
        if opts.palette:
            args.extend(["--palette", opts.palette])
        if opts.scene_only:
            args.append("--scene-only")
        worker("render", *args, threads=opts.threads, log=log)
        verify(out, job, look, views, standard, opts.scene_only, log)
    report = read(out / "images" / "render.json")
    if opts.strict and report["warnings"]:
        raise ValueError("Render has warnings. Inspect images/render.json.")
    if (
        report["resolution"] != [width, width * 3 // 4]
        or report["samples"] != samples
        or report["palette"] != (opts.palette or facts["palette"])
    ):
        raise ValueError("Requested and actual render settings disagree")
    receipt(out, example, views, standard, opts.scene_only, look is not None)
    write_gallery([out], out / "index.html")
    print("Review:", out / "index.html", flush=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=f"Atlas Render {__version__}")
    commands = p.add_subparsers(dest="cmd", required=True)
    from .step_studio import register

    register(commands)
    doctor_cmd = commands.add_parser("doctor", help="verify isolated geometry and Cycles engines")
    doctor_cmd.add_argument(
        "--step", action="store_true", help="also require the optional STEP reader"
    )

    def dest(c, required=False):
        c.add_argument(
            "--out", type=Path, required=required, help="fresh output path (never overwritten)"
        )

    c = commands.add_parser("example", help="copy the editable ARC 36 jobs and their source files")
    dest(c, True)
    c = commands.add_parser("selftest", help="exercise assembly and failure cases")
    dest(c)
    c.add_argument("--render", action="store_true", help="also render a three-shot CPU witness")
    c = commands.add_parser("prepare", help="generate mesh and assembly checks, no Blender")
    c.add_argument("job", type=Path)
    dest(c, True)
    c.add_argument("--strict", action="store_true", help="do not proceed on source warnings")
    for kind in ("demo", "render"):
        c = commands.add_parser(
            kind,
            help="render FOC_Pocket2 (explicit --side selects the Gerber fixture)"
            if kind == "demo"
            else "render a job JSON and verify its outputs",
        )
        if kind == "demo":
            c.add_argument(
                "--side",
                choices=[*EXAMPLES, "all"],
                help="Select the Gerber test fixture instead of FOC_Pocket2",
            )
        else:
            c.add_argument("job", type=Path)
        dest(c, kind == "render")
        c.add_argument(
            "--quality",
            choices=list(PRESETS),
            default="proof",
            help="proof 1120x840 / 8 or final 2880x2160 / 48",
        )
        c.add_argument(
            "--exposure",
            choices=["balanced", "detail", "off"],
            default="balanced",
            help="Meter the Cycles frame and protect highlights, or preserve previous settings",
        )
        c.add_argument(
            "--ev-bias", type=float, default=0.0, help="Fine exposure trim in EV (-0.5 to +0.5)"
        )
        c.add_argument("--views", nargs="+", help="hero flat @REF or names defined in shots")
        c.add_argument(
            "--device",
            type=str.upper,
            choices=["AUTO", "CPU", "CUDA", "OPTIX", "HIP", "ONEAPI"],
            default="AUTO",
        )
        c.add_argument("--threads", type=int, default=min(8, max(1, (os.cpu_count() or 2) // 2)))
        c.add_argument("--width", type=int, help="4:3 width, multiple of 4")
        c.add_argument("--samples", type=int, help="maximum adaptive samples per pixel")
        c.add_argument(
            "--palette",
            choices=["green", "blue", "red", "black", "white", "purple"],
            help="mask variant instead of job colors",
        )
        c.add_argument("--look", type=Path, help="optional camera/lighting JSON")
        c.add_argument(
            "--strict", action="store_true", help="abort if a source or renderer reports warnings"
        )
        c.add_argument(
            "--scene-only", action="store_true", help="build and reopen board.blend without rendering"
        )
    c = commands.add_parser("verify", help="recheck the original inputs, mesh, scene and PNG hashes")
    c.add_argument("folder", type=Path)
    c.add_argument("--job", type=Path, help="original JSON for a custom render")
    c.add_argument("--look", type=Path)
    c.add_argument("--standard", action="store_true", help="reject preview or scene-only jobs")
    c = commands.add_parser(
        "gallery", help="combine sibling runs into a standalone local review page"
    )
    c.add_argument("folders", nargs="+", type=Path)
    dest(c, True)
    return p


def demo_args(argv):
    """Match the Start.cmd sample. Explicit Gerber views retain their original CLI."""
    if (
        not argv
        or argv[0] != "demo"
        or any(arg.split("=")[0] in {"--side", "--help", "-h"} for arg in argv[1:])
    ):
        return argv
    sample = Path(sys.prefix).parent.parent / "samples" / "FOC_Pocket2"
    return [
        "step",
        str(sample / "board.step"),
        "--gerber",
        str(sample / "fab.zip"),
        "--bom",
        str(sample / "bom.csv"),
        "--cpl",
        str(sample / "cpl.csv"),
        "--quality",
        "proof",
        *argv[1:],
    ]


def main(argv=None):
    try:
        opts = parser().parse_args(demo_args(sys.argv[1:] if argv is None else argv))
        if hasattr(opts, "ev_bias") and (
            not -0.5 <= opts.ev_bias <= 0.5 or (opts.exposure == "off" and opts.ev_bias != 0)
        ):
            raise ValueError("EV bias must be -0.5 to +0.5, zero when exposure is off")
        if opts.cmd == "step":
            from .step_studio import assemble

            assemble(opts, new_output(opts.out, "step"), GEO, STUDIO, studio_environment)
        elif opts.cmd == "doctor":
            doctor(opts.step)
        elif opts.cmd == "example":
            dst = new_output(opts.out, "example")
            shutil.copytree(SAMPLE, dst)
            print("Example:", dst)
        elif opts.cmd == "prepare":
            prepare(opts.job.resolve(strict=True), new_output(opts.out, "geometry"), opts.strict)
        elif opts.cmd == "selftest":
            args = ["--out", new_output(opts.out, "selftest")]
            if opts.render:
                args.extend(["--render", "--renderer", STUDIO])
            worker("selftest", *args)
        elif opts.cmd == "verify":
            out = opts.folder.resolve(strict=True)
            info, _, _ = load_run(out)
            example = info["example"]
            if not opts.job and example not in EXAMPLES:
                raise ValueError("Custom render. Pass --job path/to/original.json.")
            job = opts.job.resolve(strict=True) if opts.job else SAMPLE / (example + ".json")
            if info["look"] != bool(opts.look):
                raise ValueError("Pass the same --look setting as in the original render.")
            verify(
                out,
                job,
                opts.look.resolve(strict=True) if opts.look else None,
                info["views"],
                opts.standard or info["standard"],
                info["scene_only"],
            )
        elif opts.cmd == "gallery":
            out = new_output(opts.out, "review")
            write_gallery([d.resolve(strict=True) for d in opts.folders], out)
            print("Review:", out)
        else:
            side = getattr(opts, "side", None)
            out = new_output(opts.out, "arc36")
            if side == "all":
                if opts.views and any(v.startswith("@") for v in opts.views):
                    raise ValueError("Choose a single populated side for a component close-up.")
                out.mkdir(parents=True, exist_ok=False)
                for face in EXAMPLES:
                    shoot(opts, out / face, face)
                write_gallery([out / face for face in EXAMPLES], out / "index.html")
                print("Collection:", out / "index.html")
            else:
                shoot(opts, out, side)
        return 0
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        subprocess.CalledProcessError,
        ImportError,
    ) as exc:
        print(f"Atlas Render: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped. Incomplete outputs are retained for inspection.", file=sys.stderr)
        return 130
