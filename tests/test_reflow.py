"""Small non-fixture cases for native STEP wetting, omissions and marking rules."""

from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
import tempfile
import unittest

import numpy as np
import shapely as sh
from shapely.affinity import rotate, scale, translate

from atlas_render.step_studio.reflow import feet, finish, meniscus, rise
from atlas_render.step_studio.step_finish import matte, top_faces
from atlas_render.step_studio.tabular import print_data
from atlas_render.step_studio.layers import drill, via_relief, substrate, film_mesh
from atlas_render.step_studio import packages


def shoe(ref, x, y=0, width=0.08, height=0.24, gap=0.02):
    v = np.array(
        [
            [x + dx * width / 2, y + dy * height / 2, -gap]
            for dx, dy in ((1, 1), (-1, 1), (-1, -1), (1, -1))
        ]
    )
    p = dict(
        key=ref,
        names=["Assembly", ref + "~case"],
        lo=v.min(0).tolist(),
        hi=v.max(0).tolist(),
        rgb=[0.78] * 3,
    )
    return p, {ref + "v": v, ref + "f": np.array([[0, 1, 2], [0, 2, 3]])}


def build(*items, paste=None, hidden=(), meta=None, table=None):
    if paste is None:
        paste = sh.box(-0.15, -0.18, 0.15, 0.18)
    desc = dict(parts=[p for p, _ in items], unpopulated=[p for p, _ in hidden])
    arrays = {k: v for _, a in (*items, *hidden) for k, v in a.items()}
    refs = [p["key"] for p in desc["parts"]]
    info = dict(
        refs={ref: {"package": "0201"} for ref in refs},
        bounds={ref: [[-1, -1, -0.30], [1, 1, 0]] for ref in refs},
    )
    info.update(meta or {})
    return finish(paste.buffer(0.05), paste, info, desc, arrays, table or {"bom": {}}, matte)


