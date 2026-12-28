"""Portable receipts and offline review. All file links are local to the selected collection."""

import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote

from . import __version__

BASE_FILES = ("geometry/board.json", "geometry/board.npz", "images/board.blend", "images/render.json")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text("utf8"))


def checked_files(out, report):
    files = list(BASE_FILES)
    for image in report["images"]:
        if not re.fullmatch(r"[\w+-]{1,39}\.png", image):
            raise ValueError("Invalid image name")
        files.append("images/" + image)
    for f in files:
        if (out / f).resolve() != out / f:
            raise ValueError("Review files must not be links")
    return files


def receipt(out, example, views, standard, scene, look):
    report = read(out / "images" / "render.json")
    subjects = checked_files(out, report)
    r = {
        "schema": 1,
        "atlas_render": __version__,
        "example": example,
        "views": views,
        "standard": standard,
        "scene_only": scene,
        "look": look,
        "files": {f: digest(out / f) for f in subjects},
    }
    with (out / "run.json").open("x", encoding="utf8") as f:
        json.dump(r, f, indent=2, ensure_ascii=False)


def load_run(out):
    out = out.resolve(strict=True)
    r = read(out / "run.json")
    if r["schema"] != 1:
        raise ValueError("Unknown run schema")
    report = read(out / "images" / "render.json")
    expected = checked_files(out, report)
    if set(expected) != set(r["files"]) or r["views"] != list(report["shots"]):
        raise ValueError("Incomplete receipt or shot list")
    if r["scene_only"] != report["scene_only"] or r["standard"] != (
        not r["scene_only"] and report["stage"] == "standard"
    ):
        raise ValueError("Receipt and image stage disagree")
    for file in expected:
        if digest(out / file) != r["files"][file]:
            raise ValueError("File changed since verification: " + file)
    return r, report, read(out / "geometry" / "board.json")["facts"]


def describe(folder, page):
    if not folder.is_relative_to(page.parent):
        raise ValueError("Keep all runs under the directory containing the gallery HTML")
    rc, report, facts = load_run(folder)
    base = folder.relative_to(page.parent)

    def href(f):
        return "./" + quote((base / f).as_posix())

    def entry(name, img):
        l, b, r, t = facts["outline_bounds"]
        warnings = list(report.get("warnings", []))
        if report["palette"] != facts["palette"] or (
            facts.get("custom_palette") and report.get("palette_override")
        ):
            warnings.append("Mask preview override. Refer to the source job for original color.")
        return {
            "shot": name,
            "image": href("images/" + img) if img else "",
            "title": str(facts["identity"]),
            "stage": "scene" if rc["scene_only"] else report["stage"],
            "face": "bare" if facts["mode"] == "bare" else facts["side"],
            "side": facts["side"],
            "geometry": [round(r - l, 3), round(t - b, 3), facts["thickness_mm"]],
            "finish": report["finish"].upper(),
            "mask": report["palette"],
            "resolution": report["resolution"],
            "samples": report["samples"],
            "engine": report["blender"],
            "device": report["images"][img]["device"] if img else "—",
            "dnp": facts["DNP"],
            "tin": facts["tinned_only"],
            "counts": facts["counts"],
            "probes": report["qa"]["finish_probes"],
            "warnings": warnings,
            "notes": report["notes"],
            "hash": facts["source"]["gerber_sha256"],
            "example": bool(rc["example"]),
            "blend": href("images/board.blend"),
            "report": href("images/render.json"),
            "board": href("geometry/board.json"),
            "receipt": href("run.json"),
        }

    if rc["scene_only"]:
        return [entry("scene", None)]
    return [entry(k, k.lstrip("@") + ".png") for k in rc["views"]]


def write_gallery(folders, page):
    page = page.resolve()
    if page.suffix.lower() != ".html" or not folders:
        raise ValueError("Choose an .html destination and one or more runs")
    frames = [entry for folder in folders for entry in describe(folder.resolve(), page)]
    template = Path(__file__).with_name("gallery.html").read_text("utf8")
    encoded = (
        json.dumps(frames, ensure_ascii=False, allow_nan=False)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    html = template.replace("__VERSION__", __version__).replace("__FRAMES__", encoded)
    with page.open("x", encoding="utf8") as f:
        f.write(html)
