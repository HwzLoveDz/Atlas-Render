"""Read-only visual regression for the bundled Fine shot. Run with the geo environment."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
# Pixel boxes are specific to this camera and illustration, never render inputs.
# Thresholds are error budgets in 8-bit code values. A local regression must
# not be hidden by a large, easy-to-match background.
CROPS = {
    "whole": (0, 0, 2880, 2160, 1.55),
    "center": (1200, 530, 1020, 860, 4.1),
    "J2": (1190, 134, 675, 535, 3.9),
    "J4": (2070, 404, 650, 650, 3.3),
    "J6": (100, 932, 700, 900, 1.95),
    "U3": (1560, 810, 372, 352, 4.8),
    "U4": (876, 735, 564, 458, 3.9),
    "Y2": (1380, 570, 250, 224, 5.8),
    "D2": (1721, 1050, 283, 241, 5.8),
    "Q1": (1690, 493, 288, 220, 3.6),
    "C1": (1465, 1111, 702, 567, 4.2),
    "R7": (1742, 980, 506, 457, 4.5),
    "vias": (1348, 1090, 352, 212, 3.4),
}


def rgb(path):
    with Image.open(path) as im:
        if im.size != (2880, 2160):
            raise ValueError(f"Expected a full-resolution 2880 x 2160 image: {path.name}")
        return np.asarray(im.convert("RGB"), dtype=np.int16)


def compare(image, reference):
    diff = np.abs(rgb(image) - rgb(reference))
    return {
        name: dict(mae=round(float(diff[y : y + h, x : x + w].mean()), 4), limit=limit)
        for name, (x, y, w, h, limit) in CROPS.items()
    }


def verify(folder):
    image = folder / "actual.png"
    receipt = json.loads((folder / "actual.json").read_bytes())
    reference = ROOT / "docs/images/showcase/bottom.png"
    if (
        receipt["mode"] != "fine"
        or receipt["samples"] != 56
        or hashlib.sha256(image.read_bytes()).hexdigest() != receipt["png"]
    ):
        raise ValueError("Expected the unmodified Fine final render with its matching receipt.")
    if receipt["inputs"] != json.loads((folder / "manifest.json").read_bytes()):
        raise ValueError("Manifest does not match receipt")
    # This comparison is only valid for the canonical shot. An appearance
    # preset may change, but the underlying engineering inputs must agree.
    for name in ("board.step", "fab.zip", "bom.csv", "cpl.csv"):
        sample = ROOT / "samples/FOC_Pocket2" / name
        key = name.removesuffix(".csv")
        if receipt["inputs"]["files"].get(key) != hashlib.sha256(sample.read_bytes()).hexdigest():
            raise ValueError(f"Different fixture: {name}")
    if image.read_bytes() == reference.read_bytes():
        raise ValueError("A gallery image cannot stand in for a render")
    scores = compare(image, reference)
    failed = [name for name, r in scores.items() if r["mae"] > r["limit"]]
    if not scores["whole"]["mae"]:
        raise ValueError("The reference lacks R24; inspect the population and input files")
    print(json.dumps(dict(regions=scores, review=failed), indent=2))
    if failed:
        raise SystemExit("Review the appearance of: " + ", ".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    verify(parser.parse_args().folder)
