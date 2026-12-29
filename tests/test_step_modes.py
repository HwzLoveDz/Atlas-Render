import unittest
import subprocess
import sys
from pathlib import Path
from atlas_render.step_studio import choose, HERE
from atlas_render.cli import parser


class SourceModes(unittest.TestCase):
    def test_auto(self):
        for count, mode in enumerate(["basic", "enhanced", "fine"]):
            args = [True] * count + [False] * (2 - count)
            self.assertEqual(choose(args[0], args[1], args[1], False, "auto"), mode)
        self.assertEqual(choose(True, True, True, True, "auto"), "fine")

    def test_partial(self):
        for args in [(0, 1, 1, 1), (1, 0, 1, 0), (1, 1, 0, 0), (1, 0, 0, 1)]:
            with self.assertRaises(ValueError):
                choose(*args, "auto")

    def test_no_silent_downgrade(self):
        with self.assertRaises(ValueError):
            choose(True, False, False, False, "fine")
        with self.assertRaises(ValueError):
            choose(True, True, True, False, "enhanced")

    def test_cli(self):
        opts = parser().parse_args(["step", "a.step", "--gerber", "fab.zip", "--check"])
        self.assertTrue(opts.check)
        self.assertEqual(opts.gerber, Path("fab.zip"))

    def test_packaged_reader(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                "import runpy,sys;runpy.run_path(sys.argv[1])",
                HERE / "layers.py",
            ],
            check=True,
        )

    def test_plated_slot_accounting(self):
        from atlas_render.step_studio.layers import coverage, drill
        import io
        import zipfile
        from shapely import box
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            for kind,y in [("PTH",1),("NPTH",3)]:
                z.writestr("Drill_"+kind+"_Through.DRL",
                    f"METRIC,TZ\nT01C0.6\nT01\nX1.0Y{y}.0G85X2.0Y{y}.0\nX4.0Y{y}.0\n")
        with zipfile.ZipFile(buf) as z:
            holes,_,_,slots=drill(z)
        paste=box(0,0,5,4)
        after,before,excluded=coverage(paste,paste-holes,slots)
        self.assertAlmostEqual(excluded,0.883,places=2)
        self.assertLess(before,after)
        self.assertLess(after,0.95)  # NPTH slot and round holes remain in scope.
        with self.assertRaises(ValueError):
            coverage(slots,paste,slots)
