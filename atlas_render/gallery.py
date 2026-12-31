"""Portable receipts and offline review. External part searches require a deliberate click."""

import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote

from . import __version__

# Public part pages for manual review only, not evidence of a particular legend.
PRODUCT_PAGES = {
    "STM32G473CEU6": "https://www.st.com/resource/en/technical_note/tn1433-reference-device-marking-schematics-for-stm32-microcontrollers-and-microprocessors-stmicroelectronics.pdf#page=25",
}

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


def appearance_note(receipt):
    """Describe this render's markings without changing its input or output records."""
    look = receipt.get("appearance") or {}
    if look.get("setting") not in ("auto", "offline"):
        return "", ""
    if look["setting"] == "offline":
        return (
            "本次仅用本地资料，部分器件丝印或顶标为示意。选择「联网查询」可补充器件资料。",
            "Local data only. Some component markings are illustrative. "
            "Choose Online lookup to check for more detail.",
        )
    items = look.get("items", {})
    refs = [
        ref
        for ref in receipt.get("printed_marks", {})
        if items.get(ref, {}).get("basis") in ("model-illustration", "value-illustration")
    ]
    zh = en = ""
    if refs:
        names = ", ".join(refs[:3]) + (f" (+{len(refs) - 3})" if len(refs) > 3 else "")
        zh = f"部分器件丝印或顶标为示意。{names} 按型号或标称值标注。"
        en = f"Some component markings are illustrative. Part numbers or nominal values were used for {names}."
    return zh, en


def review_parts(receipt):
    """Use public catalogue matches or known manufacturer records, never raw receipt URLs."""
    from .step_studio.catalog import SKU
    from .step_studio.markings import CODES

    look = receipt.get("appearance") or {}
    if look.get("setting") != "auto":
        return []
    # A SKU can have several requested MPNs. Mismatched requests stay unlinked.
    matches = {}
    for record in look.get("catalog", {}).values():
        sku, mpn = record.get("sku"), record.get("mpn")
        if record.get("status") not in ("cache", "live"):
            continue
        if not isinstance(sku, str) or not SKU.fullmatch(sku):
            continue
        if not isinstance(mpn, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_+.,()/#-]{0,79}", mpn
        ):
            continue
        matches.setdefault(sku, set()).add(mpn.upper())
    rows = {}
    for ref, item in look.get("items", {}).items():
        sku = item.get("sku")
        if item.get("lookup") in ("cache", "live") and len(matches.get(sku, ())) == 1:
            mpn = next(iter(matches[sku]))
        elif not sku and item.get("basis") == "manufacturer":
            # Some manufacturer-confirmed parts have no distribution number.
            codes = [m for m, (_, url) in CODES.items() if item.get("reference") == url]
            if len(codes) != 1:
                continue
            mpn = codes[0]
        else:
            continue
        key = (sku, mpn)
        if key not in rows:
            # Manufacturer links come from trusted local references, not a board file.
            query = quote(mpn, safe="")
            rows[key] = dict(
                refs=[],
                mpn=mpn,
                maker=CODES[mpn][1] if mpn in CODES else PRODUCT_PAGES.get(mpn),
                lcsc=f"https://www.lcsc.com/product-detail/{sku}.html" if sku else None,
                digikey="https://www.digikey.com/en/products/result?keywords=" + query,
                mouser="https://www.mouser.com/c/?q=" + query,
            )
        rows[key]["refs"].append(ref)
    return list(rows.values())


def inspection(receipt, result):
    """Project physical aperture centres through this exact saved Blender camera."""
    matrix = result.get("review_projection")
    flow = receipt.get("reflow") or {}
    if not matrix or receipt.get("mode") != "fine":
        return []
    top = receipt["side"] == "top"
    out = []

    def add(row, kind):
        x, y = row["xy_mm"]
        point = (x if top else -x, y, row.get("contact_z_mm", 0.0425), 1.0)
        u, v, _, w = [sum(a * b for a, b in zip(axis, point)) for axis in matrix]
        if w <= 0 or max(abs(u), abs(v)) > w:
            return
        out.append(
            dict(
                kind=kind,
                refs=row.get("refs", []),
                state=row.get("state", "via"),
                why=row.get("profile") or row.get("reason") or row.get("finish"),
                xy=row["xy_mm"],
                uv=[round(0.5 + 0.5 * u / w, 7), round(0.5 - 0.5 * v / w, 7)],
                number=row.get("id"),
            )
        )

    for row in flow.get("windows", []):
        add(row, "smt")
    for row in flow.get("dry_contacts", []):
        add(row, "smt")
    for row in flow.get("through", {}).get("holes", []):
        if row["refs"] or row["state"] == "joint":
            add(row, "tht")
    for number, row in enumerate(receipt.get("via_in_pad", []), 1):
        add({"id": number, **row}, "via")
    return sorted(
        out,
        key=lambda x: (
            x["state"] not in ("review", "flat", "dry", "unknown"),
            x["kind"] != "via",
            x["refs"],
            -x["xy"][1],
            x["xy"][0],
        ),
    )


def step_frame(receipt, result, title, href):
    """Use the selected face's receipts. Never infer fitted parts from STEP mesh counts."""
    assembly = receipt["assembly"]
    return {
        "step": True,
        "title": title,
        "shot": receipt["mode"],
        "face": receipt["side"],
        "stage": "preview" if result["resolved_quality"] == "proof" else "standard",
        "image": href("actual.png"),
        "resolution": result["resolution"],
        "samples": result["samples"],
        "device": result["render_device"]["backend"],
        "engine": result["blender"],
        "mask": receipt["palette"],
        "thickness": round(assembly["thickness_mm"], 3),
        "fitted": receipt.get("references"),
        "joints": result.get("illustrative_joints"),
        "through": result.get("through_joints", 0),
        "inspection": inspection(receipt, result),
        "inference": {k: receipt["assembly_inference"][k] for k in ("matched", "unmodelled")}
        if receipt.get("assembly_inference")
        else None,
        "dnp": receipt.get("dnp", receipt.get("suppressed", [])),
        "marks": receipt.get("printed_marks", {}),
        "appearanceSetting": (receipt.get("appearance") or {}).get("setting"),
        "appearanceNote": appearance_note(receipt),
        "reviewParts": review_parts(receipt),
        "warnings": receipt.get("notes", []),
        "hash": receipt["files"]["board.step"],
        "blend": href("scene.blend"),
        "board": href("manifest.json"),
        "report": href("actual.json"),
        "share": href("share.zip"),
    }


def describe(folder, page):
    if not folder.is_relative_to(page.parent):
        raise ValueError("Keep all runs under the directory containing the gallery HTML")
    base = folder.relative_to(page.parent)

    def href(f):
        return "./" + quote((base / f).as_posix())

    if (folder / "manifest.json").exists() and not (folder / "run.json").exists():
        for name in ("actual.png", "scene.blend", "manifest.json", "actual.json", "share.zip"):
            path = folder / name
            if not path.is_file() or path.resolve() != path:
                raise ValueError("A complete STEP render is required: " + name)
        manifest, result = read(folder / "manifest.json"), read(folder / "actual.json")
        if result["inputs"] != manifest or digest(folder / "actual.png") != result["png"]:
            raise ValueError("STEP image or manifest does not match its render report")
        return [step_frame(manifest, result, manifest.get("title", folder.name), href)]

    rc, report, facts = load_run(folder)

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
            "sampleName": "ARC 36" if rc["example"] else "",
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
    write_frames(frames, page)


def write_frames(frames, page):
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
