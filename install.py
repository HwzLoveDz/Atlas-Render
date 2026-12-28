"""Build two project-local Python environments from wheel hashes and install the CLI."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import venv
import time

HERE = Path(__file__).resolve().parent
BASE = HERE / ".atlas"


def python(name):
    return BASE / name / "Scripts" / "python.exe"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def invoke(py, *args):
    subprocess.run([str(py), "-I", "-B", "-X", "utf8", *map(str, args)], cwd=HERE, check=True)


def pip(py, command, *items):
    invoke(
        py, "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input", command, *items
    )


def install_env(group, locks, wheels):
    dst = BASE / group
    if dst.is_symlink() or dst.resolve().parent != BASE:
        raise ValueError("Environment must be inside this checkout")
    if dst.exists() and not (dst / "pyvenv.cfg").is_file():
        raise ValueError(f"{dst} exists and is not a virtual environment")
    py = python(group)
    if not py.is_file():
        print(f"Creating {dst}", flush=True)
        venv.EnvBuilder(with_pip=True, clear=False).create(dst)
    invoke(
        py,
        "-c",
        "import sys,pathlib; assert sys.prefix != sys.base_prefix and "
        "pathlib.Path(sys.prefix).resolve() == pathlib.Path(sys.argv[1]).resolve() and "
        "sys.version_info[:2]==(3,11)",
        dst,
    )
    opts = [
        "--only-binary=:all:",
        "--require-hashes",
        "--no-compile",
        "--progress-bar",
        "on" if sys.stdout.isatty() else "off",
    ]
    if wheels:
        opts.extend(["--no-index", "--find-links", str(wheels)])
    else:
        opts.extend(["--index-url", "https://pypi.org/simple", "--retries", "3", "--timeout", "90"])
    for name in locks:
        if wheels and (wheels / name).is_dir():
            opts.extend(["--find-links", str(wheels / name)])
        opts.extend(["-r", str(HERE / "requirements" / (name + ".txt"))])
    for attempt in range(2):
        try:
            pip(py, "install", *opts)
            break
        except subprocess.CalledProcessError:
            if wheels or attempt:
                raise
            print("网络安装失败，3 秒后重试一次。仍失败请检查网络或使用离线安装。", flush=True)
            time.sleep(3)
    pip(py, "check")


def install_project():
    # Build only the files that belong in the Python package. Never copy local outputs or secrets.
    with tempfile.TemporaryDirectory(dir=BASE, prefix="build-") as tmp:
        stage = Path(tmp)
        package = HERE / "atlas_render"
        files = list(package.glob("*.py")) + list((package / "engine").glob("*.py"))
        files.extend((package / "step_studio").glob("*.py"))
        files.append(package / "gallery.html")
        files.extend(
            package / "examples" / "arc36" / name
            for name in (
                "top.json",
                "bottom.json",
                "bare.json",
                "placement.csv",
                "arc36.zip",
                "socket.npz",
            )
        )
        for path in files:
            if path.resolve() != path:
                raise ValueError("Package files must not be symbolic links")
            dest = stage / path.relative_to(HERE)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        shutil.copyfile(HERE / "LICENSE", stage / "LICENSE")
        shutil.copyfile(HERE / "pyproject.toml", stage / "pyproject.toml")
        pip(
            python("geo"),
            "install",
            "--no-cache-dir",
            "--no-compile",
            "--force-reinstall",
            "--no-index",
            "--no-deps",
            "--no-build-isolation",
            str(stage),
        )
    pip(python("geo"), "check")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--step", action="store_true", help="Install STEP support (OCP)")
    p.add_argument(
        "--wheelhouse", type=Path, help="Offline wheel folder, flat or with geo/studio/step folders"
    )
    args = p.parse_args()
    if (
        sys.version_info[:2] != (3, 11)
        or platform.system() != "Windows"
        or platform.machine().lower() not in ("amd64", "x86_64")
        or sys.maxsize < 2**32
    ):
        p.error("This build targets 64-bit CPython 3.11 on Windows x64.")
    wheels = args.wheelhouse.resolve(strict=True) if args.wheelhouse else None
    if BASE.resolve() != BASE or BASE.is_symlink():
        p.error("Use a normal local .atlas directory.")
    BASE.mkdir(exist_ok=True)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    ready = BASE / "ready.json"
    if ready.is_file():
        ready.unlink()
    locks = ["geo", "step"] if args.step else ["geo"]
    print("[1/4] 几何与装配依赖", flush=True)
    install_env("geo", locks, wheels)
    print("[2/4] Blender Cycles 依赖", flush=True)
    install_env("studio", ["studio"], wheels)
    print("[3/4] 本地程序", flush=True)
    install_project()
    print("[4/4] 环境自检", flush=True)
    invoke(python("geo"), "-m", "atlas_render", "doctor", *(["--step"] if args.step else []))
    ready.write_text(
        json.dumps(
            {
                "python": platform.python_version(),
                "version": (HERE / "atlas_render/engine/_version.py").read_text().split(chr(34))[1],
                "step": args.step,
                "locks": {f: digest(HERE / "requirements" / f"{f}.txt") for f in locks + ["studio"]},
            },
            indent=2,
        ),
        encoding="utf8",
    )
    print("Ready. Open Start.cmd or try atlas.cmd demo", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Install failed: {exc}")
