"""Local Windows launcher. Uses Tk from CPython, no server and no installed Atlas required."""

import json
import math
import os
import queue
import re
import runpy
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "samples" / "FOC_Pocket2"
VERSION = "0.3.0"
FIELDS = {
    "step": ("装配 STEP", "board.step", "*.step *.stp"),
    "gerber": ("制板 Gerber", "fab.zip", "*.zip"),
    "bom": ("物料 BOM", "bom.csv", "*.csv *.xlsx"),
    "cpl": ("坐标 CPL", "cpl.csv", "*.csv *.xlsx"),
    "parts": ("器件外观（可选）", "parts.json", "*.json"),
}
NAMES = ("基础", "增强", "精细")
PALETTES = {
    "松绿": "green",
    "石墨黑": "black",
    "靛蓝": "blue",
    "白色": "white",
    "红色": "red",
    "紫色": "purple",
}
PROFILES = {"平衡": "balanced", "强保护": "detail", "关闭": "off"}
BG = "#10161c"
CARD = "#19232c"
FG = "#f1f5f7"
DIM = "#a3b6c6"
MINT = "#72e4c5"
EDGE = "#293944"


def sample_path(key):
    """Use engineering files only. The optional example preset is opt-in."""
    return "" if key == "parts" else str(SAMPLE / FIELDS[key][1])


def ready():
    return runpy.run_path(str(ROOT / "install.py"))["current"](require_step=True)


def preflight(paths, assisted=False):
    """Report the highest available file set before starting the heavy worker."""
    have = {k for k, v in paths.items() if v.strip() and Path(v.strip().strip('"')).is_file()}
    if "step" not in have:
        return "缺装配 STEP，请导出带独立板体与器件的装配 STEP。"
    if "gerber" not in have:
        return "可用基础档 · 增强还需同版 Gerber ZIP（含钻孔）。"
    if assisted:
        return "辅助重建 · 仅预览可见模型，空贴和料号未知。先点「仅检查」核对。"
    missing = [k.upper() for k in ("bom", "cpl") if k not in have]
    if missing:
        return "可用增强档 · 精细还缺 " + "、".join(missing)
    return "精细档文件已齐 · 点「仅检查」核对板面、坐标和空贴。"


def extra_flags(paths, assisted=False, process="", probe=""):
    if assisted and any(paths.get(k, "").strip() for k in ("bom", "cpl", "parts")):
        raise ValueError("启用辅助重建前，请先清空 BOM、CPL 和器件外观文件。")
    if probe and not assisted:
        raise ValueError("飞针文件仅用于辅助重建。")
    flags = ["--infer-assembly"] if assisted else []
    for option, value, label in (("--probe", probe, "飞针"), ("--process", process, "工艺")):
        if value:
            if not Path(value).is_file():
                raise ValueError("请重新选择" + label + "文件。")
            flags.extend([option, str(value)])
    return flags


def command(
    paths,
    idx,
    quality,
    palette,
    profile,
    device,
    out,
    check=False,
    side="auto",
    az="",
    el="",
    appearance="auto",
    assisted=False,
    process="",
    probe="",
):
    extra = ["--side", side, "--appearance", appearance]
    if idx != 2 and (assisted or process or probe):
        raise ValueError("辅助重建和工艺文件仅用于精细模式。")
    extra += extra_flags(paths, assisted, process, probe)
    for flag, raw, low, high in [("--azimuth", az, -360, 360), ("--elevation", el, 10, 90)]:
        if raw.strip():
            try:
                num = float(raw)
                if not low <= num <= high:
                    raise ValueError
            except ValueError:
                raise ValueError(f"{flag} 请输入 {low} 至 {high} 的角度")
            extra += [flag, str(num)]
    if side == "top" and idx and paths["gerber"] == str(ROOT / "samples/FOC_Pocket2/fab.zip"):
        raise ValueError("样板仅含底层制板数据。看顶面请切到基础档，或选择自己的顶层资料。")
    args = [
        str(ROOT / ".atlas/geo/Scripts/python.exe"),
        "-I",
        "-B",
        "-X",
        "utf8",
        "-m",
        "atlas_render",
        "step",
    ]
    for k in list(FIELDS)[: 2 if assisted else (1, 2, 5)[idx]]:
        val = paths[k].strip().strip('"')
        if k == "parts" and not val:
            continue
        if not val or not Path(val).is_file():
            raise ValueError("请选择" + FIELDS[k][0] + "文件")
        if k != "step":
            args.append("--" + k)
        args.append(val)
    if idx < 2 and paths.get("bom", "").strip():
        args.extend(["--dnp-bom", paths["bom"].strip().strip('"')])
    return (
        args
        + [
            "--mode",
            ("basic", "enhanced", "fine")[idx],
            "--quality",
            quality,
            "--palette",
            palette,
            "--exposure",
            profile,
            "--device",
            device,
            "--out",
            str(out),
        ]
        + extra
        + (["--check"] if check else [])
    )


