import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from atlas_render import __version__
from atlas_render.cli import parser
from atlas_render.step_studio import assemble
from atlas_render.step_studio.tabular import match, normalize, read

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples/FOC_Pocket2"


class Contract(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name).resolve()
        self.b = self.dir / "bom.csv"
        self.c = self.dir / "cpl.csv"
        self.b.write_text(
            "位号,原生制造商料号,装配,供应商封装\nC1,cap,装配,0402\nR7,r,DNP,0402\n",
            encoding="utf-8-sig",
        )
        self.c.write_text(
            "Designator,Layer,Mid X,Mid Y,Rotation\nC1,Bottom Layer,10mil,2.2mm,90°\n",
            encoding="gb18030",
        )

    def test_sample(self):
        n = normalize(SAMPLE / "bom.csv", SAMPLE / "cpl.csv", SAMPLE / "parts.json")
        self.assertEqual(len(n["bottom"]), 50)
        self.assertTrue({"R24", "Y2", "J6", "C37", "C38"} <= set(n["bottom"]))
        self.assertEqual(n["bom"]["J6"]["mpn"], "5040500491")
        self.assertEqual(n["bom"]["R7"]["fit"], "DNP")
        with zipfile.ZipFile(SAMPLE / "fab.zip") as z:
            self.assertEqual(len(z.namelist()), 8)

    def test_same_version_cannot_hide_source_or_lock_changes(self):
        import json

        spec = importlib.util.spec_from_file_location("atlas_setup", ROOT / "install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        installer.HERE = self.dir
        installer.BASE = self.dir / ".atlas"
        (self.dir / "requirements").mkdir()
        for name in ("geo", "studio", "step"):
            (self.dir / "requirements" / (name + ".txt")).write_text(name, encoding="utf8")
        for name in ("geo", "studio"):
            path = installer.python(name)
            path.parent.mkdir(parents=True)
            path.touch()
        installer.package_files = lambda: [self.b]
        receipt = installer.BASE / "ready.json"

        def stamp(step):
            receipt.write_text(
                json.dumps(
                    {
                        "version": __version__,
                        "step": step,
                        "locks": installer.lock_digests(step),
                        "source": installer.source_signature(),
                    }
                ),
                encoding="utf8",
            )

        stamp(False)
        self.assertTrue(installer.current())
        self.assertFalse(installer.current(require_step=True))
        stamp(True)
        self.assertTrue(installer.current(require_step=True))
        self.b.write_text("edited", encoding="utf8")
        self.assertFalse(installer.current())
        stamp(True)
        (self.dir / "requirements/studio.txt").write_text("edited", encoding="utf8")
        self.assertFalse(installer.current())
        receipt.write_text("[]", encoding="utf8")
        self.assertFalse(installer.current())

    def test_unmatched_sizes_and_tones(self):
        extra = self.dir / "finish.json"
        extra.write_text('{"marks":{},"chip_sizes_mm":{"unknown":[0.5,0.5,0.2]}}', encoding="utf8")
        self.assertTrue(any("unknown" in note for note in normalize(self.b, self.c, extra)["notes"]))
        extra.write_text('{"marks":{},"ceramic_tones":{"R7":2}}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "R7"):
            normalize(self.b, self.c, extra)

    def test_chinese(self):
        t = normalize(self.b, self.c, None)
        self.assertEqual(t["bottom"], ["C1"])
        self.assertAlmostEqual(t["cpl"]["C1"]["x_mm"], 0.254)

    def test_dup_cpl(self):
        with self.c.open("a", encoding="gb18030") as fh:
            fh.write("c1,B,50,50,0\n")
        with self.assertRaisesRegex(ValueError, "第 3 行.*第 2 行"):
            normalize(self.b, self.c, None)

    def test_dup_bom(self):
        with self.b.open("a", encoding="utf8") as fh:
            fh.write("C1,s,装配,X\n")
        with self.assertRaisesRegex(ValueError, "重复"):
            normalize(self.b, self.c, None)

    def test_missing_model(self):
        with self.b.open("a", encoding="utf8") as fh:
            fh.write("R999,r,装配,0402\n")
        with self.c.open("a", encoding="gb18030") as fh:
            fh.write("R999,B,50,50,0\n")
        with self.assertRaisesRegex(ValueError, "R999"):
            match(normalize(self.b, self.c, None), {"C1"})

    def test_unfiltered_dnp_rejected(self):
        with self.assertRaisesRegex(ValueError, "R7"):
            match(normalize(self.b, self.c, None), {"C1", "R7"})

    def test_invalid(self):
        for x in ("NaN", "Inf", "1.2ft", "2mm"):
            self.c.write_text(f"ref,side,Mid X (mil),Mid Y(mil),deg\nC1,B,{x},10,0\n")
            with self.assertRaisesRegex(ValueError, "坐标"):
                read(self.c, "CPL")

    def test_early_error(self):
        self.b.write_text("no,ref\n1,C1\n")
        opt = parser().parse_args(
            [
                "step",
                str(SAMPLE / "board.step"),
                "--gerber",
                str(SAMPLE / "fab.zip"),
                "--bom",
                str(self.b),
                "--cpl",
                str(self.c),
            ]
        )
        import importlib.util

        if not importlib.util.find_spec("OCP"):
            self.skipTest("Optional STEP reader")
        with self.assertRaisesRegex(ValueError, "制造商料号"):
            assemble(opt, self.dir / "no", "missing", "missing", None)
        self.assertFalse((self.dir / "no").exists())

    def test_group(self):
        self.b.write_text('Designator,Manufacturer Part,Footprint\n"C1,C2",cap,0603\n')
        self.assertEqual(set(read(self.b, "BOM")[0]), {"C1", "C2"})

    def test_unknown_side(self):
        self.c.write_text("ref,side,x_mm,y_mm,deg\nC1,X,0,0,0\n")
        with self.assertRaisesRegex(ValueError, "板面"):
            read(self.c, "CPL")

    def test_launcher(self):
        spec = importlib.util.spec_from_file_location("app", ROOT / "studio.py")
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        self.assertEqual(app.VERSION, __version__)
        for i in range(3):
            args = app.command(
                {k: app.sample_path(k) for k in app.FIELDS},
                i,
                "proof",
                "green",
                "balanced",
                "AUTO",
                self.dir,
            )
            opts = parser().parse_args(args[args.index("step") :])
            self.assertEqual(bool(opts.bom), i == 2)
            self.assertEqual(bool(opts.dnp_bom), i < 2)
            self.assertEqual(bool(opts.gerber), i >= 1)
            self.assertNotIn("--parts", args)
            self.assertEqual(opts.appearance, "auto")

    def test_explicit_appearance_override(self):
        spec = importlib.util.spec_from_file_location("app", ROOT / "studio.py")
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        paths = {k: app.sample_path(k) for k in app.FIELDS}
        self.assertEqual(paths["parts"], "")
        self.assertIn("已齐", app.preflight(paths))
        paths["parts"] = str(SAMPLE / "parts.json")
        args = app.command(paths, 2, "final", "green", "balanced", "AUTO", self.dir)
        self.assertEqual(args[args.index("--parts") + 1], paths["parts"])

    def test_alternate(self):
        self.b.write_text(
            "位号,制造商料号,封装,转PCB\nC1,cap,,yes\nJ5,alternate,,no\n", encoding="utf8"
        )
        data = normalize(self.b, self.c, None)
        self.assertEqual(data["excluded"], ["J5"])
        self.assertTrue(any("C1" in v for v in data["notes"]))

    def test_view_and_top_table(self):
        self.c.write_text("ref,side,x_mm,y_mm,deg\nC1,T,0,0,0\n")
        data = normalize(self.b, self.c, None, "T")
        self.assertEqual(match(data, ["C1"]), {"C1": "C1"})
        with self.assertRaises(ValueError):
            normalize(self.b, self.c, None)
        opts = parser().parse_args(
            ["step", "a.step", "--side", "top", "--azimuth", "-25", "--elevation", "65"]
        )
        self.assertEqual((opts.side, opts.azimuth, opts.elevation), ("top", -25, 65))

    def test_g85_slot(self):
        from atlas_render.engine.fab import expand_slots, gg, MM, region

        text = "M48\nMETRIC,TZ\nT01C0.6\n%\nT01\nX1.0Y2.0G85X2.0Y2.0\nM30\n"
        primitives = [
            p
            for o in gg.ExcellonFile.from_string(expand_slots(text)).objects
            for p in o.to_primitives(MM)
        ]
        self.assertEqual(len(primitives), 1)
        for a, b in zip(region(primitives[0]).bounds, (0.7, 1.7, 2.3, 2.3)):
            self.assertAlmostEqual(a, b)
        with self.assertRaises(ValueError):
            expand_slots(text.replace("METRIC", "INCH"))

    def test_preflight(self):
        spec = importlib.util.spec_from_file_location("app", ROOT / "studio.py")
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        paths = {k: str(SAMPLE / v[1]) for k, v in app.FIELDS.items()}
        self.assertIn("已齐", app.preflight(paths))
        paths["bom"] = ""
        self.assertIn("BOM", app.preflight(paths))
        with self.assertRaises(ValueError):
            app.command(paths, 0, "proof", "green", "balanced", "AUTO", self.dir, el="nan")
