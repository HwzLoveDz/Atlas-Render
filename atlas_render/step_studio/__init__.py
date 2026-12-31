"""Source-led, single-view pipeline for PCB STEP assemblies."""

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
    "enhanced": "增强 · STEP + Gerber。加同版 BOM、CPL 可核对装配。",
    "fine": "精细 · 逐位号核对 BOM 与所选面 CPL。自动匹配器件外观与顶标，用户资料优先。",
}


def register(commands):
    p = commands.add_parser(
        "step",
        help="Basic / Enhanced / Fine · PCB STEP top / bottom view",
        description="\n".join(GUIDE.values()),
    )
    p.add_argument("assembly", type=Path)
    p.add_argument(
        "--side",
        choices=["auto", "top", "bottom"],
        default="auto",
        help="Pick a populated side or specify a view",
    )
    p.add_argument("--azimuth", type=float, help="绕板方位角，0 从下向上看")
    p.add_argument("--elevation", type=float, help="仰角 10–90 度")
    p.add_argument(
        "--dnp-bom",
        "--appearance-bom",
        type=Path,
        help="Optional BOM for component appearance and DNP suppression in Basic / Enhanced",
    )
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
    p.add_argument(
        "--quality",
        choices=["auto", "proof", "final", "ultra"],
        default="auto",
        help="Auto by Cycles device / 1120 / 2880 / 5760 pixels",
    )
    p.add_argument(
        "--appearance",
        choices=["auto", "offline", "source"],
        default="auto",
        help="Online lookup (auto, default) checks the cache before querying LCSC and TI by public part number. The gallery offers additional distributor searches for matched parts. Offline uses only local data. Source skips automatic markings and materials.",
    )
    p.add_argument("--offline", action="store_true", help="Never query external component sources")
    p.add_argument(
        "--infer-assembly",
        action="store_true",
        help="Fine preview only · use named STEP groups and optional flying-probe evidence",
    )
    p.add_argument(
        "--probe",
        type=Path,
        help="Explicit FlyingProbeTesting.json or IPC-D-356 for --infer-assembly",
    )
    p.add_argument("--process", type=Path, help="Fine · optional face-specific manufacturing JSON")
    p.add_argument(
        "--via-finish",
        choices=("auto", "open", "tented", "ink-plugged", "copper-capped"),
        default="auto",
        help="Fine · VIA drills only. Specify a finish only when confirmed.",
    )
    p.add_argument(
        "--check", action="store_true", help="Prepare and validate inputs without launching Blender."
    )


def choose(gerber, bom, cpl, parts, mode, infer=False):
    if infer:
        if not gerber or bom or cpl or parts or mode not in ("auto", "fine"):
            raise ValueError("辅助重建仅用于 STEP + Gerber，不能混用 BOM、CPL、外观覆盖或其他模式")
        return "fine"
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


def choose_side(parts, height):
    """Count components once, not triangles or the solder tails on the opposite side."""
    sides = {}
    for p in parts:
        name = p["names"][1].split("~")[0]
        if name == "Board" or name.lower() in (
            "topcopper",
            "bottomcopper",
            "topsilkscreen",
            "bottomsilkscreen",
        ):
            continue
        top, bottom = sides.get(name, (0, 0))
        sides[name] = max(top, p["hi"][2] - height), max(bottom, -p["lo"][2])
    return (
        "top"
        if sum(int(a > b) - int(a < b) for a, b in sides.values() if max(a, b) > 0.035) > 0
        else "bottom"
    )


