"""Small independent metrology cases. Millimetres, no project coordinates."""

import unittest
import numpy as np
import shapely as sh

from atlas_render.step_studio import reflow, step_finish


def box(x, y, width, depth):
    return sh.box(x - width / 2, y - depth / 2, x + width / 2, y + depth / 2)


def group(key, ref, shoes, color=0.78):
    """A single STEP colour group with multiple detached terminals."""
    vs, fs = [], []
    for x, y, d, w, gap in shoes:
        n = len(vs)
        for z in (-gap, -gap - 0.18):
            vs.extend(
                [[x + i * d / 2, y + j * w / 2, z] for i, j in [(1, 1), (-1, 1), (-1, -1), (1, -1)]]
            )
        fs.extend(
            [[n, n + 1, n + 2], [n, n + 2, n + 3], [n + 4, n + 6, n + 5], [n + 4, n + 7, n + 6]]
        )
        for j in range(4):
            a, b = n + j, n + (j + 1) % 4
            fs.extend([[a, a + 4, b + 4], [a, b + 4, b]])
    v = np.asarray(vs, dtype=float)
    return dict(
        key=key,
        names=["assembly", ref + "~body"],
        lo=v.min(0).tolist(),
        hi=v.max(0).tolist(),
        rgb=[color] * 3,
    ), {key + "v": v, key + "f": np.asarray(fs)}


def fixture(
    shoes,
    apertures,
    *,
    ref="SW1",
    package="SW-SMD",
    pads=None,
    top=False,
    process=None,
    seat=0,
    hand=False,
):
    part, arrays = group("s0", ref, shoes)
    part["seat_mm"] = seat
    info = dict(
        refs={ref: dict(package=package, xy=[0, 0], deg=0, offset=0)},
        bounds={ref: [[-3, -3, -1], [3, 3, 0.0]]},
    )
    paste = sh.union_all(apertures)
    if pads is None:
        pads = paste.buffer(0.04)
    return reflow.finish(
        pads,
        paste,
        info,
        dict(parts=[part], top=top),
        arrays,
        dict(bom={}, hand_fitted=[ref] if hand else [], process=process or {}),
        step_finish.matte,
        bodies=[],
    )


def projected(shape):
    _, vs, faces = shape
    v = np.array(vs)[:, :2] * [-1, 1]
    return sh.union_all([sh.Polygon(v[f]).buffer(0) for f in faces if len(f) >= 3])


