"""The printable surface and orientation must come from the assembly, not a demo board."""

import math
import unittest
from unittest.mock import patch

import numpy as np
import shapely as sh
from shapely.affinity import rotate

from atlas_render.step_studio import appearance, catalog, finishes, mark_layout, step_finish


def component(ref, key, w=3, h=3, z=0.78, depth=0.75):
    return dict(
        names=["assy", ref + "~package"],
        key=key,
        rgb=[0.14] * 3,
        lo=[-w / 2, -h / 2, -z],
        hi=[w / 2, h / 2, depth - z],
    )


class Geometry(unittest.TestCase):
    def test_detached_stamp_preserves_leads_and_flush_pin_dot(self):
        face = dict(z=1, legend_fill=[[[0, 0], [1, 0], [0, 1]]])
        verts = np.array(
            [
                [0.1, 0.1, 1.01],
                [0.1, 0.2, 1.01],
                [0.2, 0.1, 1.01],
                [0.1, 0.1, 1],
                [0, 0, 0],
                [1, 0, 0],
                [1, 1, 0],
                [0.8, 0.8, 1],
                [0.7, 0.8, 1],
                [0.8, 0.7, 1],
            ]
        )
        faces = np.array([[0, 1, 2], [1, 2, 3], [4, 5, 6], [7, 8, 9]])
        self.assertEqual(finishes.stamp_vertices(verts, faces, face), [0, 1, 2, 3])
        # Any connection to the leads or a nearby dot vetoes the mask.
        for vertex in (4, 7):
            linked = np.vstack([faces, [1, 3, vertex]])
            self.assertFalse(finishes.stamp_vertices(verts, linked, face))
        self.assertFalse(finishes.stamp_vertices(verts, faces, {"z": 1}))
        verts[2, 2] = 1.1
        self.assertFalse(finishes.stamp_vertices(verts, faces, face))

    def test_small_raised_legend_is_not_a_print_surface(self):
        body = component("U27", "body")
        legend = component("U27", "legend", 1.43, 0.45, 0.79, 0.010)
        arrays = {}
        for part in (body, legend):
            x, y, z = part["lo"]
            arrays[part["key"] + "v"] = np.array(
                [[x, y, z], [-x, y, z], [-x, -y, z], [x, -y, z], [x, y, part["hi"][2]]]
            )
            arrays[part["key"] + "f"] = np.array([[0, 1, 2], [0, 2, 3]])
        for depth in (0.010, 0.024):
            arrays["legendv"][:4, 2] = -0.78 - depth
            legend["lo"][2] = -0.78 - depth
            for order in ([body, legend], [legend, body]):
                result = step_finish.top_faces(order, arrays, {"U27"}, {"U27"})
                self.assertEqual(result["U27"]["key"], "body")
                self.assertEqual(result["U27"]["wh"], [3, 3])

    def test_recess_can_cross_a_tessellation_seam(self):
        cap = sh.box(-1.5, -1.5, 1.5, 1.5)
        dot = sh.Point(-1, -1).buffer(0.14)
        # An isolated central island should not be mistaken for the full top surface.
        split = sh.box(-1.17, -1.17, -0.83, -0.83)
        pieces = [cap - split, split.buffer(-0.00045, join_style="mitre") - dot]
        tri = np.array(
            [
                list(t.exterior.coords)[:3]
                for p in pieces
                for t in sh.get_parts(sh.constrained_delaunay_triangles(p))
            ]
        )
        face = {}
        self.assertFalse(step_finish.legend_fill(tri, cap, face))
        np.testing.assert_allclose(face["recesses"], [[-1, -1]], atol=0.001)

    def test_square_filter_rejects_holes_round_dots_and_text_strokes(self):
        square = rotate(sh.box(1.1, 2.0, 1.5, 2.4), 38)
        circle = sh.Point(0, 0).buffer(0.24)
        line = sh.box(-1.3, 0.1, -0.3, 0.26)
        ring = sh.box(3, 3, 3.4, 3.4) - sh.Point(3.2, 3.2).buffer(0.04)
        result = mark_layout.square_centres(sh.union_all([circle, square, line, ring]))
        np.testing.assert_allclose(result, [[-1.3, 2.2]])

    def test_joint_rotation_and_disagreement(self):
        for theta in (-43.95, 0, 22, 44.99):
            a = math.radians(theta)

            def world(x, y):
                return [5 + x * math.cos(a) - y * math.sin(a), -3 + x * math.sin(a) + y * math.cos(a)]

            face = dict(angle=a, xy=[5, -3], wh=[3, 3])
            for x, y, corner, delta in [
                (-1, -1, "SW", 0),
                (-1, 1, "NW", -90),
                (1, -1, "SE", 90),
                (1, 1, "NE", 180),
            ]:
                face["recesses"] = [world(x, y)]
                square, opposite = world(2.13 * x, y), world(-2.13 * x, y)
                self.assertEqual(
                    mark_layout.orientation(face, [square]), (corner, round(theta + delta, 3))
                )
                for bad in ([], [opposite], [opposite, square], [square, square], [world(x, y)]):
                    self.assertIsNone(mark_layout.orientation(face, bad))
                face["recesses"].append(world(-x, -y))
                self.assertIsNone(mark_layout.orientation(face, [square]))


