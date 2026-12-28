"""Source-led, single-view pipeline for EasyEDA Pro STEP assemblies."""

from pathlib import Path
from tempfile import TemporaryDirectory
from importlib.util import find_spec
import hashlib
import json
import shutil
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
GUIDE = {
    "basic": "基础 · 装配 STEP 还原几何与材质。加同版 Gerber ZIP 可还原铜纹、焊盘与丝印。",
    "enhanced": "增强 · STEP + Gerber。加对应 BOM、CPL 与顶标资料可核对装配和器件外观。",
    "fine": "精细 · 逐位号核对 BOM 与底面 CPL。顶标以所提供资料为准，焊锡为外观模拟。",
}


def register(commands):
    p = commands.add_parser(
        "step",
        help="Basic / Enhanced / Fine · EasyEDA STEP bottom view",
        description="\n".join(GUIDE.values()),
    )
    p.add_argument("assembly", type=Path)
    for key in ["gerber", "bom", "cpl", "parts", "out"]:
        p.add_argument("--" + key, type=Path)
    p.add_argument("--mode", choices=["auto", *GUIDE], default="auto")
    p.add_argument("--device", choices=["AUTO", "CPU", "CUDA"], default="AUTO")
    p.add_argument(
        "--exposure",
        choices=["balanced", "detail", "off"],
        default="balanced",
        help="Meter the Cycles frame and protect highlights, or preserve previous settings",
    )
    p.add_argument(
        "--ev-bias", type=float, default=0.0, help="Fine exposure trim in EV (-0.5 to +0.5)"
    )
    p.add_argument("--quality", choices=["proof", "final"], default="proof")
    p.add_argument(
        "--check", action="store_true", help="Prepare and validate inputs without launching Blender."
    )


def choose(gerber, bom, cpl, parts, mode):
    if (bom or cpl or parts) and not (gerber and bom and cpl):
        raise ValueError(
            "精细模式需要同版 Gerber ZIP、BOM CSV 和 CPL CSV。请补齐，或只传 STEP 与 Gerber。"
        )
    actual = "fine" if bom else "enhanced" if gerber else "basic"
    if mode not in ("auto", actual):
        raise ValueError(f"资料可用模式为 {actual}，与指定的 {mode} 不符。" + GUIDE[actual])
    return actual


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def assemble(opts, out, geo, studio, environment):
    mode = choose(opts.gerber, opts.bom, opts.cpl, opts.parts, opts.mode)
    print(GUIDE[mode], flush=True)
    if not find_spec("OCP"):
        raise ValueError("STEP reader required. Run Install.cmd --step.")
    files = {
        "board.step": opts.assembly,
        "fab.zip": opts.gerber,
        "bom.csv": opts.bom,
        "cpl.csv": opts.cpl,
        "parts.json": opts.parts,
    }
    sources = {k: v.resolve(strict=True) for k, v in files.items() if v}
    if opts.gerber:
        if not zipfile.is_zipfile(opts.gerber):
            raise ValueError("Expected Gerber ZIP")
        with zipfile.ZipFile(opts.gerber) as z:
            if sum(f.file_size for f in z.infolist()) > 256 * 1024**2:
                raise ValueError("Oversized Gerber archive")
            for ext in (".GBL", ".GBS", ".GBO", ".GBP", ".GKO"):
                if sum(f.endswith(ext) for f in z.namelist()) != 1:
                    raise ValueError("Expected exactly one " + ext)
            if not any(f.endswith(".DRL") for f in z.namelist()):
                raise ValueError("Missing drill file")
    out.mkdir(parents=True, exist_ok=False)
    for name, p in sources.items():
        shutil.copyfile(p, out / name)
    if mode == "fine" and not opts.parts:
        (out / "parts.json").write_text('{"marks":{}}', "utf8")
    inputs = {name: sha(out / name) for name in sources}
    steps = [["read_step.py", "board.step", "raw"]]
    if mode != "basic":
        steps.append(["layers.py"])
    steps.append(["step_finish.py", "."])
    for script, *args in steps:
        subprocess.run([geo, "-I", "-B", "-X", "utf8", HERE / script, *args], cwd=out, check=True)
    desc = json.loads((out / "raw.json").read_bytes())
    if not any(p["names"][1].startswith("Board~") for p in desc["parts"]):
        raise ValueError("Expected an EasyEDA Pro Board assembly")
    receipt = dict(
        mode=mode,
        files=inputs,
        step_groups=len(desc["parts"]),
        quality=opts.quality,
        device=opts.device,
        exposure=opts.exposure,
        ev_bias=opts.ev_bias,
    )
    if mode != "basic":
        films = json.loads((out / "films.json").read_bytes())
        receipt.update(
            areas_mm2=films["areas"],
            outline_delta=films["edge_delta_mm"],
            paste_overlap=films["paste_coverage"],
        )
        if films["outside_copper"] > 0.01:
            raise ValueError("Copper outside STEP. Check origin, board revision and units.")
        if mode == "fine":
            if set(films["bounds"]) != set(films["refs"]) or set(films["dnp"]).intersection(
                films["bounds"]
            ):
                raise ValueError("BOM / DNP / CPL mismatch with visible STEP components")
            if any(
                v["offset"] > max(0.5, 0.12 * max(b - a for a, b in zip(*films["bounds"][k])))
                for k, v in films["refs"].items()
            ):
                raise ValueError("CPL alignment mismatch; check placement origins")
            if any(
                k not in films["refs"] or not isinstance(v, str) or not 0 < len(v) <= 10
                for k, v in films["marks"].items()
            ):
                raise ValueError("Unknown or invalid package marking")
            receipt.update(references=len(films["refs"]), dnp=films["dnp"], marks=films["marks"])
    (out / "manifest.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), "utf8")
    if not opts.check:
        with TemporaryDirectory() as tmp:
            subprocess.run(
                [studio, "-I", "-B", "-X", "utf8", HERE / "photograph.py"],
                cwd=out,
                env=environment(tmp),
                check=True,
            )
        if not (out / "actual.png").is_file():
            raise ValueError("Missing render")
    print("Output", out)
