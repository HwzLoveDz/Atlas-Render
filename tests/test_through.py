"""A through-hole pad is not by itself evidence of an inserted metal pin."""

import unittest

import numpy as np
import shapely as sh
from shapely.affinity import scale

from atlas_render.step_studio.through import build, section
from atlas_render.step_studio.step_finish import matte


def pin(ref, x=0.065, y=0.02, color=0.75, height=1.4, round_pin=False):
    if round_pin:
        poly = sh.Point(x, y).buffer(0.24, quad_segs=16)
    else:
        poly = sh.box(x - 0.14, y - 0.24, x + 0.14, y + 0.24)
    path = np.asarray(poly.exterior.coords)[:-1]
    n = len(path)
    vs = np.vstack([np.c_[path, np.full(n, z)] for z in [height, -0.64]])
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.extend([[i, j, i + n], [i + n, j, j + n]])
    return (
        dict(
            key=ref,
            names=["Assembly", ref + "~TH"],
            rgb=[color] * 3,
            lo=vs.min(0).tolist(),
            hi=vs.max(0).tolist(),
        ),
        {ref + "v": vs, ref + "f": np.array(faces)},
        poly,
    )


def board_case(*pins, pads=None, holes=None):
    if pads is None:
        pads = sh.Point(0, 0).buffer(0.93) - sh.Point(0, 0).buffer(0.47)
    arr = {k: v for _, a, _ in pins for k, v in a.items()}
    return build(
        [p for p, a, g in pins],
        arr,
        matte,
        [(0, 0, 0.94)] if holes is None else holes,
        pads,
        {p["key"] for p, a, g in pins},
        1.2,
        False,
    )


class ThroughTests(unittest.TestCase):
    def test_inset_mouth_matches_offset_rectangle_and_round_pin(self):
        for rounded in (False, True):
            p = pin("SW7", round_pin=rounded)
            meshes, r = board_case(p)
            self.assertEqual(r["joints_by_ref"], {"SW7": 1})
            self.assertEqual(len(meshes), 1)
            _, v, f = meshes[0]
            v = np.asarray(v)
            high = v[v[:, 2] >= max(v[:, 2]) - 1e-6]
            lip = sh.Polygon(high[:, :2])
            terminal = scale(p[2], xfact=-1, origin=(0, 0))
            self.assertTrue(lip.is_valid and terminal.covers(lip))
            self.assertGreater(lip.area, 0.83 * terminal.area)
            self.assertLess(np.linalg.norm(v[:, :2], axis=1).max(), 0.93)
            self.assertGreater(max(v[:, 2]), 0.13)
            tri = v[np.asarray(f)]
            self.assertTrue((np.linalg.det(tri[:, 1:, :2] - tri[:, :1, :2]) > 0).all())
            visible = sh.union_all(sh.polygons(tri[:, :, :2]))
            self.assertLess((sh.Point(0, 0).buffer(0.86) - terminal).difference(visible).area, 1e-6)

    def test_veto_unplated_oversize_offset_peg_and_duplicate(self):
        for args in (
            [],
            [pin("SW7", color=0.05)],
            [pin("SW7", height=0.05)],
            [pin("SW7", x=0.30)],
            [pin("SW7"), pin("J3")],
        ):
            meshes, r = board_case(*args)
            self.assertEqual(meshes, [])
            self.assertTrue(r["holes"][0]["reason"])
        self.assertEqual(board_case(pin("SW7"), holes=[])[0], [])
        self.assertEqual(board_case(pin("SW7"), pads=sh.box(-0.5, -0.5, 0.5, 0.5))[0], [])

    def test_disabled_preview_keeps_pin_identity_without_hiding_unrelated_gaps(self):
        from atlas_render.step_studio.reflow import finish

        p, arrays, _ = pin("SW7")
        pads = sh.Point(0, 0).buffer(0.93) - sh.Point(0, 0).buffer(0.47)
        through = []
        _, _, _, r = finish(
            pads,
            sh.Polygon(),
            dict(refs={"SW7": {}, "U8": {}}, pth=[[0, 0, 0.94]]),
            dict(parts=[p], assembly={"thickness_mm": 1.2}),
            arrays,
            dict(bom={}, process={"through_holes": False}),
            matte,
            through_joints=through,
        )
        self.assertFalse(through)
        self.assertEqual(r["through"]["holes"][0]["state"], "disabled")
        self.assertEqual(r["through"]["holes"][0]["refs"], ["SW7"])
        self.assertEqual(r["missing"], ["U8"])
        self.assertFalse(any("SW7" in warning for warning in r["warnings"]))

    def test_penetration_alone_is_not_metal(self):
        self.assertFalse(board_case(pin("J2", color=0))[0])
        self.assertFalse(board_case(pin("J2", color=1))[0])

    def test_separate_stubs_at_the_same_position_do_not_form_a_pin(self):
        p, arrays, outline = pin("J8")
        v = arrays["J8v"]
        f = arrays["J8f"]
        above = v.copy()
        above[:4, 2] = 0.12
        below = v.copy()
        below[4:, 2] = 0.9
        arrays["J8v"] = np.vstack([above, below])
        arrays["J8f"] = np.vstack([f, f + len(v)])
        out, r = board_case((p, arrays, outline))
        self.assertFalse(out)
        self.assertEqual(r["holes"][0]["reason"], "incompatible-section")

    def test_open_section_is_rejected(self):
        _, arr, _ = pin("SW9")
        v = arr["SW9v"]
        self.assertEqual(section(v[arr["SW9f"][1:]], 0), [])
