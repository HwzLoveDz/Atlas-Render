"""Black-box release tests through the actual Windows wrapper, using only disposable data."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from atlas_render.cli import ENGINE

sys.path.insert(0, str(ENGINE))
import selftest

ROOT = Path(__file__).resolve().parents[1]


def call(*args, bad=None, cwd=ROOT):
    p = subprocess.run(
        [str(ROOT / "atlas.cmd"), *map(str, args)],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf8",
        errors="replace",
    )
    if (p.returncode != 0) != bool(bad) or (bad and bad not in p.stdout):
        raise AssertionError(f"{args} -> {p.returncode}\n" + p.stdout[-1100:])
    return p.stdout


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="arc-check-")
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name) / "样板 A"
        cls.base.mkdir()
        cls.cfg = selftest.witness(cls.base)
        cls.cfg["notes"] = ["</script><script>throw new Error(42)</script>"]
        cls.job = cls.base / "my job.json"
        cls.job.write_text(json.dumps(cls.cfg, ensure_ascii=False), encoding="utf8")
        cls.out = cls.base / "custom"
        cls.build = call(
            "render",
            cls.job,
            "--out",
            cls.out,
            "--views",
            "flat",
            "@R1",
            "--device",
            "CPU",
            "--threads",
            3,
            "--width",
            384,
            "--samples",
            3,
            cwd=cls.base,
        )

    def test_render_reopens_and_verifies(self):
        msg = call("verify", self.out, "--job", self.job)
        self.assertIn("finish probes 8", msg)
        self.assertIn("REVIEW:", msg)
        self.assertIn(str(self.out.resolve()), self.build)
        rc = json.loads((self.out / "run.json").read_text("utf8"))
        self.assertFalse(rc["standard"])
        self.assertEqual(set(rc["views"]), {"flat", "@R1"})
        for name, h in rc["files"].items():
            self.assertEqual(sha256((self.out / name).read_bytes()).hexdigest(), h)
        self.assertNotIn(str(self.base), json.dumps(rc))
        self.assertIn("images/R1.png", rc["files"])

    def test_tampering_is_detected(self):
        for file in [
            "images/R1.png",
            "images/board.blend",
            "images/render.json",
            "geometry/board.npz",
            "geometry/board.json",
        ]:
            with self.subTest(file=file):
                path = self.out / file
                before = path.read_bytes()
                try:
                    path.write_bytes(before + b" ")
                    call("verify", self.out, "--job", self.job, bad="File changed")
                finally:
                    path.write_bytes(before)
        for name, expected in [
            (self.job, "Different job"),
            (self.base / "fixture.zip", "Changed gerber"),
        ]:
            with self.subTest(file=name):
                before = name.read_bytes()
                try:
                    name.write_bytes(before + b" ")
                    call("verify", self.out, "--job", self.job, bad=expected)
                finally:
                    name.write_bytes(before)

    def test_proof_and_strict(self):
        call("verify", self.out, bad="Custom render")
        call("verify", self.out, "--job", self.job, "--standard", bad="standard-quality")
        strict = self.base / "strict"
        call("render", self.job, "--out", strict, "--strict", bad="Input warnings")
        self.assertFalse((strict / "images").exists())
        self.assertFalse((strict / "run.json").exists())
        call(
            "render",
            self.job,
            "--out",
            self.base / "low",
            "--quality",
            "final",
            "--width",
            256,
            bad="Final requires",
        )

    def test_no_overwrite(self):
        receipt = (self.out / "run.json").read_bytes()
        call("render", self.job, "--out", self.out, bad="Output exists")
        self.assertEqual((self.out / "run.json").read_bytes(), receipt)
        call("example", "--out", self.base, bad="Output exists")

    def test_gallery_is_local_and_escaped(self):
        page = self.base / "review.html"
        call("gallery", self.out, "--out", page)
        content = page.read_text("utf8")
        self.assertNotIn("https://", content)
        self.assertNotIn(str(self.base), content)
        self.assertNotIn("</script><script>", content)
        self.assertIn(r"\u003c/script\u003e", content)
        self.assertIn("./custom/images/R1.png", content)
        self.assertNotIn("__FRAMES__", content)
        call("gallery", self.out, "--out", page, bad="Output exists")

    def test_scene_only_and_optional_look(self):
        scene = self.base / "scene"
        look = self.base / "look.json"
        look.write_text('{"shots":{"flat":{"ortho":true,"roll":4}}}', encoding="utf8")
        call(
            "render",
            self.job,
            "--out",
            scene,
            "--scene-only",
            "--device",
            "CPU",
            "--views",
            "flat",
            "--look",
            look,
        )
        self.assertFalse(list((scene / "images").glob("*.png")))
        call("verify", scene, "--job", self.job, bad="--look")
        self.assertIn("scene", call("verify", scene, "--job", self.job, "--look", look))
        call("verify", scene, "--job", self.job, "--look", look, "--standard", bad="standard-quality")

    def test_export_example(self):
        dest = self.base / "editable"
        call("example", "--out", dest)
        self.assertEqual(
            {p.name for p in dest.iterdir()},
            {"top.json", "bottom.json", "bare.json", "socket.npz", "placement.csv", "arc36.zip"},
        )
        with zipfile.ZipFile(dest / "arc36.zip") as z:
            self.assertIsNone(z.testzip())
        call("prepare", dest / "bare.json", "--out", self.base / "bare geometry", "--strict")
        facts = json.loads((self.base / "bare geometry" / "board.json").read_text("utf8"))["facts"]
        self.assertEqual(facts["finish"]["tin_mm2"], 0)
        self.assertEqual(facts["counts"]["refs"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
