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
    p.add_argument("--dnp-bom", type=Path, help="Optional BOM for explicit DNP suppression in basic / enhanced mode")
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
    p.add_argument(
        "--palette", choices=["green", "black", "blue", "red", "purple", "white"], default="green"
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
    from .tabular import normalize, match

    mode = choose(opts.gerber, opts.bom, opts.cpl, opts.parts, opts.mode)
    if mode == "fine" and opts.dnp_bom:
        raise ValueError("精细档请只使用 --bom 和 --cpl，避免两份装配表冲突")
    print(GUIDE[mode], flush=True)
    if not find_spec("OCP"):
        raise ValueError("STEP reader required. Run Install.cmd --step.")
    files = {
        "board.step": opts.assembly,
        "fab.zip": opts.gerber,
        "bom": opts.bom,
        "dnp_bom": opts.dnp_bom,
        "cpl": opts.cpl,
        "parts.json": opts.parts,
    }
    for k, p in files.items():
        if p and not p.is_file():
            raise ValueError(f"找不到 {k} 文件 {p}。示例在 samples/FOC_Pocket2，请替换为实际路径。")
    sources = {k: v.resolve(strict=True) for k, v in files.items() if v}
    print("[1/5] 检查输入和装配表", flush=True)
    hashes = {name: sha(p) for name, p in sources.items()}
    data = normalize(opts.bom, opts.cpl, opts.parts) if mode == "fine" else None
    from .tabular import read, filter_population
    population = data["bom"] if data else read(opts.dnp_bom, "BOM")[0] if opts.dnp_bom else {}
    if data:
        for msg in data["notes"]:
            print("提示 ·", msg, flush=True)
        if data["excluded"]:
            print("排除项", data["excluded"], flush=True)
    if opts.gerber:
        if not zipfile.is_zipfile(opts.gerber):
            raise ValueError("请提供含钻孔的单板 Gerber ZIP")
        with zipfile.ZipFile(opts.gerber) as z:
            if sum(f.file_size for f in z.infolist()) > 256 * 1024**2:
                raise ValueError("Oversized Gerber archive")
            for ext in (".GBL", ".GBS", ".GBO", ".GBP", ".GKO"):
                if sum(f.upper().endswith(ext) for f in z.namelist()) != 1:
                    raise ValueError("Gerber 需要且只能有一份 " + ext)
            if not any(f.upper().endswith(".DRL") for f in z.namelist()):
                raise ValueError("缺少公制钻孔 DRL")
    receipt = dict(
        mode=mode,
        files=hashes,
        quality=opts.quality,
        device=opts.device,
        palette=opts.palette,
        exposure=opts.exposure,
        ev_bias=opts.ev_bias,
    )
    with TemporaryDirectory(prefix="atlas-step-") as tmp:
        work = Path(tmp)
        for k in ("board.step", "fab.zip"):
            if k in sources:
                shutil.copyfile(sources[k], work / k)
        inputs = {k: sha(work / k) for k in ("board.step", "fab.zip") if k in sources}
        if any(
            sha(v) != hashes[k] or inputs.get(k, hashes[k]) != hashes[k] for k, v in sources.items()
        ):
            raise ValueError("输入在读取期间发生变化，请重新运行")

        def dump(name, value):
            (work / name).write_text(
                json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf8"
            )

        def worker(script, *args):
            cp = subprocess.run(
                [geo, "-I", "-B", "-X", "utf8", HERE / script, *args],
                cwd=work,
                stderr=subprocess.PIPE,
                encoding="utf8",
                errors="replace",
            )
            if cp.returncode:
                last = cp.stderr.strip().splitlines()
                raise ValueError(
                    f"{script} · {last[-1] if last else cp.returncode}。请核对导出的版次、层、单位和坐标。"
                )

        print("[2/5] 读取 STEP 装配与底面模型", flush=True)
        worker("read_step.py", "board.step", "raw")
        parts = json.loads((work / "raw.json").read_bytes())["parts"]
        if any(len(p["names"]) < 2 for p in parts) or not any(
            p["names"][1].startswith("Board~") for p in parts
        ):
            raise ValueError("需要含 Board~ 板体的立创专业版装配 STEP，单个实体不适用")
        receipt["source_groups"] = len(parts)
        descriptor = json.loads((work / "raw.json").read_bytes())
        parts, dropped = filter_population(parts, population, data["cpl"] if data else {})
        if dropped:
            descriptor["parts"] = parts
            dump("raw.json", descriptor)
            print("按 BOM 隐藏空贴模型", dropped, flush=True)
        receipt["suppressed"] = dropped
        receipt["population"] = "bom" if population else "as_exported"
        receipt["step_groups"] = len(parts)
        if data:
            visible = {
                p["names"][1].split("~")[0]
                for p in parts
                if p["lo"][2] < -0.01 and not p["names"][1].startswith("Board~")
            }
            lookup = match(data, visible)
            data["marks"] = {lookup[k.upper()]: v for k, v in data["marks"].items()}
            dump("tables.json", data)
            receipt.update(excluded=data["excluded"], notes=data["notes"])
        print("[3/5] 核对板框、开窗和贴装位置", flush=True)
        if mode != "basic":
            worker("layers.py")
            films = json.loads((work / "films.json").read_bytes())
            receipt.update(
                areas_mm2=films["areas"],
                outline_delta=films["edge_delta_mm"],
                paste_overlap=films["paste_coverage"],
            )
            if films["outside_copper"] > 0.01:
                raise ValueError("板外有铜，请核对原点、板框、钻孔及单位")
            if data:
                match(data, films["bounds"])
                if set(films["bounds"]) != set(films["refs"]):
                    raise ValueError("BOM / CPL 与底面实装不匹配")
                wrong = [
                    k
                    for k, v in films["refs"].items()
                    if v["offset"] > max(0.5, 0.12 * max(b - a for a, b in zip(*films["bounds"][k])))
                ]
                if wrong:
                    raise ValueError(
                        "底面坐标偏差过大 " + ", ".join(wrong) + "。请使用顶视坐标，不要预镜像。"
                    )
                receipt.update(references=len(films["refs"]), dnp=films["dnp"], marks=films["marks"])
        worker("step_finish.py", ".")
        if not opts.check:
            dump("manifest.json", dict(receipt, files=inputs))
            print("[4/5] 建立材质，测光并渲染", flush=True)
            with TemporaryDirectory() as env:
                subprocess.run(
                    [studio, "-I", "-B", "-X", "utf8", HERE / "photograph.py"],
                    cwd=work,
                    env=environment(env),
                    check=True,
                )
            result = json.loads((work / "actual.json").read_bytes())
            if sha(work / "actual.png") != result["png"]:
                raise ValueError("PNG 核验失败")
            result["inputs"] = receipt
            dump("actual.json", result)
            with zipfile.ZipFile(work / "share.zip", "w") as z:
                z.write(work / "actual.png", "actual.png")
        print("[5/5] 写入核验记录", flush=True)
        dump("manifest.json", receipt)
        out.mkdir(parents=True, exist_ok=False)
        for k in (
            ["manifest.json"]
            if opts.check
            else ["manifest.json", "actual.png", "scene.blend", "actual.json", "share.zip"]
        ):
            shutil.copyfile(work / k, out / k)
    print("Output", out, flush=True)
