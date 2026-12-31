"""Physical coordinates, not board extents, drive the gallery inspection targets."""

import unittest
from io import BytesIO
from zipfile import ZipFile

from atlas_render.cli import parser
from atlas_render.gallery import inspection
from atlas_render.step_studio.layers import drill


class InspectionTests(unittest.TestCase):
    receipt = {
        "mode": "fine",
        "side": "top",
        "reflow": {
            "windows": [
                dict(id=3, refs=["Q3"], state="joint", profile="formed", xy_mm=[0.2, 0.4]),
                dict(id=4, refs=["Q4"], state="joint", profile="formed", xy_mm=[2.0, 0]),
            ],
            "dry_contacts": [dict(refs=["SW1"], state="dry", reason="no-stencil", xy_mm=[0.4, 0.2])],
            "through": {
                "holes": [
                    dict(refs=[], state="bare", reason="no-through-pin", xy_mm=[0.0, 0.0]),
                    dict(refs=["J1"], state="joint", reason="penetrating-pin", xy_mm=[0.0, 0.4]),
                ]
            },
        },
        "via_in_pad": [dict(xy_mm=[0.3, 0.5], finish="open")],
    }
    output = {
        "review_projection": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
    }

    def test_top_and_bottom_respect_projected_coordinates(self):
        for side, u in (("top", 0.6), ("bottom", 0.4)):
            rows = inspection(dict(self.receipt, side=side), self.output)
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]["why"], "no-stencil")
            self.assertEqual({r["kind"] for r in rows}, {"smt", "tht", "via"})
            self.assertEqual(next(r["uv"] for r in rows if r["refs"] == ["Q3"]), [u, 0.3])
            self.assertEqual(next(r["why"] for r in rows if r["kind"] == "via"), "open")

    def test_old_scenes_and_basic_have_no_guessed_locations(self):
        self.assertFalse(inspection(self.receipt, {}))
        self.assertFalse(inspection(dict(self.receipt, mode="basic"), self.output))

    def test_flag_defaults_are_opt_in(self):
        cmd = parser()
        args = cmd.parse_args(["step", "a.step"])
        self.assertFalse(args.infer_assembly)
        self.assertEqual(args.via_finish, "auto")
        for key in ("process", "probe"):
            self.assertIsNone(getattr(args, key))
        args = cmd.parse_args(
            ["step", "a.step", "--process", "m.json", "--infer-assembly", "--probe", "p.ipc"]
        )
        self.assertTrue(args.infer_assembly)
        self.assertEqual(args.process.name, "m.json")
        self.assertEqual(args.probe.name, "p.ipc")

    def test_plated_via_is_not_a_through_pin(self):
        data = BytesIO()
        fmt = "M48\nMETRIC,TZ\n;TYPE={}\nT01C0.300\n%\nT01\nX{}.0Y2.0\nM30\n"
        with ZipFile(data, "w") as z:
            z.writestr("Drill_Via_Through.DRL", fmt.format("PLATED", 1))
            z.writestr("Drill_PTH_Through.DRL", fmt.format("PLATED", 2))
            z.writestr("Drill_NPTH_Through.DRL", fmt.format("NON_PLATED", 1))
        conflicts = set()
        with ZipFile(data) as z:
            _, v, pth, _ = drill(z, conflicts=conflicts)
        self.assertEqual(v, [(1.0, 2.0, 0.3)])
        self.assertEqual(pth, [(2.0, 2.0, 0.3)])
        self.assertEqual(conflicts, set(v))
