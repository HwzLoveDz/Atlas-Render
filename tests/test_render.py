r"""Run against the installed wheel: .atlas\geo\Scripts\python.exe -I -B tests/test_render.py"""

from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

import numpy as np
import shapely as sh
from atlas_render.cli import ENGINE, GEO, SAMPLE, PACKAGE, new_output
from atlas_render.gallery import write_gallery

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import assembly
import fab
import parts_cad
import placements
import render
import selftest
import spec


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="atlas files ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def cfg(self, face="top"):
        job = spec.read_spec(SAMPLE / (face + ".json"))
        spec.validate_job(job)
        return job

    def test_isolated_wheel(self):
        self.assertTrue(sys.flags.isolated)
        self.assertNotEqual(sys.prefix, sys.base_prefix)
        self.assertTrue(PACKAGE.is_relative_to(Path(sys.prefix).resolve()))
        self.assertFalse(PACKAGE.is_relative_to(ROOT / "atlas_render"))

    def test_example_rebuilt_from_scratch(self):
        out = self.base / "rebuilt"
        subprocess.run([GEO, "-I", "-B", ROOT / "tools" / "build_arc36.py", out], check=True)
        self.assertEqual(
            sorted(f.name for f in SAMPLE.iterdir()), sorted(f.name for f in out.iterdir())
        )
        for generated in out.iterdir():
            self.assertEqual(
                sha256(generated.read_bytes()).hexdigest(),
                fab.digest(SAMPLE / generated.name),
                generated.name,
            )

    def test_output_reuse_and_missing_inputs(self):
        with self.assertRaisesRegex(ValueError, "exists"):
            new_output(self.base, "new")
        for field in ("identity", "side", "mode", "palette", "gerber", "thickness_mm", "finish"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                d = self.cfg()
                del d[field]
                spec.validate_job(d)

    def test_manifest_types(self):
        for key, value in [
            ("notes", "why"),
            ("size_mm", [-3, 6]),
            ("expected_refs", "U1"),
            ("thickness_mm", True),
            ("custom_palette", ["121212"] * 2),
            ("ink_color", "black"),
            ("open_vias", "false"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                spec.validate_job({**self.cfg(), key: value})

    def test_duplicate_keys_nonfinite(self):
        path = self.base / "job.json"
        for text in ('{"u":{"f":1,"f":2}}', '{"x":1e999}', '{"x":NaN}', '{"x":Infinity}', "[]"):
            path.write_text(text, encoding="utf8")
            with self.subTest(text=text), self.assertRaises(ValueError):
                spec.read_spec(path)

    def test_population_and_frames(self):
        top = self.cfg()
        bottom = self.cfg("bottom")
        a, data = placements.normalized(top, SAMPLE)
        b, _ = placements.normalized(bottom, SAMPLE)
        self.assertEqual((len(a), len(b)), (42, 15))
        self.assertEqual(data["placements_sha256"], fab.digest(SAMPLE / "placement.csv"))
        self.assertEqual({x["ref"] for x in a if x["state"] == "dnp"}, {"R8"})
        self.assertEqual({x["ref"] for x in a if x["state"] == "tinned_only"}, {"R19"})
        self.assertEqual({x["ref"] for x in b if x["state"] == "dnp"}, {"R21"})
        values = {x["ref"]: x["at"] for x in a + b}
        np.testing.assert_allclose(values["J1"], [9.7, 2.28, 0.0])
        np.testing.assert_allclose(values["U3"], [-10.27, 12.68, 0.0])
        self.assertTrue(all(part["at"][0] < 0 for part in b))
        self.assertTrue(all(part["at"][0] > 0 for part in a))

    def test_face_frame_already_flipped(self):
        job = selftest.witness(self.base)
        original = deepcopy(job)
        job.update(xy_frame="face", angle_frame="face")
        for item in job["parts"]:
            item["at"][0] *= -1
            item["at"][2] = 180 - item["at"][2]
        self.assertEqual(
            placements.normalized(original, self.base), placements.normalized(job, self.base)
        )

    def test_bad_population_rejected(self):
        cfg = self.cfg()
        for delta in [
            {"dnp": ["R19"]},
            {"overrides": {"R8": {"ref": "R1"}}},
            {"fitted": []},
            {"dnp": ["R8", "U5"]},
            {"expected_refs": ["R8"]},
            {"mode": "bare"},
            {"angle_frame": ""},
        ]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                placements.normalized({**cfg, **delta}, SAMPLE)

    def test_unreviewed_cpl_rejected(self):
        columns = "Designator,Footprint,Mid X,Mid Y,Rotation,Layer"
        row = "C1,C0402,10,10,90,T"
        job = {
            "mode": "assembled",
            "side": "top",
            "xy_frame": "top",
            "angle_frame": "top",
            "placements": "test.csv",
            "fitted": ["C1"],
        }
        for header, values in [
            (columns + ",dnp", row + ",Yes"),
            (columns + ",Layer", row + ",B"),
            (columns, row + ",UNKNOWN"),
            (columns, row + "\n" + row),
            (columns + ",Pad X", row + ",0"),
            (columns, row[:-1] + "?"),
            ("", ""),
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                (self.base / "test.csv").write_text(header + "\n" + values, encoding="utf8")
                placements.normalized(job, self.base)

    def test_picklist_mm_mil_and_inch(self):
        for s, n in [("1in", 25.4), ("1000mil", 25.4), (" 25.4 mm ", 25.4), ("-.5", -0.5)]:
            self.assertAlmostEqual(placements.mm(s), n)
        for bad in ("", "0.7 cm", "NaN", "R2"):
            with self.assertRaises(ValueError):
                placements.mm(bad)

    def test_values_only_xlsx(self):
        ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        path = self.base / "demo.xlsx"

        def sheet(formula):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "xl/sharedStrings.xml", f'<sst xmlns="{ns}"><si><t>R1</t></si></sst>'
                )
                archive.writestr(
                    "xl/worksheets/sheet1.xml",
                    f'<worksheet xmlns="{ns}"><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="C1">{formula}<v>7</v></c></row></sheetData></worksheet>',
                )

        sheet("")
        self.assertEqual(placements.rows(path), [["R1", "", "7"]])
        sheet("<f>3+4</f>")
        with self.assertRaisesRegex(ValueError, "formulas"):
            placements.rows(path)

    def test_cam_surfaces_and_keepouts(self):
        for name, num, fitted, empty, silver in [
            ("top", 154, 40, 1, 1),
            ("bottom", 54, 14, 1, 0),
            ("bare", 0, 0, 0, 0),
        ]:
            with self.subTest(face=name):
                cfg = self.cfg(name)
                art, trace = fab.layers(cfg, SAMPLE)
                parts, _ = placements.normalized(cfg, SAMPLE)
                tin, bare, _, info = assembly.map_finish(art, parts, cfg["mode"])
                self.assertEqual(trace["warnings"], [])
                self.assertEqual(len(sh.get_parts(art["holes"])), 4)
                self.assertEqual(len(sh.get_parts(art["vias"])), 45)
                self.assertEqual(len(parts), fitted + empty + silver)
                self.assertEqual(info["finish"]["matched_windows"], num)
                self.assertEqual(len(info["mask_checks"]), num + 2 * empty)
                self.assertEqual(len(info["DNP"]), empty)
                self.assertEqual(len(info["tinned_only"]), silver)
                self.assertFalse(info["finish"]["DNP_with_paste"])
                self.assertFalse(info["finish"]["shared_openings"])
                self.assertLess((art["silk"] & art["mask"]).area, 1e-6)
                self.assertLess((art["silk"] & art["vias"]).area, 1e-6)
                self.assertLess((art["vias"] & art["mask"]).area, 1e-6)
                self.assertEqual(tin.is_empty, name == "bare")
                self.assertTrue(bare.area > 0)
                self.assertLess((bare & tin).area, 1e-6)
                if name == "top":
                    holes = art["holes"]
                    refs = {x["ref"]: x for x in parts}
                    self.assertGreater(
                        min(
                            sh.Point(*assembly.g.apply2(u, v, *refs["J1"]["at"])).distance(holes)
                            for u, v in refs["J1"]["pads_mm"]
                        ),
                        1.4,
                    )
                    self.assertTrue(
                        all(
                            tin.covers(sh.Point(*p))
                            for r, k, p, a in info["mask_checks"]
                            if r == "R19"
                        )
                    )
                    self.assertTrue(
                        all(
                            bare.covers(sh.Point(*p))
                            for r, k, p, a in info["mask_checks"]
                            if r == "R8"
                        )
                    )

    def test_tangency_drops_only_zero_area_edges(self):
        a = sh.box(0, 0, 4, 4)
        regions = sh.union_all([sh.box(1, 1, 2, 2), sh.box(4, 0, 5, 1)])
        art = {"mask": regions, "cu": a, "holes": sh.Polygon(), "paste": sh.Polygon()}
        _, surface, _, _ = assembly.map_finish(art, [], "bare")
        self.assertTrue(surface.equals(sh.box(1, 1, 2, 2)))

    def test_duplicate_layer_and_polarity(self):
        job = selftest.witness(self.base)
        with self.assertRaisesRegex(ValueError, "polarity"):
            fab.layers({**job, "mask_polarity": "unknown"}, self.base)
        with zipfile.ZipFile(self.base / "fixture.zip", "a") as f:
            f.writestr("alt/MS.GBS", f.read("ms.GBS"))
        with self.assertRaisesRegex(ValueError, "expected one layer"):
            fab.layers(job, self.base)
        job["layers"] = {"mask": "ms.GBS"}
        _, meta = fab.layers(job, self.base)
        self.assertEqual(meta["layers"]["mask"], "ms.GBS")

    def test_cad_binary_and_npz(self):
        f = self.base / "triangle.stl"
        triangle = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 2, 0, 0, 0, 3, 0, 0)
        f.write_bytes(bytes(80) + struct.pack("<I", 1) + triangle)
        np.testing.assert_equal(
            parts_cad.load_piece(f, {}), np.array([[[0, 0, 0], [2, 0, 0], [0, 3, 0]]])
        )
        f.write_bytes(f.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "STL"):
            parts_cad.load_piece(f, {})
        d = self.cfg()["overrides"]["J1"]
        arr = [
            parts_cad.load_piece(SAMPLE / piece["file"], piece).reshape(-1, 3)
            for piece in d["pieces"]
        ]
        np.testing.assert_allclose(np.ptp(np.concatenate(arr), axis=0), d["bounds_mm"], atol=0.05)

    @unittest.skipUnless(find_spec("OCP"), "Run Install.cmd --step to enable")
    def test_step_round_trip(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs

        target = self.base / "box.step"
        sink = STEPControl_Writer()
        self.assertEqual(
            sink.Transfer(BRepPrimAPI_MakeBox(2, 3, 1.25).Shape(), STEPControl_AsIs), IFSelect_RetDone
        )
        self.assertEqual(sink.Write(str(target)), IFSelect_RetDone)
        data = parts_cad.load_piece(target, {})
        self.assertEqual(data.shape, (12, 3, 3))
        np.testing.assert_allclose(np.ptp(data.reshape(-1, 3), axis=0), [2, 3, 1.25])
        # Face winding should produce a positive signed volume, not just correct bounds.
        self.assertAlmostEqual(float(np.linalg.det(data).sum() / 6), 7.5)

    def test_png_export_drops_text_without_pixel_changes(self):
        from PIL import Image, PngImagePlugin

        path = self.base / "example.png"
        text = PngImagePlugin.PngInfo()
        text.add_text("File", "workspace-hidden.blend")
        text.add_itxt("Project", "internal-label")
        im = Image.new("RGB", (16, 16), (19, 107, 73))
        im.save(path, pnginfo=text)
        self.assertIn(b"workspace-hidden", path.read_bytes())
        render.drop_text_chunks(path)
        self.assertNotIn(b"workspace-hidden", path.read_bytes())
        self.assertNotIn(b"internal-label", path.read_bytes())
        with Image.open(path) as reopened:
            self.assertEqual(reopened.tobytes(), im.tobytes())

    def test_review_rejects_unrelated_paths(self):
        with self.assertRaisesRegex(ValueError, "under the directory"):
            write_gallery([self.base], self.base / "nested" / "album.html")
        with self.assertRaisesRegex(ValueError, "html"):
            write_gallery([self.base], self.base / "wrong.png")


if __name__ == "__main__":
    unittest.main(verbosity=2)
