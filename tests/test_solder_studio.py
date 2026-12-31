"""Studio must preserve the ordinary three modes unless explicitly requested."""

from pathlib import Path
import runpy
import tempfile
import unittest

app = runpy.run_path(str(Path(__file__).resolve().parents[1] / "studio.py"))


class StudioEvidence(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.paths = {k: "" for k in app["FIELDS"]}
        for k in ["step", "gerber"]:
            self.paths[k] = str(self.file(k))

    def file(self, name):
        p = self.root / name
        p.touch()
        return p

    def command(self, idx=2, **options):
        return app["command"](
            self.paths, idx, "final", "green", "balanced", "AUTO", self.root, check=True, **options
        )

    def test_assist_requires_consent(self):
        self.assertIn("BOM", app["preflight"](self.paths))
        with self.assertRaisesRegex(ValueError, "BOM"):
            self.command()
        for i in (0, 1):
            self.assertNotIn("--infer-assembly", self.command(i))
            with self.assertRaises(ValueError):
                self.command(i, assisted=True)
            with self.assertRaises(ValueError):
                self.command(i, process="missing")
        self.assertIn("未知", app["preflight"](self.paths, True))
        args = self.command(
            assisted=True, probe=self.file("probe test.ipc"), process=self.file("process.json")
        )
        for arg in ("--bom", "--cpl", "--parts", "--dnp-bom"):
            self.assertNotIn(arg, args)
        for arg in ("--check", "--infer-assembly", "--gerber", "--probe", "--process"):
            self.assertEqual(args.count(arg), 1)
        self.assertEqual(args[args.index("--probe") + 1], str(self.root / "probe test.ipc"))
        self.assertEqual(args[args.index("--mode") + 1], "fine")

    def test_incompatible_inputs(self):
        for key in ("parts", "bom", "cpl"):
            self.paths[key] = str(self.file(key))
            with self.assertRaisesRegex(ValueError, "清空"):
                self.command(assisted=True)
            self.paths[key] = ""
        with self.assertRaisesRegex(ValueError, "飞针"):
            self.command(probe=self.file("probe.ipc"))
        with self.assertRaisesRegex(ValueError, "飞针"):
            self.command(assisted=True, probe="missing")
        with self.assertRaisesRegex(ValueError, "工艺"):
            self.command(assisted=True, process="missing")

    def test_explicit_process_with_original_tables(self):
        self.paths.update(bom=str(self.file("a.csv")), cpl=str(self.file("b.csv")))
        args = self.command(process=self.file("per-side.json"))
        self.assertIn("--bom", args)
        self.assertIn("--cpl", args)
        self.assertNotIn("--infer-assembly", args)
        self.assertIn("--process", args)
        self.assertEqual(args[args.index("--appearance") + 1], "auto")
        self.assertNotIn("--process", self.command())
