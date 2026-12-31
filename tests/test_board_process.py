"""Only explicitly identified via drills can acquire a conductive cap."""

import unittest
import shapely as sh
from atlas_render.step_studio import process
from atlas_render.step_studio.layers import coverage


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.a = (1.5, 2, 0.30)
        self.b = (2.5, 2, 0.30)
        self.bores = [sh.Point(x, y).buffer(d / 2, quad_segs=16) for x, y, d in (self.a, self.b)]
        self.pad = sh.box(1, 1.60, 3, 2.40)
        self.open = self.pad.difference(sh.union_all(self.bores))
        self.drills = [self.a, self.b]
        self.outline = sh.box(0, 0, 10, 5)

    def run_case(self, finish, **overrides):
        d = dict(side="bottom", x_mm=1.50, y_mm=2, diameter_mm=0.30, finish=finish)
        cfg = process.validate(dict(vias=[{**d, **overrides}]))
        return process.resolve(cfg, self.drills, False, self.outline, self.pad, self.pad, self.open)

    def test_default_unchanged(self):
        x = process.resolve({}, self.drills, False, self.outline, self.pad, self.pad, self.open)
        self.assertTrue(x["pads"].equals(self.open))
        self.assertEqual(x["relief"], self.drills)
        self.assertEqual(x["events"], [])

    def test_cap_one_hole_only(self):
        x = self.run_case("copper-capped")
        self.assertTrue(x["pads"].covers(self.bores[0]))
        self.assertFalse(x["pads"].contains(self.bores[1].centroid))
        self.assertEqual(x["relief"], [self.b])
        self.assertEqual(x["events"][0]["xy_mm"], [1.5, 2])
        self.assertGreater(x["pads"].area, self.open.area + 0.069)
        self.assertLess(coverage(self.pad, self.open, sh.Polygon())[0], 0.95)
        self.assertGreater(coverage(self.pad, x["pads"], sh.Polygon())[0], 0.95)
        self.assertLess(coverage(sh.box(2, 1.65, 4, 2.35), x["pads"], sh.Polygon())[0], 0.95)

    def test_plug_and_tent_are_not_copper(self):
        for mode in ("ink-plugged", "tented", "open"):
            x = self.run_case(mode)
            self.assertTrue(x["pads"].equals(self.open))
            self.assertEqual(x["mask"].covers(self.bores[0]), mode != "tented")
            self.assertEqual(x["plug"].is_empty, mode != "ink-plugged")

    def test_top_view_center_is_mirrored_once(self):
        cfg = process.validate(
            dict(vias=[dict(side="top", x_mm=-1.5, y_mm=2, diameter_mm=0.30, finish="copper-capped")])
        )
        x = process.resolve(cfg, self.drills, True, self.outline, self.pad, self.pad, self.open)
        self.assertTrue(x["pads"].covers(self.bores[0]))
        self.assertEqual(x["events"][0]["xy_mm"], [-1.5, 2])

    def test_reject_wrong_diameter_side_position_or_noncopper(self):
        for kw in (dict(diameter_mm=0.5), dict(side="top"), dict(x_mm=1.8)):
            with self.assertRaises(ValueError):
                self.run_case("copper-capped", **kw)
        with self.assertRaises(ValueError):
            process.resolve(
                dict(via_finish="copper-capped"),
                self.drills,
                False,
                self.outline,
                sh.box(0, 0, 1, 1),
                self.pad,
                self.open,
            )
        with self.assertRaises(ValueError):
            process.resolve(
                dict(via_finish="copper-capped"),
                [],
                False,
                self.outline,
                self.pad,
                self.pad,
                self.open,
            )
        self.drills.append(self.a)
        with self.assertRaises(ValueError):
            self.run_case("copper-capped")

    def test_do_not_cap_a_conflicting_drill(self):
        with self.assertRaisesRegex(ValueError, "重叠"):
            process.resolve(
                dict(via_finish="copper-capped"),
                self.drills,
                False,
                self.outline,
                self.pad,
                self.pad,
                self.open,
                conflicts={self.a},
            )

    def test_unknown_fields_and_ambiguous_booleans(self):
        for cfg in (
            {"through_holes": "no"},
            {"through_holes": 1},
            {"vias": [{}]},
            {"mode": "plugged"},
            {"via_finish": "filled"},
            {"wettable_flanks": "U4"},
            {"wettable_flanks": ["U1", "u1"]},
        ):
            with self.assertRaises(ValueError):
                process.validate(cfg)