def perform(args, notify):
    tasks = []
    if not ready():
        tasks.append(
            ("安装", [sys.executable, "-IB", "-X", "utf8", str(ROOT / "install.py"), "--step"])
        )
    tasks.append(("出图", args))
    for label, cmd in tasks:
        notify("stage", label + " · 正在准备")
        errors = deque(maxlen=8)
        with subprocess.Popen(
            cmd,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as p:
            for line in p.stdout:
                s = line.strip()
                if not s:
                    continue
                errors.append(s)
                if re.match(r"\[\d+/\d+\]", s):
                    notify("stage", label + " " + s)
                elif s.startswith("外观提示 · "):
                    notify("appearance", s.removeprefix("外观提示 · "))
                elif s.startswith(
                    (
                        "Cycles ",
                        "外观 · ",
                        "联网查询 · ",
                        "按公开 C 编号",
                        "Downloading ",
                        "Using cached ",
                        "Collecting ",
                        "Installing collected",
                        "网络安装",
                        "Building wheel",
                    )
                ):
                    notify("detail", s[:76])
                elif "Sample " in s or "Denoising" in s or "Compositing" in s:
                    notify("detail", s.split("|")[-1].strip()[:76])
            code = p.wait()
        if code:
            msg = next(
                (
                    l
                    for l in reversed(errors)
                    if l.startswith(("ERROR:", "ValueError:", "RuntimeError:"))
                ),
                errors[-1] if errors else str(code),
            )
            raise RuntimeError(msg)
    return Path(args[args.index("--out") + 1])


class Studio:
    def __init__(self, root):
        self.root = root
        root.title(f"Atlas Render   /   {VERSION}")
        root.configure(bg=BG)
        root.minsize(924, 766)
        self.running = False
        self.result = None
        self.q = queue.Queue()
        self.demo = True
        self.timer = None
        self.photo = None
        self.idx = 2
        self.selected = {}
        self.fields = {}
        self.assisted = False
        self.advanced = {}
        self.bound_files = {}

        def label(parent, text, size=10, color=FG, bold=False, **opts):
            return tk.Label(
                parent,
                text=text,
                bg=parent["bg"],
                fg=color,
                font=("Microsoft YaHei UI", size, "bold" if bold else "normal"),
                anchor="w",
                **opts,
            )

        def button(parent, text, fn, accent=False):
            return tk.Button(
                parent,
                text=text,
                command=fn,
                bg=MINT if accent else EDGE,
                fg=BG if accent else FG,
                activebackground="#a0ead8",
                activeforeground=BG,
                relief="flat",
                bd=0,
                padx=12,
                pady=6,
                cursor="hand2",
                font=("Microsoft YaHei UI", 10, "bold" if accent else "normal"),
            )

        self._label, self._button = label, button
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=24, pady=(14, 10))
        label(top, "ATLAS   /   RENDER", 14, MINT, True).pack(side="left")
        label(top, f"{VERSION}     ·     Blender Cycles     /     本地渲染", 9, DIM).pack(
            side="right"
        )
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=24)
        left = tk.Frame(body, bg=CARD)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="both", padx=(18, 0))
        self.title = label(left, "", 13, FG, True)
        self.title.pack(fill="x", padx=16, pady=(12, 0))
        self.subtitle = label(left, "", 9, DIM)
        self.subtitle.pack(fill="x", padx=16, pady=5)
        self.image = tk.Label(left, bg=CARD, width=1, height=1)
        self.image.pack(expand=True, fill="both", padx=10, pady=4)
        self.image.bind("<Configure>", lambda e: self.resize())
        self.caption = label(left, "", 9, DIM)
        self.caption.pack(fill="x", padx=16, pady=12)
        h = tk.Frame(right, bg=BG)
        h.pack(fill="x")
        label(h, "01    输入资料", 11, FG, True).pack(side="left")
        self.source = button(h, "使用自己的板", self.toggle)
        self.source.pack(side="right")
        self.advanced_button = button(h, "精细选项", self.fine_options)
        self.advanced_button.pack(side="right", padx=(5, 5))
        tabs = tk.Frame(right, bg=BG)
        tabs.pack(fill="x", pady=9)
        self.tabs = []
        for i, n in enumerate(NAMES):
            b = button(tabs, n, lambda i=i: self.mode(i))
            b.pack(side="left", expand=True, fill="x", padx=1)
            self.tabs.append(b)
        self.hint = label(right, "", 9, DIM)
        self.hint.pack(fill="x", pady=(0, 7))
        for k, (title, _, _) in FIELDS.items():
            bar = tk.Frame(right, bg=BG)
            bar.pack(fill="x", pady=3)
            label(bar, title, 9, DIM, width=11).pack(side="left")
            var = self.selected[k] = tk.StringVar(value=sample_path(k))
            entry = tk.Entry(
                bar,
                textvariable=var,
                width=22,
                font=("Microsoft YaHei UI", 9),
                bg=CARD,
                fg=FG,
                insertbackground=MINT,
                disabledbackground=CARD,
                disabledforeground=DIM,
                relief="flat",
            )
            entry.pack(side="left", expand=True, fill="x", ipady=6)
            b = button(bar, "…", lambda key=k: self.pick(key))
            b.pack(side="right", padx=(5, 0))
            self.fields[k] = (entry, b)
            entry.bind("<KeyRelease>", lambda _: self.detail.config(text=self.hint_files()))
            if k in ("step", "gerber"):
                var.trace_add("write", self.reset_board_options)
        label(right, "02    摄影设置", 11, FG, True).pack(fill="x", pady=(12, 6))
        grid = tk.Frame(right, bg=BG)
        grid.pack(fill="x")
        self.options = []
        for i, (k, vals) in enumerate(
            [
                ("成图", ("自动分辨率", "预览 1120", "正式 2880", "超清 5760")),
                ("阻焊", tuple(PALETTES)),
                ("高光", tuple(PROFILES)),
                ("设备", ("AUTO", "CPU", "CUDA")),
            ]
        ):
            label(grid, k, 9, DIM).grid(row=i // 2, column=2 * (i % 2), padx=(0, 6), pady=5)
            box = ttk.Combobox(grid, values=vals, state="readonly", width=12)
            box.current(0)
            box.grid(row=i // 2, column=2 * (i % 2) + 1, padx=(0, 12), ipady=3)
            self.options.append(box)
        for i, (title, values) in enumerate(
            [
                ("板面", ["自动选面", "底面", "顶面"]),
                ("方位 °", ["", "0", "45", "90", "180", "-45"]),
                ("仰角 °", ["", "30", "45", "60", "75", "90"]),
            ]
        ):
            row, col = 2 + i // 2, 2 * (i % 2)
            label(grid, title, 9, DIM).grid(row=row, column=col, pady=4)
            ctrl = ttk.Combobox(
                grid, values=values, width=12, state="readonly" if not i else "normal"
            )
            ctrl.current(0)
            ctrl.grid(row=row, column=col + 1, padx=(0, 12), ipady=2)
            self.options.append(ctrl)
        label(grid, "外观", 9, DIM).grid(row=3, column=2, pady=4)
        look = ttk.Combobox(
            grid, values=("联网查询", "仅用本地", "仅按原资料"), width=12, state="readonly"
        )
        look.current(0)
        look.grid(row=3, column=3, padx=(0, 12), ipady=2)
        self.options.append(look)
        hints = (
            "优先用缓存，按需查公开料号。画册可核对更多来源。",
            "仅用本地资料，部分器件丝印或顶标为示意。",
            "仅按原资料渲染，不自动补充器件顶标或材质。",
        )
        hint = label(right, hints[0], 9, DIM)
        hint.pack(fill="x")
        look.bind("<<ComboboxSelected>>", lambda e: hint.config(text=hints[look.current()]))
        buttons = tk.Frame(right, bg=BG)
        buttons.pack(fill="x", pady=(14, 5))
        self.check = button(buttons, "仅检查", lambda: self.start(True))
        self.check.pack(side="left")
        self.go = button(buttons, "开始渲染", lambda: self.start(False), True)
        self.go.pack(side="left", fill="x", expand=True, padx=6)
        self.open = button(buttons, "结果目录", self.folder)
        self.open.pack(side="right")
        self.open.config(state="disabled")
        self.gallery = button(buttons, "看画册", self.review)
        self.gallery.pack(side="right", padx=6)
        self.gallery.config(state="disabled")
        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill="x", padx=24, pady=(10, 14))
        self.status = label(bottom, "", 10, MINT, True)
        self.status.pack(fill="x")
        self.detail = label(bottom, "", 9, DIM, wraplength=880, justify="left")
        self.detail.pack(fill="x")
        self.bar = ttk.Progressbar(bottom, maximum=100)
        self.bar.pack(fill="x", pady=(6, 0))
        self.mode(2)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.after(180, self.poll)

    def review(self):
        if self.result and (self.result / "index.html").is_file():
            os.startfile(self.result / "index.html")

    def folder(self):
        if self.result and self.result.is_dir():
            os.startfile(self.result)

    def quit(self):
        if self.running:
            self.detail.config(text="处理期间请保留此窗口，完成后可关闭。")
        else:
            self.root.destroy()

    def toggle(self):
        if self.running:
            return
        self.assisted = False
        self.advanced = {}
        self.demo = not self.demo
        for k, v in self.selected.items():
            v.set(sample_path(k) if self.demo else "")
        self.source.config(text="使用自己的板" if self.demo else "恢复样板")
        self.mode(self.idx if self.demo else 0)

    def mode(self, idx):
        if self.running:
            return
        self.idx = idx
        infer = idx == 2 and self.assisted
        self.advanced_button.config(
            state="normal" if idx == 2 and not self.demo else "disabled",
            text="精细选项 · 已设"
            if idx == 2 and (infer or self.advanced.get("process"))
            else "精细选项",
        )
        for i, b in enumerate(self.tabs):
            b.config(bg=MINT if i == idx else EDGE, fg=BG if i == idx else FG)
        for i, (k, (e, b)) in enumerate(self.fields.items()):
            disabled = self.demo or (k != "bom" and i >= (1, 2, 5)[idx]) or (infer and i >= 2)
            state = "disabled" if disabled else "normal"
            e.config(state=state)
            b.config(state=state)
            e.xview_moveto(1)
        self.hint.config(
            text=(
                "STEP · 可加 BOM 还原外观与空贴",
                "STEP + Gerber · 可加 BOM 识别器件",
                "辅助重建 · STEP + Gerber · 实装和空贴未知"
                if infer
                else "再加 BOM、CPL · 核对位号、焊脚与顶标",
            )[idx]
        )
        self.title.config(text="FOC_Pocket2   /   可拆卸尾板" if self.demo else "自定义装配")
        self.subtitle.config(text=NAMES[idx] + "模式    /    按摄影设置出图")
        self.show(
            ROOT / "docs/images/pocket2" / (["basic", "enhanced", "fine"][idx] + ".png")
            if self.demo
            else None,
            "示例图   ·   选择设置后点击开始渲染"
            if self.demo
            else "选择同一次导出的文件，底面坐标无需镜像",
        )
        self.status.config(text="准备就绪", fg=MINT)
        self.detail.config(
            text="分享用 share.zip 只含成图，请先核对板上可见信息。"
            if ready()
            else "首次自动安装约 399 MiB 依赖，请保持联网，预留 3 GiB 空间。"
        )

    def hint_files(self):
        return preflight(
            {k: v.get() for k, v in self.selected.items()}, self.idx == 2 and self.assisted
        )

    def fine_options(self):
        if self.demo or self.running or self.idx != 2:
            return
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.title("精细模式 · 装配与焊点")
        win.transient(self.root)
        win.configure(bg=BG, padx=20, pady=18)
        win.columnconfigure(0, weight=1)
        use = tk.BooleanVar(win, self.assisted)
        extra = {key: tk.StringVar(win, self.advanced.get(key, "")) for key in ("probe", "process")}

        def note(text, row, color=DIM):
            widget = self._label(win, text, 10, color, justify="left", wraplength=486)
            widget.grid(row=row, column=0, columnspan=2, sticky="ew", pady=4)
            return widget

        toggle = tk.Checkbutton(
            win,
            text="没有 BOM 和 CPL，按 STEP 辅助重建",
            variable=use,
            bg=BG,
            fg=MINT,
            selectcolor=CARD,
            activebackground=BG,
            activeforeground=FG,
            font=("Microsoft YaHei UI", 11, "bold"),
            relief="flat",
            anchor="w",
        )
        toggle.grid(row=0, column=0, columnspan=2, sticky="ew")
        note(
            "只预览可见模型。飞针数据可辅助核对位置，无法确认实装、空贴和料号。已有装配表请保持默认模式。",
            1,
        )

        def pick(key, pattern):
            value = filedialog.askopenfilename(parent=win, filetypes=[("文件", pattern)])
            if value:
                extra[key].set(value)

        def line(key, title, row, pattern):
            note(title, row, FG)
            entry = tk.Entry(
                win,
                textvariable=extra[key],
                width=40,
                font=("Microsoft YaHei UI", 10),
                bg=CARD,
                fg=FG,
                insertbackground=MINT,
                relief="flat",
                disabledbackground=CARD,
                disabledforeground=DIM,
            )
            entry.grid(row=row + 1, column=0, sticky="ew", ipady=7)
            browse = self._button(win, "选择", lambda: pick(key, pattern))
            browse.grid(row=row + 1, column=1, padx=(8, 0))
            return entry, browse

        probe = line(
            "probe",
            "飞针文件（选填，留空时从 Gerber ZIP 查找）",
            2,
            "*.json *.ipc *.d356 *.356 *.net",
        )
        line("process", "本板面工艺 JSON（选填）", 4, "*.json")
        note(
            "默认按钻孔和阻焊层显示。填孔盖铜或可润湿侧翼需工艺资料确认。输入路径随本次板卡使用，更换 STEP 或 Gerber 后请重新选择。",
            6,
        )
        alert = note("", 7, "#ffad82")

        def refresh():
            for widget in probe:
                widget.config(state="normal" if use.get() else "disabled")
            alert.config(text="")

        def apply():
            options = {k: v.get().strip().strip('"') for k, v in extra.items()}
            if not use.get():
                options["probe"] = ""
            try:
                extra_flags({k: v.get() for k, v in self.selected.items()}, use.get(), **options)
            except ValueError as exc:
                alert.config(text=str(exc))
                return
            self.assisted = use.get()
            self.advanced = options
            self.bound_files = {k: self.selected[k].get() for k in ("step", "gerber")}
            win.destroy()
            self.mode(2)
            self.detail.config(text=self.hint_files())

        toggle.config(command=refresh)
        refresh()
        actions = tk.Frame(win, bg=BG)
        actions.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._button(actions, "应用", apply, True).pack(side="right")
        self._button(actions, "取消", win.destroy).pack(side="right", padx=10)
        win.bind("<Escape>", lambda _: win.destroy())
        win.deiconify()
        win.grab_set()
        return win

    def reset_board_options(self, *_):
        if not (self.assisted or any(self.advanced.values())):
            return
        changed = any(old and old != self.selected[k].get() for k, old in self.bound_files.items())
        self.bound_files = {k: self.selected[k].get() for k in ("step", "gerber")}
        if changed:
            self.assisted = False
            self.advanced = {}
            if not self.running:
                self.mode(self.idx)

    def pick(self, k):
        p = filedialog.askopenfilename(filetypes=[(FIELDS[k][0], FIELDS[k][2])])
        if p:
            self.selected[k].set(p)
            self.detail.config(text=self.hint_files())
            self.fields[k][0].xview_moveto(1)

    def show(self, path, caption):
        self.caption.config(text=caption)
        self.photo = tk.PhotoImage(file=str(path)) if path and path.exists() else None
        self.resize()

    def resize(self):
        if self.photo:
            scale = max(
                1,
                math.ceil(self.photo.width() / max(1, self.image.winfo_width())),
                math.ceil(self.photo.height() / max(1, self.image.winfo_height())),
            )
            self.scaled = self.photo.subsample(scale)
            self.image.config(image=self.scaled)
        else:
            self.image.config(image="")

    def start(self, check):
        if self.running:
            return
        opt = [v.get() for v in self.options]
        out = ROOT / "renders" / ("shot-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        try:
            args = command(
                {k: v.get() for k, v in self.selected.items()},
                self.idx,
                ("auto", "proof", "final", "ultra")[self.options[0].current()],
                PALETTES[opt[1]],
                PROFILES[opt[2]],
                opt[3],
                out,
                check,
                {"顶面": "top", "底面": "bottom", "自动选面": "auto"}[opt[4]],
                opt[5],
                opt[6],
                ("auto", "offline", "source")[self.options[7].current()],
                assisted=self.idx == 2 and self.assisted,
                **(self.advanced if self.idx == 2 else {}),
            )
        except ValueError as e:
            self.status.config(text=str(e), fg="#ffad82")
            self.detail.config(text=self.hint_files())
            return
        self.running = True
        self.appearance_note = ""
        self.starttime = time.monotonic()
        self.stage = "准备中"
        self.estimated = (0 if ready() else 130) + (
            30 if check else (220, 60, 135, 380)[self.options[0].current()]
        )
        self.detail.config(text="耗时受下载速度、模型规模和设备影响。")
        for ctrl in [
            self.source,
            self.advanced_button,
            self.check,
            self.go,
            *self.tabs,
            *self.options,
            *[e for row in self.fields.values() for e in row],
        ]:
            ctrl.config(state="disabled")

        def work():
            try:
                self.q.put(("ok", perform(args, lambda k, v: self.q.put((k, v)))))
            except Exception as e:
                self.q.put(("failed", str(e)))

        threading.Thread(target=work).start()

    def poll(self):
        while not self.q.empty():
            k, v = self.q.get()
            if k == "stage":
                self.stage = v
            elif k == "detail":
                self.detail.config(text=v)
            elif k == "appearance":
                self.appearance_note = v
            else:
                self.running = False
                for b in (self.source, self.check, self.go, *self.tabs):
                    b.config(state="normal")
                for opt in self.options:
                    opt.config(state="normal" if opt in self.options[5:7] else "readonly")
                self.mode(self.idx)
                if k == "failed":
                    self.status.config(text="未完成 · 修正后可直接重试", fg="#ffad82")
                    self.go.config(text="重新渲染")
                    self.detail.config(text=v[:320])
                    self.bar["value"] = 0
                else:
                    self.go.config(text="开始渲染")
                    self.result = v
                    self.gallery.config(
                        state="normal" if (v / "index.html").is_file() else "disabled"
                    )
                    self.open.config(state="normal")
                    self.bar["value"] = 100
                    if (v / "actual.png").exists():
                        self.show(v / "actual.png", "本次成图    /    " + v.name)
                        self.status.config(text="完成 · 打开结果目录查看原图和 scene.blend")
                    else:
                        self.status.config(text="检查通过 · 结果目录内含 manifest.json")
                    receipt = json.loads((v / "manifest.json").read_bytes())
                    if "resolution" in receipt:
                        w, h = receipt["resolution"]
                        gpu = receipt["render_device"]
                        count = len(receipt.get("printed_marks", {}))
                        self.status.config(
                            text=f"完成 · {w} × {h} · {gpu['name']} · 器件顶标 {count} 处"
                        )
                    alerts = list(receipt.get("notes", []))
                    if receipt.get("excluded"):
                        alerts.append("已排除 " + ", ".join(receipt["excluded"]))
                    summary = str(v)
                    if receipt.get("mode") == "fine" and receipt.get("reflow"):
                        r = receipt["reflow"]
                        through = r.get("through", {})
                        refs = set(r["joints_by_ref"]) | set(through.get("joints_by_ref", {}))
                        summary = (
                            f"立体焊点覆盖 {len(refs)}/{receipt['references']} 个器件"
                            f" · 贴片 {r['joint_count']} · 通孔 {through.get('joint_count', 0)}"
                            + (
                                " · 实装未知"
                                if receipt.get("population") == "inferred"
                                else f" · 空贴露金 {sum(r['bare_dnp'].values())} 处"
                            )
                        )
                    if alerts:
                        summary = " · ".join(alerts)[:135] + "（详见 manifest.json）"
                    self.detail.config(text="\n".join(filter(None, [summary, self.appearance_note])))
        if self.running:
            elapsed = int(time.monotonic() - self.starttime)
            eta = (
                f"预计还需 {self.estimated - elapsed} 秒" if elapsed < self.estimated else "仍在处理"
            )
            self.bar["value"] = min(96, elapsed / self.estimated * 100)
            self.status.config(
                text=f"{self.stage}     ·     已用 {elapsed} 秒     /     {eta}（估算）", fg=MINT
            )
        self.root.after(180, self.poll)


if __name__ == "__main__":
    app = tk.Tk()
    app.geometry("1080x794")
    Studio(app)
    app.mainloop()