class JointTests(unittest.TestCase):
    pins = [(x, -1, 0.30, 0.30, 0.020) for x in (-1, 1)]
    clips = [(x, 1, 0.30, 0.30, 0.065) for x in (-1, 1)]
    windows = [box(x, y, 0.64, 0.64) for x in (-1, 1) for y in (-1, 1)]

    def test_independent_levels_in_one_colour_group(self):
        _, joints, lifts, r = fixture(self.pins + self.clips, self.windows)
        self.assertEqual(len(joints), 4)
        self.assertFalse(r["warnings"])
        self.assertEqual(
            sorted(w["contact_z_mm"] for w in r["windows"]),
            sorted(round(s[-1] + lifts["SW1"], 5) for s in self.pins + self.clips),
        )
        self.assertTrue(all(w["state"] == "joint" for w in r["windows"]))

    def test_l_shape_and_notched_land_no_bridges(self):
        clips = [(x - 0.21, 1, 0.08, 0.50, 0.02) for x in (-1, 1)]
        clips += [(x + 0.04, 0.79, 0.42, 0.08, 0.02) for x in (-1, 1)]
        pads = sh.union_all(self.windows).buffer(0.04).difference(box(1.18, 1.21, 0.36, 0.29))
        _, joints, _, r = fixture(self.pins + clips, self.windows, pads=pads)
        self.assertEqual(r["flat_only"], 0)
        self.assertEqual(len(joints), 4)
        self.assertEqual(sum(w["profile"] == "contour" for w in r["windows"]), 2)
        for j in joints:
            self.assertLess(projected(j).difference(pads).area, 1e-7)
            self.assertTrue(np.isfinite(np.asarray(j[1])).all())
            if all(len(tri) == 3 for tri in j[2]):
                vs = np.array(j[1])
                self.assertLess(vs[:, 2].min(), 0.034)
                edges = np.vstack([np.asarray(j[2])[:, [i, (i + 1) % 3]] for i in range(3)])
                _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
                self.assertEqual(set(counts), {2})

    def test_absent_stencil_and_unknown_window_are_distinct(self):
        _, joints, _, r = fixture(
            self.pins + self.clips,
            self.windows[:-1] + [box(3, 3, 0.3, 0.3)],
            pads=sh.union_all(self.windows + [box(3, 3, 0.3, 0.3)]),
            top=True,
        )
        self.assertEqual(len(joints), 3)
        self.assertEqual(r["unmatched_windows"], 1)
        self.assertEqual(r["missing"], [])
        self.assertEqual(r["partial"], ["SW1"])
        self.assertEqual(r["dry_contacts"][0]["xy_mm"], [-1.0, 1.0])
        self.assertEqual(r["dry_contacts"][0]["reason"], "no-stencil")
        self.assertEqual([w["xy_mm"] for w in r["windows"] if w["state"] == "unknown"], [[-3, 3]])

    def test_coplanar_detail_inside_etched_thermal_pad(self):
        from atlas_render.step_studio.wetting import single_foot

        outer = box(0, 0, 3.2, 3.2)
        foot = outer.difference(box(0.1, 0, 0.5, 0.4))
        mark = box(0.1, 0, 0.06, 0.15)
        owners = [("U8", mark), ("U8", foot)]
        z = {("U8", foot): 0.015, ("U8", mark): 0.015}
        self.assertEqual(single_foot(owners, box(0, 0, 1.5, 1.5), z), foot)
        z["U8", mark] = 0.058
        self.assertIsNone(single_foot(owners, box(0, 0, 1.5, 1.5), z))
        cover = outer.difference(box(0.1, 0, 0.8, 0.8))
        peg = box(0.1, 0, 0.6, 0.6)
        self.assertIsNone(single_foot([("U8", cover), ("U8", peg)], outer, {}))

    def test_one_opening_across_separate_pins_is_not_a_single_valid_joint(self):
        _, joints, _, r = fixture(self.pins, [box(0, -1, 2.7, 0.44)])
        self.assertEqual(joints, [])
        self.assertEqual(r["windows"][0]["reason"], "multiple-feet")
        self.assertEqual(r["flat_only"], 1)

    def test_tiny_qfn_actual_intersection_at_height(self):
        for d, w, g in [
            (0.296, 0.25, 0.02),
            (0.294, 0.25, 0.02),
            (0.1, 0.09, 0.074),
            (0.16, 0.1, 0.070),
        ]:
            with self.subTest(d=d, w=w):
                _, joints, lifts, r = fixture(
                    [(2.3, 0, d, w, g)], [box(2.35, 0, 0.56, 0.32)], ref="U4", package="QFN-48"
                )
                self.assertEqual(len(joints), 1)
                v = np.asarray(joints[0][1]) * [-1, 1, 1]
                low = lifts["U4"] + g
                wet = v[v[:, 2] > low + 0.001, :2]
                self.assertTrue(sh.contains_xy(box(2.3, 0, d, w), *wet.T).any())
                self.assertEqual(r["windows"][0]["profile"], "bottom-termination")
                self.assertLess(max(v[:, 2]) - low, 0.050)
        _, joints, _, r = fixture(
            [(2.3, 0, 0.1, 0.09, 0.076)], [box(2.35, 0, 0.56, 0.32)], ref="U4", package="QFN-48"
        )
        self.assertFalse(joints)
        self.assertEqual(r["missing"], ["U4"])

    def test_qfn_offset_height_sweep(self):
        # Includes two near-square footprints, small lifted feet and
        # progressively offset stencil apertures at the same contact.
        for depth, width in (
            (0.1, 0.09),
            (0.16, 0.1),
            (0.24, 0.19),
            (0.294, 0.25),
            (0.296, 0.25),
            (0.37, 0.245),
            (0.4, 0.25),
            (0.56, 0.27),
        ):
            for gap in (0, 0.02, 0.047, 0.065, 0.074):
                for dx in (0, 0.06, 0.12, 0.20, 0.26):
                    with self.subTest(size=(depth, width), gap=gap, offset=dx):
                        _, joints, lifts, _ = fixture(
                            [(2.3, 0, depth, width, gap)],
                            [box(2.3 + dx, 0, 0.56, 0.32)],
                            ref="U4",
                            package="QFN-48",
                        )
                        self.assertEqual(len(joints), 1)
                        heights = np.asarray(joints[0][1]) * [-1, 1, 1]
                        wet = heights[heights[:, 2] > gap + lifts["U4"] + 0.0005, :2]
                        self.assertTrue(sh.contains_xy(box(2.3, 0, depth, width), *wet.T).any())
                        self.assertLess(heights[:, 2].min(), 0.039)
                        self.assertLess(heights[:, 2].max() - gap - lifts["U4"], 0.05)

    def test_measured_seat_and_explicit_wettable_flank(self):
        def model(flag):
            return fixture(
                [(1, 0, 0.34, 0.21, 0.102)],
                [box(1.06, 0, 0.52, 0.32)],
                ref="U4",
                package="VQFN",
                seat=0.10,
                process={"wettable_flanks": flag},
            )

        heights = []
        for flags in ([], ["U4"]):
            _, joints, lifts, r = model(flags)
            contact = 0.102 + lifts["U4"]
            self.assertAlmostEqual(r["windows"][0]["contact_z_mm"], contact, 5)
            heights.append(max(p[2] for p in joints[0][1]))
        self.assertGreater(heights[1], heights[0] + 0.025)

    def test_no_smearing_across_unrelated_barrel_or_lid(self):
        shoes = self.pins + [(1, 1, 0.3, 0.3, -0.08), (-1, 1, 0.3, 0.3, 0.151)]
        _, joints, _, r = fixture(shoes, self.windows)
        self.assertEqual(len(joints), 2)
        self.assertEqual(r["unmatched_windows"], 2)
