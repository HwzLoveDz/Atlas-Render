import math
import unittest
import numpy as np
from atlas_render.engine.exposure import plan, stats
from atlas_render.cli import parser


class ExposureTests(unittest.TestCase):
    def test_prior_bright_lights(self):
        m = {"50": 0.1305, "75": 0.2385, "99": 3.105, "99.8": 3.62}
        rec = plan(m, 1.5)
        self.assertLess(rec["applied"], -0.5)
        self.assertLessEqual(m["99"] * 2 ** rec["applied"], 2.121)
        self.assertLess(plan(m, 1.5, "detail")["applied"], rec["applied"])

    def test_normal_scene_stays(self):
        m = {"50": 0.085, "75": 0.162, "99": 1.95, "99.8": 2.8}
        self.assertEqual(plan(m)["applied"], 0.0)
        self.assertLess(plan(m, 0.0, "balanced", -0.1)["applied"], 0.0)
        self.assertLessEqual(abs(plan({k: v * 4 for k, v in m.items()}, 2.0)["applied"] + 2), 0.14)

    def test_outliers(self):
        rgb = np.full((10000, 3), 0.12)
        rgb[:5, :] = 500
        rgb[10, 0] = math.nan
        self.assertAlmostEqual(stats(rgb)["99"], 0.12, 5)
        with self.assertRaises(ValueError):
            stats(np.zeros((10000, 3)))
        with self.assertRaises(ValueError):
            plan(stats(rgb), float("nan"))

    def test_cli(self):
        for name in ("balanced", "off", "detail"):
            args = parser().parse_args(["step", "board.step", "--exposure", name])
            self.assertEqual(args.exposure, name)
            args = parser().parse_args(["demo", "--exposure", name])
            self.assertEqual(args.exposure, name)