def assemble(opts, out, geo, studio, environment):
    from .tabular import normalize, match

    if opts.elevation is not None and not 10 <= opts.elevation <= 90:
        raise ValueError("仰角范围为 10 到 90 度")
    if opts.azimuth is not None and not -360 <= opts.azimuth <= 360:
        raise ValueError("方位角范围为 -360 到 360 度")
    side = opts.side
    assisted = opts.infer_assembly
    if opts.probe and not assisted:
        raise ValueError("飞针文件仅与 --infer-assembly 一起使用")
    mode = choose(opts.gerber, opts.bom, opts.cpl, opts.parts, opts.mode, assisted)
    if (opts.process or opts.via_finish != "auto") and mode != "fine":
        raise ValueError("工艺配置用于精细模式，请提供完整装配资料或明确启用辅助重建")
    if mode == "fine" and opts.dnp_bom:
        raise ValueError("精细档请只使用 --bom 和 --cpl，避免两份装配表冲突")
    print(
        "精细 · 辅助重建预览，仅按可见模型显示，实装与空贴未知。" if assisted else GUIDE[mode],
        flush=True,
    )
    if not find_spec("OCP"):
        raise ValueError("缺少 STEP 读取器，请运行 Install.cmd --step。")
    files = {
        "board.step": opts.assembly,
        "fab.zip": opts.gerber,
        "bom": opts.bom,
        "dnp_bom": opts.dnp_bom,
        "cpl": opts.cpl,
        "probe": opts.probe,
        "parts.json": opts.parts,
        "process.json": opts.process,
    }
    for k, p in files.items():
        if p and not p.is_file():
            raise ValueError(f"找不到 {k} 文件 {p}。示例在 samples/FOC_Pocket2，请替换为实际路径。")
    sources = {k: v.resolve(strict=True) for k, v in files.items() if v}
    print("[1/5] 检查输入和装配表", flush=True)
    hashes = {name: sha(p) for name, p in sources.items()}
    from .tabular import read, filter_population
    from .camlib import check_layers, available_sides

    layer_files = {}
    if opts.gerber and zipfile.is_zipfile(opts.gerber):
        with zipfile.ZipFile(opts.gerber) as z:
            if sum(f.file_size for f in z.infolist()) > 256 * 1024**2:
                raise ValueError("制板包解压后超过 256 MiB，请仅保留单板所需文件")
            if side == "auto" and mode == "fine" and not assisted:
                rows = [p["side"] for p in read(opts.cpl, "CPL")[0].values()]
                if len(set(rows)) == 1 or len(available_sides(z)) == 2:
                    side = "top" if rows.count("T") > rows.count("B") else "bottom"
            if side != "auto" or len(available_sides(z)) < 2:
                side, layer_files = check_layers(z, side)
    top = side == "top"
    data = (
        normalize(opts.bom, opts.cpl, opts.parts, "T" if top else "B")
        if mode == "fine" and not assisted
        else None
    )

    population = (
        data["bom"] if data else read(opts.dnp_bom, "BOM", optional=True)[0] if opts.dnp_bom else {}
    )
    if data:
        for msg in data["notes"]:
            print("提示 ·", msg, flush=True)
        if data["excluded"]:
            print("排除项", data["excluded"], flush=True)
    if opts.gerber and not zipfile.is_zipfile(opts.gerber):
        raise ValueError("请提供含钻孔的单板 Gerber ZIP")
    receipt = dict(
        mode=mode,
        side=side,
        requested_side=opts.side,
        gerber_layers=layer_files,
        azimuth=opts.azimuth,
        elevation=opts.elevation,
        files=hashes,
        title="FOC_Pocket2"
        if opts.assembly.parts[-2:] == ("FOC_Pocket2", "board.step")
        else opts.assembly.stem,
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

        print("[2/5] 读取 STEP 装配与所选面模型", flush=True)
        worker("read_step.py", "board.step", "raw")
        descriptor = json.loads((work / "raw.json").read_bytes())
        parts = descriptor["parts"]
        receipt["source_groups"] = len(parts)
        receipt["assembly"] = layout = descriptor["assembly"]
        if repairs := layout.get("retessellated_planes"):
            note = f"按 STEP 闭合边界重新剖分了 {len(repairs)} 个微小平面，原面积与网格面积见 assembly.retessellated_planes"
            receipt.setdefault("notes", []).append(note)
            print(note, flush=True)
        if layout.get("ambiguous_refs") and (population or assisted):
            raise ValueError(
                "STEP 有重复实例位号，不能自动配对 BOM，请核对 " + str(layout["ambiguous_refs"])
            )
        if layout.get("unnamed_groups"):
            note = f"{layout['unnamed_groups']} 组无位号实体，仅保留几何，不推断物料"
            if data or assisted:
                raise ValueError(note + "。精细档请保留器件位号。")
            receipt.setdefault("notes", []).append(note)
            print(note, flush=True)
        receipt["empty_shapes"] = sorted(
            {n[1].split("~")[0] for n in descriptor.get("empty", []) if len(n) > 1}
        )
        populated = {p["names"][1].split("~")[0] for p in parts}
        missing = [
            k for k in receipt["empty_shapes"] if any(c.isdigit() for c in k) and k not in populated
        ]
        if missing:
            warning = "STEP 包含无曲面的子项，请核对 " + ", ".join(missing)
            print(warning, flush=True)
            if data:
                data["notes"].append(warning)
            else:
                receipt.setdefault("notes", []).append(warning)
        receipt["small_faces"] = descriptor.get("small_faces", [])
        if receipt["small_faces"]:
            warning = "未能网格化的微小曲面（位号、平方毫米）" + str(receipt["small_faces"])
            print(warning, flush=True)
            if data:
                data["notes"].append(warning)
            else:
                receipt.setdefault("notes", []).append(warning)
        parts, dropped = filter_population(parts, population, data["cpl"] if data else {})
        # Keep the contact surfaces for a visual DNP mask only. They must never be
        # added to the populated assembly, or counted as visible components.
        hidden = [p for p in descriptor["parts"] if p["names"][1].split("~", 1)[0].upper() in dropped]
        if hidden:
            descriptor["unpopulated"] = hidden
        if side == "auto":
            side = choose_side(parts, layout["thickness_mm"])
            receipt["side"] = side
            if opts.gerber:
                with zipfile.ZipFile(work / "fab.zip") as z:
                    _, receipt["gerber_layers"] = check_layers(z, side)
            top = side == "top"
        if opts.side == "auto":
            print("自动选面 ·", "顶面" if top else "底面", flush=True)
        if top:
            import numpy as np

            height = max(p["hi"][2] for p in parts if p["names"][1].startswith("Board~"))
            # Rotate the transient assembly by 180 degrees about Y. CAM/CPL follow in layers.
            with np.load(work / "raw.npz") as src:
                arrays = dict(src)
            for p in parts + hidden:
                points = arrays[p["key"] + "v"]
                points[:, 0] *= -1
                points[:, 2] = height - points[:, 2]
                p["lo"], p["hi"] = points.min(0).tolist(), points.max(0).tolist()
            np.savez(work / "raw.npz", **arrays)
            descriptor["top"] = True
        from .assembly import seating_plane

        seat = seating_plane(parts + hidden)
        if seat:
            layout["component_datum_mm"] = seat
            print(f"按装配实体检测到共同的贴装间隙 {seat} mm，保留模型坐标", flush=True)
        if top or dropped or seat:
            descriptor["parts"] = parts
            dump("raw.json", descriptor)
            if dropped:
                print("按 BOM 隐藏空贴模型", dropped, flush=True)
        receipt["suppressed"] = dropped
        receipt["population"] = "bom" if population else "as_exported"
        receipt["step_groups"] = len(parts)
        if assisted:
            from .infer import probe, reconstruct

            source = probe(work / "fab.zip", opts.probe)
            if opts.probe and sha(opts.probe) != hashes["probe"]:
                raise ValueError("飞针文件已变更，请重新检查")
            data, receipt["assembly_inference"] = reconstruct(parts, top, source)
            population = data["bom"]
            receipt["population"] = "inferred"
            for note in data["notes"]:
                print("提示 ·", note, flush=True)
        if data:
            visible = {
                p["names"][1].split("~")[0]
                for p in parts
                if p["lo"][2] < -0.01 and not p["names"][1].startswith("Board~")
            }
            lookup = match(data, visible)
            data["marks"] = {lookup[k.upper()]: v for k, v in data["marks"].items()}
            data["print_style"] = {
                lookup[k.upper()]: v for k, v in data.get("print_style", {}).items()
            }
            data["warm_contacts"] = [lookup[k.upper()] for k in data.get("warm_contacts", [])]
            data["auto_indices"] = opts.appearance != "source"
            if opts.process or opts.via_finish != "auto":
                from . import process as process_spec, packages

                config = process_spec.load(opts.process, opts.via_finish)
                for ref in config["wettable_flanks"]:
                    if (
                        ref not in lookup
                        or data["bom"][ref].get("fit") == "DNP"
                        or not packages.leadless(data["bom"][ref]["package"])
                    ):
                        raise ValueError(f"位号 {ref} 未匹配所选面的 QFN / DFN 等底端子封装")
                data["process"] = receipt["process"] = config
            dump("tables.json", data)
            receipt.update(excluded=data["excluded"], hand_fitted=data["hand_fitted"])
            receipt.setdefault("notes", []).extend(data["notes"])
        print("[3/5] 核对板框、开窗和贴装位置", flush=True)
        if mode != "basic":
            worker("layers.py")
            films = json.loads((work / "films.json").read_bytes())
            receipt.update(
                areas_mm2=films["areas"],
                via_mask=films["via_mask"],
                reflow=films.get("reflow", {}),
                outline_delta=films["edge_delta_mm"],
                paste_overlap=films["paste_coverage"],
                raw_overlap=films["raw_overlap"],
                plated_slot_paste_mm2=films["plated_slot_paste_mm2"],
            )
            if films.get("via_in_pad"):
                receipt["via_in_pad"] = films["via_in_pad"]
            if "via_finishes" in films:
                receipt["via_finishes"] = films["via_finishes"]
                receipt["original_paste_overlap"] = films["original_paste_overlap"]
            if "substrate" in films:
                receipt["substrate"] = films["substrate"]
            elif data:
                note = "制板轮廓与平板挤出条件不符，保留 STEP 板体"
                print(note, flush=True)
                receipt.setdefault("notes", []).append(note)
            if films["plated_slot_paste_mm2"]:
                note = (
                    f"钢网跨金属化槽 {films['plated_slot_paste_mm2']} mm²，"
                    f"原始重合 {films['raw_overlap']:.2%}，槽外 {films['paste_coverage']:.2%}。请复核插脚。"
                )
                print(note, flush=True)
                receipt.setdefault("notes", []).append(note)
            if films["outside_copper"] > 0.01:
                raise ValueError("板外有铜，请核对原点、板框、钻孔及单位")
            if data:
                match(data, films["bounds"])
                if set(films["bounds"]) != set(films["refs"]):
                    raise ValueError("BOM / CPL 与所选面实装不匹配")
                wrong = [
                    k
                    for k, v in films["refs"].items()
                    if v["offset"] > max(0.5, 0.12 * max(b - a for a, b in zip(*films["bounds"][k])))
                ]
                if wrong:
                    raise ValueError(
                        "所选面坐标偏差过大 " + ", ".join(wrong) + "。请使用顶视坐标，不要预镜像。"
                    )
                receipt.update(references=len(films["refs"]), dnp=films["dnp"], marks=films["marks"])
            for note in films.get("reflow", {}).get("warnings", []):
                print("提示 ·", note, flush=True)
                receipt.setdefault("notes", []).append(note)
        from .appearance import plan

        setting = opts.appearance
        if setting == "auto" and (opts.offline or opts.check):
            setting = "offline"
        appearance = plan(parts, population, setting, data, receipt.get("reflow", {}).get("profiles"))
        dump("appearance.json", appearance)
        worker("step_finish.py", ".")
        if data and setting != "source":
            from .mark_layout import refine

            measured = json.loads((work / "mark_faces.json").read_bytes())
            refine(appearance, population, films, measured)
            dump("appearance.json", appearance)
        receipt["appearance"] = appearance
        receipt["planned_marks"] = appearance["marks"]
        label = {"auto": "联网查询", "offline": "仅用本地", "source": "仅按原资料"}[setting]
        print(
            f"外观 · {label} ({setting}) · 计划顶标 {len(appearance['marks'])} · 已匹配商品图 {appearance['images']} 种",
            flush=True,
        )
        if not opts.check:
            dump("manifest.json", dict(receipt, files=inputs))
            print("[4/5] 建立材质，测光并渲染", flush=True)
            retry = work / "retry.json"
            for attempt in range(2):
                with TemporaryDirectory() as env:
                    process = subprocess.run(
                        [studio, "-I", "-B", "-X", "utf8", HERE / "photograph.py"],
                        cwd=work,
                        env=environment(env),
                    )
                if not process.returncode:
                    break
                if attempt or opts.device != "AUTO" or not retry.exists():
                    process.check_returncode()
                previous, backend, resolution = json.loads(retry.read_bytes())
                if backend not in ("CPU", "CUDA") or resolution not in ("proof", "final", "ultra"):
                    process.check_returncode()
                note = f"{previous} 渲染失败，已切换到 {backend} · {resolution}"
                receipt.setdefault("notes", []).append(note)
                print(note, flush=True)
                dump("manifest.json", dict(receipt, files=inputs, device=backend, quality=resolution))
            result = json.loads((work / "actual.json").read_bytes())
            for kind, skipped in (
                ("未找到可用的顶标平面", result.get("unprinted_marks", [])),
                (
                    "未识别出独立触点排",
                    sorted(set(films.get("warm_contacts", [])) - set(result.get("warm_contacts", [])))
                    if data
                    else [],
                ),
            ):
                if skipped:
                    note = kind + " · " + ", ".join(skipped)
                    print(note, flush=True)
                    receipt.setdefault("notes", []).append(note)
            if sha(work / "actual.png") != result["png"]:
                raise ValueError("PNG 核验失败")
            receipt["render_device"] = result["render_device"]
            receipt["resolution"] = result["resolution"]
            receipt["resolved_quality"] = result["resolved_quality"]
            receipt["printed_marks"] = result["marks"]
            result["inputs"] = receipt
            dump("actual.json", result)
            with zipfile.ZipFile(work / "share.zip", "w") as z:
                z.write(work / "actual.png", "actual.png")
        print("[5/5] 写入核验记录", flush=True)
        dump("manifest.json", receipt)
        if not opts.check:
            from ..gallery import appearance_note, write_gallery

            write_gallery([work], work / "index.html")
        out.mkdir(parents=True, exist_ok=False)
        for k in (
            ["manifest.json"]
            if opts.check
            else [
                "manifest.json",
                "actual.png",
                "scene.blend",
                "actual.json",
                "share.zip",
                "index.html",
            ]
        ):
            shutil.copyfile(work / k, out / k)
    if not opts.check:
        note, _ = appearance_note(receipt)
        if note:
            print("外观提示 · " + note, flush=True)
        print("Review:", out / "index.html", flush=True)
    print("Output", out, flush=True)