class Layout(unittest.TestCase):
    def test_case_size_and_pin_count_are_separate(self):
        block = mark_layout.BLOCKS["DRV8311HRRWR"]
        for label in ("WQFN-24_3x3", "QFN-24_L3.0-W3.0-P0.40-TL", "WQFN24(3×3)", "WQFN-24 (3x3)"):
            self.assertTrue(block.fits(label))
        for label in ("WQFN-240", "WQFN-24(4x4)", "QFN-24_L3.0-W5.0", "QFN24A"):
            self.assertFalse(block.fits(label))

    def simulate(
        self,
        *,
        setting="offline",
        row=None,
        face=None,
        flash=True,
        square=None,
        published=None,
        manual=None,
        part="TCAN3413DRBR",
        package="SON-8-EP(3x3)",
        ref="U82",
        mount=None,
    ):
        crystal = part == mark_layout.CRYSTAL
        rows = {ref: {"mpn": part, "package": package, "fit": "FIT", **(row or {})}}
        data = {
            "marks": {ref: "CUSTOM"} if manual else {},
            "print_style": {ref: manual} if manual else {},
        }
        model = [component(ref, "test", 7, 7)]
        with patch.object(catalog, "fetch", side_effect=AssertionError):
            plan = appearance.plan(model, rows, setting, data)
        if published:
            plan["catalog"][f"{catalog.KNOWN_SKUS[part]} {part}"] = {"device_marking": published}
        films = {
            "marks": data["marks"],
            "refs": {ref: {"xy": [-2, 1], "deg": -180, "offset": 0, **(mount or {})}},
            "legend_squares": [square or [-0.1, 2]] if flash else [],
        }
        measured = {
            "role": "brushed" if crystal else "epoxy",
            "xy": [2, 1],
            "wh": [1.88, 1.48] if crystal else [3, 3],
            "recesses": [[1, 2]],
            "coverage": 1,
            "angle": 0,
            **(face or {}),
        }
        mark_layout.refine(plan, rows, films, {ref: measured})
        return plan

    def test_chip_short_code_and_secondary_label_keep_distinct_sources(self):
        plan = self.simulate()
        self.assertEqual(plan["marks"], {"U82": "3413\nTI"})
        self.assertEqual(plan["styles"]["U82"]["angle"], -90)
        item = plan["items"]["U82"]
        self.assertEqual(item["basis"], "manufacturer")
        self.assertEqual(item["secondary_basis"], "product-photo")
        self.assertIn("C22445415", item["layout_reference"])
        self.assertEqual(item["omitted_fields"], ["year", "lot"])
        alt = self.simulate(part="DRV8311HRRWR", package="WQFN-24_3x3", ref="IC14")
        self.assertEqual(alt["marks"], {"IC14": "8311H\nTI"})

    def test_layout_does_not_promote_a_model_illustration(self):
        plan = self.simulate(
            part="STM32G473CEU6",
            package="UFQFPN-48(7x7)",
            face={"wh": [7, 7], "recesses": [[-1, 4]]},
            square=[-2.1, 4.5],
        )
        self.assertEqual(plan["marks"], {"U82": "STM32G473\nCEU6"})
        self.assertEqual(plan["items"]["U82"]["basis"], "model-illustration")
        self.assertIn("block_mm", plan["styles"]["U82"])
        self.assertEqual(plan["styles"]["U82"]["angle"], -90)

    def test_unverified_footprint_and_missing_geometry_retain_base_code_only(self):
        for options in [
            {"flash": False},
            {"published": "OTHER"},
            {"package": "SON-80"},
            {"face": {"role": "leadplate"}},
            {"face": {"wh": [1.4, 0.45]}},
            {"face": {"recesses": []}},
            {"face": {"coverage": 0.7}},
            {"mount": {"offset": 0.4}},
            {"mount": {"xy": [2, 1]}},
            {"row": {"lcsc": "C99999999"}},
        ]:
            plan = self.simulate(**options)
            self.assertEqual(plan["marks"], {"U82": "3413"})
            self.assertNotIn("angle", plan["styles"]["U82"])

    def test_explicit_marks_omissions_and_source(self):
        for row in ({"marking": "NONE"}, {"fit": "DNP"}, {"marking": "?"}):
            self.assertFalse(self.simulate(row=row)["marks"])
        self.assertFalse(self.simulate(setting="source")["marks"])
        self.assertEqual(self.simulate(row={"marking": "BOM"})["marks"], {"U82": "BOM"})
        for mode in ("source", "offline"):
            plan = self.simulate(setting=mode, manual={"angle": 19}, row={"marking": "NONE"})
            self.assertEqual(plan["marks"], {"U82": "CUSTOM"})
            self.assertEqual(plan["styles"], {"U82": {"angle": 19}})
            self.assertEqual(plan["items"]["U82"]["basis"], "parts-file")

    def test_crystal_requires_exact_part_and_a_matching_metal_lid(self):
        args = dict(part=mark_layout.CRYSTAL, ref="Y16", package="SMD2016-4P")
        good = self.simulate(**args, row={"value": "16.000 MHz"})
        self.assertEqual(good["marks"], {"Y16": "YXC\n16.000"})
        self.assertEqual(good["styles"]["Y16"]["angle"], 180)
        self.assertEqual(good["items"]["Y16"]["basis"], "product-photo")
        for change in [
            {"part": mark_layout.CRYSTAL.replace("16M", "24M")},
            {"row": {"lcsc": "C123456"}},
            {"row": {"value": "32MHz"}},
            {"row": {"marking": "NONE"}},
            {"face": {"role": "epoxy"}},
            {"face": {"wh": [2.6, 1.6]}},
            {"face": {"angle": 0.25}},
            {"package": "SMD2520-4P"},
        ]:
            self.assertFalse(self.simulate(**(args | change))["marks"])
