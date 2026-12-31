"""Review the real STEP output contract without requiring a GPU in CI."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atlas_render.cli import demo_args, parser
from atlas_render.gallery import appearance_note, digest, review_parts, write_gallery


class StepGalleryTests(unittest.TestCase):
    def test_default_demo_uses_foc_and_gerber_is_explicit(self):
        default = parser().parse_args(demo_args(["demo"]))
        self.assertEqual(default.appearance, "auto")
        self.assertFalse(default.offline)
        opts = parser().parse_args(demo_args(["demo", "--offline"]))
        self.assertEqual(opts.cmd, "step")
        self.assertEqual(opts.assembly.parent.name, "FOC_Pocket2")
        self.assertEqual(opts.quality, "proof")
        self.assertTrue(opts.offline)
        self.assertEqual(
            [opts.gerber.name, opts.bom.name, opts.cpl.name], ["fab.zip", "bom.csv", "cpl.csv"]
        )
        self.assertIsNone(opts.parts)
        self.assertEqual(demo_args(["demo", "--side=all"]), ["demo", "--side=all"])

    def test_appearance_note_only_identifies_printed_illustrations(self):
        items = {
            "U1": {"basis": "model-illustration"},
            "U2": {"basis": "manufacturer"},
            "R3": {"basis": "value-illustration"},
            "R4": {"basis": "value-illustration"},
            "L1": {"basis": "parts-file"},
        }
        receipt = {
            "appearance": {"setting": "auto", "items": items},
            "printed_marks": {"U1": "ABC", "U2": "123", "R3": "101", "L1": "220"},
        }
        for note in appearance_note(receipt):
            self.assertIn("U1", note)
            self.assertIn("R3", note)
            self.assertNotRegex(note, "U2|R4|L1|联网查询|Online lookup")
        receipt["printed_marks"] = {"U2": "123"}
        self.assertEqual(appearance_note(receipt), ("", ""))

    def test_only_offline_renders_suggest_auto(self):
        zh, en = appearance_note({"appearance": {"setting": "offline"}})
        self.assertIn("部分器件丝印或顶标为示意", zh)
        self.assertIn("联网查询", zh)
        self.assertIn("Online lookup", en)
        receipt = {
            "appearance": {"setting": "offline", "items": {"U1": {"basis": "model-illustration"}}},
            "printed_marks": {"U1": "ABC"},
        }
        self.assertEqual(appearance_note(receipt), (zh, en))
        self.assertEqual(appearance_note({"appearance": {"setting": "source"}}), ("", ""))
        self.assertEqual(appearance_note({}), ("", ""))

    def test_review_parts_require_unambiguous_online_match(self):
        item = {"sku": "C5218862", "lookup": "cache"}
        record = {
            "sku": "C5218862",
            "mpn": "DRV8311HRRWR",
            "status": "cache",
            "url": "https://example.invalid/not-a-reference",
        }
        look = {
            "setting": "auto",
            "items": {"U2": item, "U4": item, "U6": dict(item, lookup="mismatch")},
            "catalog": {"one": record},
        }
        receipt = {"appearance": look}
        (row,) = review_parts(receipt)
        self.assertEqual(row["refs"], ["U2", "U4"])
        self.assertTrue(row["maker"].startswith("https://www.ti.com/"))
        self.assertNotIn("example.invalid", str(row))
        self.assertTrue(row["digikey"].endswith("keywords=DRV8311HRRWR"))
        self.assertTrue(row["mouser"].endswith("q=DRV8311HRRWR"))
        self.assertTrue(row["lcsc"].endswith("/C5218862.html"))
        for mode in ["source", "offline", None]:
            self.assertEqual(review_parts({"appearance": dict(look, setting=mode)}), [])
        for field, value in [("mpn", "not a part"), ("sku", "bad"), ("status", "mismatch")]:
            invalid = dict(look, catalog={"x": dict(record, **{field: value})})
            self.assertEqual(review_parts({"appearance": invalid}), [])
        look["catalog"]["two"] = dict(record, mpn="ANOTHER")
        self.assertEqual(review_parts(receipt), [])

    def test_verified_manufacturer_without_a_distributor_number(self):
        from atlas_render.step_studio.markings import CODES

        item = {"basis": "manufacturer", "reference": CODES["MA600AGQE-0000-Z"][1]}
        look = {"setting": "auto", "items": {"U3": item}}
        (row,) = review_parts({"appearance": look})
        self.assertEqual(row["mpn"], "MA600AGQE-0000-Z")
        self.assertIsNone(row["lcsc"])
        self.assertEqual(row["maker"], item["reference"])
        item["reference"] = "https://example.invalid/"
        self.assertEqual(review_parts({"appearance": look}), [])

    def test_step_folder(self):
        with TemporaryDirectory() as root:
            base = Path(root).resolve()
            folder = base / "board #1"
            folder.mkdir()
            page = base / "collection.html"
            receipt = dict(
                title="</script><script>",
                mode="basic",
                side="top",
                assembly={"thickness_mm": 1.6},
                files={"board.step": "a" * 64},
                palette="green",
                suppressed=["R2"],
                step_groups=400,
            )
            (folder / "manifest.json").write_text(json.dumps(receipt), "utf8")
            with self.assertRaisesRegex(ValueError, "complete STEP"):
                write_gallery([folder], page)
            for name in ("actual.png", "scene.blend", "share.zip"):
                (folder / name).write_bytes(b"fixture")
            result = dict(
                inputs=receipt,
                png=digest(folder / "actual.png"),
                blender="4.5.3",
                render_device={"backend": "CPU"},
                resolution=[1120, 840],
                resolved_quality="proof",
                samples=8,
            )
            (folder / "actual.json").write_text(json.dumps(result), "utf8")
            write_gallery([folder], page)
            html = page.read_text("utf8")
            self.assertIn("./board%20%231/scene.blend", html)
            self.assertNotIn("</script><script>", html)
            self.assertNotIn(str(base), html)
            self.assertIn('"fitted": null', html)
            self.assertNotIn("FOC_Pocket2", html)
            self.assertNotIn("ARC 36", html)
            with self.assertRaises(FileExistsError):
                write_gallery([folder], page)
            (folder / "actual.png").write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "does not match"):
                write_gallery([folder], base / "other.html")