class Reflow(unittest.TestCase):
    def test_holes_keep_plated_and_unplated_roles_distinct(self):
        archive = BytesIO()
        with ZipFile(archive, "w") as z:
            for x, name in enumerate(
                ("DRILL_VIA", "drill_pth_through", "drill_npth_through", "other")
            ):
                z.writestr("via-folder/" + name + ".drl", f"METRIC\nT01C0.3\nT01\nX{x}.0Y1.0\n")
        with ZipFile(archive) as z:
            holes, vias, pth, _ = drill(z)
        self.assertEqual(len(sh.get_parts(holes)), 4)
        self.assertEqual(vias, [(0, 1, 0.3)])
        self.assertEqual(pth, [(1, 1, 0.3)])

    def test_no_tool_leak_across_drill_files(self):
        archive = BytesIO()
        with ZipFile(archive, "w") as z:
            z.writestr("Drill_Via.drl", "METRIC\nT01C0.2\nT01\nX1.0Y1.0\n")
            z.writestr("Drill_PTH.drl", "METRIC\nX2.0Y1.0\n")
        with ZipFile(archive) as z, self.assertRaisesRegex(ValueError, "刀具"):
            drill(z)

    def test_rotated_and_notched_lands_bound_all_triangles(self):
        rng = np.random.default_rng(121)
        for i in range(160):
            with self.subTest(case=i):
                width, height = rng.uniform(0.16, 1.50, 2)
                base = sh.box(-width * 0.5, -height * 0.5, width * 0.5, height * 0.5)
                land = rotate(base.buffer(-0.04).buffer(0.039), i * 33.9, origin=(0, 0))
                if i % 3 == 0:
                    land = land.difference(sh.Point(0, 0.1).buffer(0.06))
                if i % 3 == 1:
                    land = land.difference(sh.box(-width, -0.01, -width * 0.36, 0.06))
                foot = rotate(
                    sh.box(-width * 0.28, -height * 0.38, width * 0.38, height * 0.34),
                    i * 33.9 + rng.uniform(-3, 3),
                    origin=(0, 0),
                )
                v, f = meniscus(land, foot, 0.07, 0.123, chip=(i % 2 == 0))
                v = np.array(v)
                self.assertTrue(np.isfinite(v).all())
                t = np.array(
                    [[face[0], face[j], face[j + 1]] for face in f for j in range(1, len(face) - 1)]
                )
                xy = v[t, :2]
                xy = xy[np.abs(np.linalg.det(xy[:, 1:] - xy[:, :1])) > 1e-11]
                outside = sh.difference(
                    sh.polygons(xy), scale(land, xfact=-1, origin=(0, 0)).buffer(0.00001)
                )
                self.assertLess(float(sh.area(outside).sum()), 1e-6)

    def test_top_dnp_mirrors_once_and_needs_the_same_axis(self):
        from atlas_render.step_studio.reflow import passive_dnp

        spec = {"bom": {"R2": {"package": "0402"}}, "cpl": {"R2": {"x_mm": 3, "y_mm": 1, "deg": 45}}}
        pads = [sh.Point(-3 + delta, 1 - delta).buffer(0.2) for delta in (-0.32, 0.32)]
        args = ({"dnp": ["R2"]}, spec)
        self.assertEqual(len(list(passive_dnp(*args, True, {}, {}, pads))), 1)
        self.assertEqual(list(passive_dnp(*args, False, {}, {}, pads)), [])
        self.assertEqual(list(passive_dnp(*args, True, {}, {1: "occupied"}, pads)), [])

    def test_small_and_raised(self):
        foot, raw = shoe("C100", 0)
        self.assertEqual(matte(foot), "nickel")
        (region,) = feet(raw["C100v"][raw["C100f"]])
        self.assertLess(region.area, 0.022)
        _, joints, _, report = build((foot, raw))
        self.assertEqual(report["joints_by_ref"], {"C100": 1})
        self.assertGreater(np.ptp(np.array(joints[0][1])[:, 2]), 0.08)
        self.assertLess(rise("C100", 0.3, 0.08, "0201", 0.12), rise("C9", 2.5, 0.4, "1210", 1.25))

    def test_no_contact_no_joint(self):
        visual, joints, lifts, report = build(shoe("R66", 0, gap=0.15))
        self.assertTrue(visual.area > 0)
        self.assertEqual((joints, lifts, report["missing"]), ([], {}, ["R66"]))
        self.assertEqual(report["unmatched_windows"], 1)

    def test_real_foot_excludes_dnp_and_keeps_its_neighbour(self):
        stencil = sh.union_all([sh.box(x - 0.12, -0.16, x + 0.12, 0.16) for x in (0, 0.34)])
        original = stencil.wkb
        visual, joints, _, report = build(shoe("C12", 0.34), hidden=[shoe("R123", 0)], paste=stencil)
        self.assertEqual(stencil.wkb, original)
        self.assertTrue(visual.contains(sh.Point(0.34, 0)))
        self.assertTrue(visual.disjoint(sh.Point(0, 0)))
        self.assertEqual(report["bare_dnp"], {"R123": 1})
        self.assertEqual([j[0] for j in joints], ["C12"])

    def test_collision_preserves_flat_film(self):
        visual, joints, _, report = build(shoe("C4", 0), hidden=[shoe("R1", 0)])
        self.assertTrue(visual.contains(sh.Point(0, 0)))
        self.assertFalse(report["bare_dnp"] or joints)
        self.assertTrue(report["warnings"])

    def test_dnp_missing_model_needs_two_confirmed_pads(self):
        props = {"dnp": ["C18"]}
        table = {
            "bom": {"C18": {"package": "0402"}},
            "cpl": {"C18": {"x_mm": 0, "y_mm": 0, "deg": 90}},
        }
        a, b = [sh.box(-0.24, y - 0.24, 0.24, y + 0.24) for y in (-0.45, 0.45)]
        f, _, _, report = build(paste=a.union(b), meta=props, table=table)
        self.assertTrue(f.is_empty)
        self.assertEqual(report["bare_dnp"], {"C18": 2})
        f, _, _, report = build(paste=a, meta=props, table=table)
        self.assertGreater(f.area, 0)
        self.assertFalse(report["bare_dnp"])
        self.assertTrue(report["warnings"])

    def test_drill_stays_open_and_projection_mirrored(self):
        land = sh.box(2.3, -0.45, 3.7, 0.45).difference(sh.Point(3.2, 0).buffer(0.12))
        v, f = meniscus(land, sh.box(2.7, -0.18, 3.3, 0.18), 0.06, 0.2)
        verts = np.array(v)
        self.assertTrue(np.isfinite(verts).all())
        self.assertLess(verts[:, 0].max(), 0)
        tri = sh.polygons(verts[np.array(f), :2])
        self.assertFalse(sh.intersects(tri, sh.Point(-3.2, 0).buffer(0.118)).any())
        self.assertLessEqual(verts[:, 2].max(), 0.261)

    def test_split_openings(self):
        stencil = sh.union_all([sh.box(x - 0.25, -0.24, x + 0.25, 0.24) for x in (-0.285, 0.285)])
        _, joints, _, report = build(shoe("C51", 0, width=1.0, height=0.4), paste=stencil)
        self.assertEqual(report["joint_count"], 2)
        left, right = sorted(
            [(min(v[0] for v in verts), max(v[0] for v in verts)) for _, verts, _ in joints]
        )
        self.assertLess(left[1], right[0])

    def test_labels_use_measured_top(self):
        p, raw = shoe("Y77", 3.9, y=2.5, width=1.1, height=0.84, gap=0.42)
        p["rgb"] = [0.78, 0.78, 0.78]
        self.assertEqual(matte(p), "brushed")
        spec = top_faces([p], raw, {"Y77"})["Y77"]
        np.testing.assert_allclose(spec["xy"], [-3.9, 2.5])
        np.testing.assert_allclose(spec["wh"], [1.1, 0.84])
        self.assertAlmostEqual(spec["z"], 0.42)
        self.assertEqual(top_faces([p], raw, set()), {})

    def test_marks_backward_compatible_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "print.json"

            def check(d):
                f.write_text(json.dumps(d), encoding="utf8")
                return print_data(f)

            self.assertEqual(check({"marks": {"U5": "REF"}}), ({"U5": "REF"}, {}))
            check({"marks": {}, "warm_contacts": ["J5"]})
            self.assertEqual(print_data(f, include_contacts=True), ({}, {}, ["J5"]))
            styles = {"U5": {"index": "NW", "size": 0.4, "angle": -45, "bar": True}}
            self.assertEqual(check({"marks": {"U5": "X\nY"}, "style": styles})[1], styles)
            for d in (
                {"marks": {}, "warm_contacts": ["J1", "j1"]},
                {"marks": {}, "warm_contacts": "J6"},
                {"marks": {"D1": "D"}, "style": {"D1": {"aspect": True}}},
                {"marks": {"D1": "D"}, "style": {"D1": {"aspect": 1.3}}},
                {"marks": {"D1": "D"}, "style": {"D1": {"aspect": float("nan")}}},
                {"marks": {}, "ceramic_tones": {"C1": True}},
                {"marks": {}, "ceramic_tones": {"C2": 1, "c2": 3}},
                {"marks": {}, "chip_sizes_mm": {"A": [0.3, 0.5]}},
                {"marks": {}, "chip_sizes_mm": {"A": [0.3, float("nan"), 1.0]}},
                {"marks": {"U5": "A\nB\nC"}},
                {"marks": {"U5": "A", "u5": "B"}},
                {"marks": {"U5": "A"}, "style": {"U6": {"angle": 0}}},
                {"marks": {"U5": "A"}, "style": {"U5": {"angle": float("nan")}}},
                {"marks": {"U5": "A"}, "style": {"U5": {"size": -1}}},
                {"marks": {"U5": "A"}, "style": {"U5": {"index": "invalid"}}},
            ):
                with self.subTest(d=d), self.assertRaises(ValueError):
                    check(d)

    def test_rotated_pair_and_unequal_datum(self):
        center = np.array([-5.43, 3.21])
        positions = np.array(
            [[x, y, z] for x in (-0.5, -0.3, 0.3, 0.5) for y in (-0.25, 0.25) for z in (0.0, 0.5)]
        )
        roles = {"nickel": ["m"], "ceramic": ["body"]}
        spec = {"package": "C0402", "mpn": "TEST", "deg": -37, "xy": center * [-1, 1]}
        rot = packages.axes(37)
        native = positions.copy()
        native[:, :2] = native[:, :2] @ rot.T + center
        data = {"mv": native * [-1, 1, -1]}

        def land(x, w, h):
            shape = rotate(sh.box(x - w / 2, -h / 2, x + w / 2, h / 2), 37, origin=(0, 0))
            return scale(translate(shape, *center), xfact=-1, origin=(0, 0))

        legs = []
        for j, sign in enumerate((-1, 1)):
            wet = land(sign * 0.45, 0.46, 0.57)
            legs.append((j, wet.buffer(0.016), land(sign * 0.4, 0.2, 0.48), wet))

        def build_case(options=spec, rows=legs, table=None):
            return packages.chip("C72", options, roles, data, rows, table or {})

        p, bodies, fillets = build_case()
        self.assertEqual((p["case"], p["family"], p["contoured_toes"]), ("0402", "mlcc", 2))
        self.assertFalse(p["calibrated"])
        self.assertEqual(len(bodies), 3)
        for idx, (_, v, _) in fillets.items():
            coords = np.array(v)[:, :2] * [-1, 1]
            self.assertTrue(legs[idx][1].buffer(0.00001).covers(sh.MultiPoint(coords)))
        self.assertIsNone(build_case(dict(spec, deg=53)))
        self.assertIsNone(build_case(dict(spec, xy=[5, 3])))
        self.assertIsNone(build_case(rows=legs[1:]))
        self.assertIsNone(build_case(rows=legs[:1] * 2))
        self.assertIsNone(build_case(dict(spec, package="0805")))
        calibrated = build_case(table={"chip_sizes_mm": {"TEST": [0.5, 0.4, 0.20]}})[0]
        self.assertEqual(calibrated["dimensions_mm"], [1.0, 0.5, 0.4, 0.20])
        self.assertTrue(calibrated["calibrated"])
        with self.assertRaisesRegex(ValueError, "C72"):
            build_case(table={"chip_sizes_mm": {"TEST": [0.9, 0.3, 0.25]}})
        np.testing.assert_allclose(data["mv"], native * [-1, 1, -1])

    def test_facet_cut_retains_height_and_winding(self):
        v = np.array([[0, 0, 0.2], [1, 0, 0.4], [1, 1, 0.5], [0, 1, 0.3]])
        faces = np.array([[0, 1, 2], [0, 2, 3]])
        area = sh.box(0, 0, 1, 1) - sh.Point(0.37, 0.4).buffer(0.1)
        for sign in (-1, 1):
            new, idx = packages.trim_mesh(v, faces[:, ::sign], area)
            xy = new[idx, :2]
            self.assertTrue(np.all(sign * np.linalg.det(xy[:, 1:] - xy[:, :1]) > 0))
            self.assertLess(sh.union_all(sh.polygons(xy)).symmetric_difference(area).area, 1e-6)
            np.testing.assert_allclose(new[:, 2], 0.2 + 0.2 * new[:, 0] + 0.1 * new[:, 1], atol=2e-7)

    def test_partial_mask_clips_only_its_open_sector(self):
        out = {}
        # Three equivalent drills. The open right half of the middle via
        # must not erase its closed left half or acquire a new mask cap.
        counts = via_relief(
            out, [(x, 0, 0.4) for x in (1, 2, 3)], sh.box(2, -1, 4, 1), sh.box(0, -1, 4, 1)
        )
        self.assertEqual(counts, {"covered": 1, "partial": 1, "open": 1})
        points = out["tentv"][out["tentf"], :2].astype(float)
        self.assertTrue(np.all(np.linalg.det(points[:, 1:] - points[:, :1]) > 0))
        footprint = sh.union_all(sh.polygons(points))
        for x in (1.0, 1.9):
            self.assertTrue(footprint.covers(sh.Point(-x, 0)))
        self.assertGreaterEqual(footprint.bounds[0], -2.000001)
        self.assertTrue(footprint.disjoint(sh.Point(-3, 0)))
        empty = {}
        self.assertEqual(via_relief(empty, [], sh.Polygon(), sh.box(0, 0, 2, 2))["covered"], 0)
        self.assertFalse(empty)

    def test_board_wall_rejects_disagreement_or_bevelled_step(self):
        blank = sh.box(-3, -2, 3, 2)
        vias = [(1, 1, 0.3)]
        hole = sh.Point(1, 1).buffer(0.15)
        desc = {"parts": [{"names": ["test", "Board~1"], "key": "a"}]}
        data = {"av": np.array([[0.0, 0.0, z] for z in (0.0, 1.2)])}
        out = {}

        def run(body=blank):
            return substrate(out, desc, data, body, blank, hole, vias)

        self.assertEqual(run()["through_cutouts"], 1)
        bore = sh.Point(-1, 1).buffer(0.14)
        self.assertFalse(
            sh.intersects(
                sh.convex_hull(sh.multipoints(out["substratev"][out["substratef"], :2])), bore
            ).any()
        )
        self.assertIsNone(run(blank - sh.box(1.2, -1, 1.5, 1)))
        self.assertIsNone(run(sh.box(-3, -2, 3.3, 2)))
        data["av"] = np.vstack([data["av"], [1.0, 1.0, 0.6]])
        self.assertIsNone(run())

    def test_foil_volume_and_dry_drill(self):
        region = sh.box(1.0, -1.0, 2.0, 1.0) - sh.Point(1.55, 0.35).buffer(0.15)
        for kind, z in (("gold", 0.021), ("paste", 0.0425), ("copper", 0.011), ("silk", 0.034)):
            v, f = film_mesh(kind, region, z, True)
            unique, count = np.unique(
                np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1),
                axis=0,
                return_counts=True,
            )
            self.assertTrue(len(unique) > 0 and np.all(count == 2), kind)
            xy = sh.convex_hull(sh.multipoints(v[f, :2]))
            self.assertFalse(sh.intersects(xy, sh.Point(-1.55, 0.35).buffer(0.14)).any())
            self.assertAlmostEqual(float(v[:, 0].max()), -1.0)
            if kind == "paste":
                self.assertAlmostEqual(float(v[:, 2].min()), 0.0115, places=6)
                self.assertGreater(float(v[:, 2].max()), z)
            else:
                self.assertAlmostEqual(float(v[:, 2].max()), z)
            flat, idx = film_mesh(kind, region, z, False)
            self.assertTrue(len(idx) > 0 and np.allclose(flat[:, 2], z))
            tri = flat[idx, :2]
            self.assertTrue(np.all(np.linalg.det(tri[:, 1:] - tri[:, :1]) > 0))
        self.assertEqual(film_mesh("silk", sh.Polygon(), 0.034, True)[1].shape, (0, 3))

    def test_qfn_index_needs_a_clear_flat_cover(self):
        spec = {"package": "QFN16"}
        role = {"epoxy": ["q"]}
        style = {"index": "NE"}
        points = np.array(
            [
                [-1, -1, -1],
                [1, -1, -1],
                [1, 1, -1],
                [-1, 1, -1],
                [-1, -1, -0.15],
                [1, -1, -0.15],
                [1, 1, -0.15],
                [-1, 1, -0.15],
            ]
        )
        faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]])
        data = {"qv": points, "qf": faces}
        self.assertIsNone(packages.qfn("U31", spec, role, data, {}))
        p, mesh, _ = packages.qfn("U31", spec, role, data, style)
        self.assertEqual(p["mould_index"], "NE")
        self.assertEqual([v[1] for v in mesh], ["epoxy", "dot"])
        # A sloped internal face rises through the recess.
        data["qv"] = np.vstack(
            [points, [[-0.65, 0.55, -0.98], [-0.85, 0.96, -0.97], [-0.85, 0.55, -0.8]]]
        )
        data["qf"] = np.vstack([faces, [8, 9, 10]])
        self.assertIsNone(packages.qfn("U31", spec, role, data, style))

    def test_optical_profile_requires_envelope_package_and_part(self):
        self.assertEqual(
            packages.chip_look("0402WGF0000TCE", "0402", False, [0.50, 0.50]), (0.50, 0.35, 0.183)
        )
        self.assertIsNone(packages.chip_look("0402WGF0000TCE", "0402", False, [0.50, 0.41]))
        self.assertIsNone(packages.chip_look("0402WGF0000TCE", "0402", True, [0.50, 0.50]))
        self.assertIsNone(packages.chip_look("0402WGF0000TCE", "0603", False, [0.50, 0.50]))
        self.assertIsNone(packages.chip_look("0402WGF0000TCE-X", "0402", False, [0.50, 0.50]))
        self.assertEqual(
            packages.chip_look("GRM31CR61E476ME44L", "1206", True, [1.60, 1.30]), (1.60, 1.60, 0.51)
        )
        self.assertEqual(
            packages.chip_look("cl21a226maqnnne", "0805", True, [1.3, 1.3]), (1.25, 1.25, 0.48)
        )

    def test_reference_renumber_does_not_recolour_an_mlcc(self):
        p, _ = shoe("C1", 0)
        p["rgb"] = [0.68, 0.43, 0.25]
        self.assertEqual(matte(p), "ceramic2")
        p["names"][1] = "C33~case"
        self.assertEqual(matte(p), "ceramic2")
