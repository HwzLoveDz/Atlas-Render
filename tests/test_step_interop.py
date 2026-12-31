"""Independent STEP grouping, side choice and layer names; no CAD network dependency."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np
from atlas_render.step_studio import assembly, capture, choose_side, tabular
from atlas_render.step_studio.camlib import grab, check_layers


class IndependentAssembly(unittest.TestCase):
    def setUp(self):
        self.parts = []
        self.arrays = {}

    def add(self, name, path, width, depth, base, h, instance=""):
        k = f"o{len(self.parts)}"
        v = np.asarray(
            [
                (x, y, z)
                for z in [base, base + h]
                for x, y in [(0, 0), (width, 0), (width, depth), (0, depth)]
            ],
            dtype=float,
        )
        self.arrays[k + "v"] = v
        self.arrays[k + "f"] = np.asarray([[0, 2, 1], [2, 0, 3], [4, 5, 6], [4, 6, 7]])
        names = ["root", name] if isinstance(name, str) else ["root", *name]
        instances = ["root", instance] if isinstance(instance, str) else ["root", *instance]
        self.parts.append(
            dict(
                key=k,
                names=names,
                instances=instances,
                branch=[1, *path],
                lo=v.min(0).tolist(),
                hi=v.max(0).tolist(),
            )
        )

    def normalize(self, **flags):
        return assembly.normalize_assembly(self.parts, self.arrays, **flags)

    def test_extract_real_occurrences_and_translate_z(self):
        self.add("board_PCB", [1], 45, 80, -0.8, 1.6)
        for k in (2, 3):
            self.add("R_0603_1608Metric", [k], 1.6, 0.8, 0.8, 0.6, f"R{k}")
        self.add(["breakout", "pcb"], [4, 1], 36, 27, 3, 1.6, ["U1", "body"])
        self.add(["breakout", "pins"], [4, 2], 35, 0.45, 0.6, 3, ["U1", "J1"])
        d = self.normalize(kicad=True)
        self.assertEqual(d["adapter"], "KiCad")
        self.assertEqual(d["z_origin_mm"], -0.8)
        self.assertEqual(d["ambiguous_refs"], [])
        self.assertEqual(
            [p["names"][1].split("~")[0] for p in self.parts], ["Board", "R2", "R3", "U1", "U1"]
        )
        self.assertEqual(self.arrays["o0v"].max(0).tolist(), [45, 80, 1.6])
        self.assertEqual(choose_side(self.parts, 1.6), "top")

    def test_board_identity_not_a_designator(self):
        self.assertIsNone(assembly.designator(["PCB2", "BGA144", "QFN32", "STM32", "MODULE1"], ()))
        self.add("PCB", [1], 30, 70, 0, 1.6)
        self.add("Capacitor", [2], 1, 1, -1, 1, "C2")
        self.add("Capacitor", [3], 1, 1, -1, 1, "c2")
        self.assertEqual(self.normalize()["ambiguous_refs"], ["C2"])
        self.assertEqual(choose_side(self.parts, 1.6), "bottom")

    def test_named_parent_precedes_step_child_instance(self):
        self.add(
            ["Board", "Open CASCADE STEP translator 7.5"],
            [1, 1],
            90,
            98,
            -0.41148,
            0.41148,
            ["2", "1"],
        )
        for k in (2, 3):
            self.add([f"U{k}", "Assembly", "PCB"], [k, 1, 1], 38, 28, 1, 2, ["24", "23", "NAUO1"])
            self.add([f"U{k}", "Assembly", "chip"], [k, 1, 2], 5, 4, 1, 2, ["24", "23", "R1"])
        details = self.normalize()
        self.assertEqual(details["board_rule"], "name+planes")
        self.assertEqual(details["ambiguous_refs"], [])
        self.assertIsNone(assembly.designator(["NAUO1", "part1"], ()))
        self.assertEqual(
            [p["names"][1].split("~")[0] for p in self.parts], ["Board", "U2", "U2", "U3", "U3"]
        )

    def test_no_guessing_from_old_model_names(self):
        self.add("COMPOUND", [1], 60, 35, 0, 1.6)
        for idx, name in enumerate(("ESP32", "TP4056", "RFM95"), 2):
            self.add(name, [idx], 4, 6, 1.6, 1, str(idx))
        d = self.normalize(kicad=True)
        self.assertEqual(d["unnamed_groups"], 3)
        self.assertTrue(all(x["names"][1].startswith("@part") for x in self.parts[1:]))

    def test_one_solid(self):
        self.add("PCB", [1], 25, 25, 0, 1.6)
        with self.assertRaisesRegex(ValueError, "独立板体"):
            self.normalize()

    def test_multiple_candidates(self):
        self.add("PCB", [1], 50, 60, 0, 1.6)
        self.add("board", [2], 50, 48, 3, 1.6)
        with self.assertRaisesRegex(ValueError, "多个"):
            self.normalize()

    def test_no_lid_instead_of_board(self):
        self.add("sheet", [1], 35, 60, 0, 1.6)
        self.add("solid", [2], 2, 10, 1.6, 1.6)
        with self.assertRaisesRegex(ValueError, "板体"):
            self.normalize()

    def test_board_without_horizontal_surfaces(self):
        self.add("PCB", [1], 50, 60, 0, 1.6)
        self.arrays["o0v"][:, 2] += self.arrays["o0v"][:, 1] / 2
        self.add("part", [2], 2, 10, 1.6, 1.6, "U1")
        with self.assertRaises(ValueError):
            self.normalize()

    def test_easyeda_identity(self):
        self.add("Board~x", [1], 28, 32, 0, 1.01)
        self.add("U1~WSON~opaque", [2], 2, 3, 1.01, 0.55)
        self.assertEqual(self.normalize()["adapter"], "EasyEDA")
        self.assertEqual(self.parts[1]["names"][1], "U1~WSON~opaque")

    def test_common_seating_offset_is_not_a_mesh_edit(self):
        for i, gap in enumerate((0.085, 0.084, 0.086, 0.085, 0.32), 1):
            self.add(f"R{i}~chip", [i], 1.6, 0.8, -0.6 - gap, 0.6)
        self.assertEqual(assembly.seating_plane(self.parts), 0.0)
        for part in self.parts:
            part["source_names"] = ["chip"]
        before = self.arrays["o1v"].copy()
        self.assertEqual(assembly.seating_plane(self.parts[:3]), 0.0)
        self.assertEqual(assembly.seating_plane(self.parts), 0.085)
        self.assertEqual(self.parts[1]["seat_mm"], 0.084)
        self.assertNotIn("seat_mm", self.parts[-1])
        np.testing.assert_array_equal(self.arrays["o1v"], before)
        self.assertEqual(assembly.seating_plane([self.parts[0]] * 6), 0.0)

    def test_perspective_limits(self):
        self.add("PCB", [1], 10, 10, 0, 1.6)
        self.add("tall header", [2], 2, 1, -14, 14)
        offset = capture.fit_distance(self.arrays, self.parts, np.array([-5, 5, 0]), np.eye(4), 82)
        self.assertAlmostEqual(offset, 14 + (5 * 4 / 3) * 82 / 18 * 1.065)


class FabricationFiles(unittest.TestCase):
    def test_layers_and_no_silent_duplicates(self):
        with ZipFile(io.BytesIO(), "w") as z:
            for tag in ("F_Cu", "F_Silkscreen", "F_Paste", "F_Mask", "Edge_Cuts"):
                z.writestr(f"gerber/Example-{tag}.gbr", "")
            z.writestr("Example-PTH.drl", "")
            z.writestr("Example-In1_Cu.gbr", "")
            side, m = check_layers(z, "auto")
            self.assertEqual(side, "top")
            self.assertEqual(m["GTL"], "gerber/Example-F_Cu.gbr")
            self.assertEqual(m["GKO"], "gerber/Example-Edge_Cuts.gbr")
            with self.assertRaisesRegex(ValueError, "GBL"):
                check_layers(z, "bottom")
            z.writestr("wrong.GTL", "")
            with self.assertRaisesRegex(ValueError, "GTL"):
                check_layers(z, "top")

    def test_shared_edges_do_not_split_a_pad(self):
        from atlas_render.step_studio.layers import laminate_face

        # Fan tessellation of a convex face with long, oblique shared edges.
        angles = np.linspace(0, 2 * np.pi, 9, endpoint=False)
        ring = np.column_stack([np.sin(angles) * 12.345678, np.cos(angles) * 19.123456])
        mesh = np.stack([ring[1:-1], ring[2:], np.tile(ring[0], (7, 1))], axis=1)
        body = laminate_face(mesh.astype("f4"))
        self.assertEqual(body.geom_type, "Polygon")
        self.assertAlmostEqual(body.area, body.convex_hull.area, places=9)

    def test_via_filename_survives_plated_header(self):
        from atlas_render.step_studio.layers import drill

        with ZipFile(io.BytesIO(), "w") as z:
            suffix = "\nM48\nMETRIC,LZ,0000.00000\nT01C0.20000\n%\nT01\nX1.0Y2.0\nM30\n"
            z.writestr("Drill_PTH_Through_Via.DRL", ";TYPE=PLATED" + suffix)
            z.writestr("bolivia-PTH.drl", ";TYPE=PLATED" + suffix.replace("Y2.", "Y3."))
            z.writestr("board-Via.drl", ";TYPE=NON_PLATED" + suffix.replace("Y2.", "Y4."))
            _, vias, pth, _ = drill(z)
            np.testing.assert_allclose(vias, [[1, 2, 0.2]])
            np.testing.assert_allclose(pth, [[1, 3, 0.2]])

    def test_nonplated_metadata_vetoes_both_vias_and_terminals(self):
        from atlas_render.step_studio.layers import drill

        cases = (
            ("board-NON-PTH.drl", ""),
            ("NPTH-Via.drl", ";TYPE=PLATED"),
            ("depth.drl", ""),
            ("board-PTH.drl", "; #@! TF.FileFunction,NonPlated,1,2,NPTH"),
            ("board-VIA.drl", "; #@! TF.FileFunction,NonPlated,1,2,NPTH"),
            ("board-VIA.drl", "; #@! TA.AperFunction,NonPlated,1,2,ViaDrill"),
            ("board-VIA.drl", ";TYPE=NON_PLATED\n; #@! TA.AperFunction,ViaDrill"),
            ("board-PTH.drl", "; #@! TA.AperFunction,Plated,1,2,MechanicalDrill"),
        )
        for filename, attr in cases:
            with self.subTest(filename=filename, attr=attr), ZipFile(io.BytesIO(), "w") as z:
                z.writestr(filename, f"M48\nMETRIC\n{attr}\nT1C0.3\n%\nT1\nX1.0Y2.0\nM30")
                holes, vias, pth, slots = drill(z)
                self.assertGreater(holes.area, 0)
                self.assertTrue(slots.is_empty)
                self.assertEqual((vias, pth), ([], []))

    def test_plating_attribute_scope_and_mixed_tool_roles(self):
        from atlas_render.step_studio.layers import drill

        with ZipFile(io.BytesIO(), "w") as z:
            z.writestr(
                "example.drl",
                "M48\nMETRIC\n; #@! TF.FileFunction,Plated,1,2,PTH\n"
                "; #@! TA.AperFunction,ViaDrill\nT1C0.2\n"
                "; #@! TA.AperFunction,NonPlated,1,2,ComponentDrill\nT2C1.1\nT3C0.8\n"
                "%\nT1\nX1.0Y1.0\nT2\nX2.0Y1.0\nT3\nX3.0Y1.0\nM30",
            )
            holes, vias, pth, _ = drill(z)
            self.assertEqual(len(holes.geoms), 3)
            self.assertEqual(vias, [(1, 1, 0.2)])
            self.assertEqual(pth, [(3, 1, 0.8)])

    def test_type_sections_apply_to_their_own_tools_and_hits(self):
        from atlas_render.step_studio.layers import drill

        with ZipFile(io.BytesIO(), "w") as z:
            z.writestr(
                "mixed.drl",
                "M48\nMETRIC\n;TYPE=PLATED\nT1C0.7\n;TYPE=NON_PLATED\nT2C0.8\n"
                "%\nT1\nX1.0Y1.0\nT2\nX2.0Y1.0\nT1\n;TYPE=NON_PLATED\nX3.0Y1.0\nM30",
            )
            holes, vias, pth, _ = drill(z)
            self.assertEqual(len(holes.geoms), 3)
            self.assertEqual(vias, [])
            self.assertEqual(pth, [(1, 1, 0.7)])

    def test_decimal_inch_tools_and_attribute_scope(self):
        from atlas_render.step_studio.layers import drill

        with ZipFile(io.BytesIO(), "w") as z:
            z.writestr(
                "board-PTH.drl",
                "M48\nINCH\n; #@! TA.AperFunction,Plated,1,2,ViaDrill\nT1C.01\n"
                "; #@! TA.AperFunction,Plated,1,2,ComponentDrill\nT2C.025\n%\nT1\nX0.5Y1.0\nT2\nX-1.0Y1.0\nX.1Y.7G85X.3Y.7\n",
            )
            _, vias, pth, slots = drill(z)
            np.testing.assert_allclose(vias, [[12.7, 25.4, 0.254]])
            np.testing.assert_allclose(pth, [[-25.4, 25.4, 0.635]])
            self.assertAlmostEqual(slots.centroid.x, 5.08)
            z.writestr("board-NPTH.drl", "M48\nMETRIC,TZ\nT1C0.3\n%\nT1\nX12345Y34000\n")
            with self.assertRaisesRegex(ValueError, "省零"):
                drill(z)

    def test_explicit_hand_parts_still_require_models_and_positions(self):
        with TemporaryDirectory() as tmp:
            bom = Path(tmp) / "input.csv"
            cpl = Path(tmp) / "place.csv"
            body = "Designator,Footprint,LCSC Part #,fit\nR1,R_0603,C25804,FIT\nJ1,Header,,HAND\n"
            bom.write_text(body, encoding="utf8")
            cpl.write_text(
                "Ref,PosX,PosY,Rot,Side\nR1,13.5,8.2,0,front\nJ1,18.1,0,90,front\n", encoding="utf8"
            )
            data = tabular.normalize(bom, cpl, None, "T")
            self.assertEqual(data["hand_fitted"], ["J1"])
            self.assertEqual(data["bom"]["R1"]["lcsc"], "C25804")
            self.assertRaisesRegex(ValueError, "J1", tabular.match, data, ["R1"])
            for invalid in ("Cxx", "", "C00001"):
                bom.write_text(body.replace("C25804", invalid), encoding="utf8")
                self.assertRaisesRegex(ValueError, "R1", tabular.normalize, bom, cpl, None, "T")
            bom.write_text(body.replace("Header", ""), encoding="utf8")
            self.assertRaisesRegex(ValueError, "J1", tabular.normalize, bom, cpl, None, "T")
            bom.write_text(body, encoding="utf8")
            cpl.write_text("Ref,PosX,PosY,Rot,Side\nR1,13.5,8.2,0,front\n", encoding="utf8")
            self.assertRaisesRegex(ValueError, "J1", tabular.normalize, bom, cpl, None, "T")

    def test_altium_outline_drill_and_reports(self):
        from atlas_render.step_studio.layers import drill

        with ZipFile(io.BytesIO(), "w") as z:
            header = "G04 #@! TF.GenerationSoftware,Altium Limited,Altium Designer,25.6.2 (33)*\r\n"
            for key in ["GM", "GM1", "GTL", "GTP", "GTO", "GTS"]:
                z.writestr("board." + key, header)
            z.writestr("Status Report.Txt", "Drill files included\nM48")
            z.writestr(
                "board.TXT",
                "M48\r\n;FILE_FORMAT=2:5\r\nINCH,LZ\r\n;TYPE=PLATED\r\nT01F00S00C0.01968\r\n%\r\nT1\r\nX02445Y01305\r\nX02605\r\nY012\r\nM30\r\n",
            )
            self.assertEqual(check_layers(z, "auto")[1]["GKO"], "board.GM")
            _, vias, pth, _ = drill(z)
            self.assertEqual(vias, [])
            np.testing.assert_allclose(
                pth,
                np.array([(2.445, 1.305, 0.01968), (2.605, 1.305, 0.01968), (2.605, 1.2, 0.01968)])
                * 25.4,
            )
            z.writestr("other.GM1", header)
            self.assertRaises(ValueError, grab, z, "GKO")

    def test_fixed_point_modes_and_no_format_fallback(self):
        from atlas_render.step_studio.layers import drill_number, drill

        self.assertAlmostEqual(drill_number("-123", 1, (2, 5), "TZ"), -0.00123)
        self.assertAlmostEqual(drill_number("-123", 1, (2, 5), "LZ"), -12.3)
        self.assertRaises(ValueError, drill_number, "1234", 1, (2, 5), None)
        self.assertRaises(ValueError, drill_number, "12345678", 1, (2, 5), "LZ")
        with ZipFile(io.BytesIO(), "w") as z:
            z.writestr("a.DRL", "M48\nINCH\nT01C0.1\n%\nT01\nX2.0Y1.0\n")
            z.writestr("b.DRL", "M48\nINCH\nT01C0.1\n%\nT01\nY1.0\n")
            self.assertRaisesRegex(ValueError, "第一组", drill, z)

    def test_altium_placement_preamble_no_private_path_in_table(self):
        with TemporaryDirectory() as tmp:
            bom = Path(tmp) / "input.csv"
            cpl = Path(tmp) / "place.csv"
            bom.write_text(
                "Designator,Footprint,LCSC Part Name\nB1,Tactile,C455234\nR1,0603,Resistor\n",
                encoding="utf8",
            )
            cpl.write_bytes(
                b"Altium Designer Pick and Place Locations\r\nPrivate output path\r\nUnits used: mil\r\n\r\n"
                b'"Designator","Layer","Center-X(mil)","Center-Y(mil)","Rotation","Description"\r\n"B1","TopLayer","2000","1000","90","Bot\xe3o\xa0\x9d"\r\n'
            )
            places, _ = tabular.read(cpl, "CPL")
            self.assertEqual(places["B1"]["side"], "T")
            self.assertAlmostEqual(places["B1"]["x_mm"], 50.8)
            self.assertNotIn("Private", str(places))
            raw = cpl.read_bytes()
            cpl.write_bytes(raw.replace(b"Bot\xe3o\xa0\x9d", b'0.96"\x9d OLED'))
            self.assertEqual(tabular.read(cpl, "CPL")[0], places)
            cpl.write_bytes(raw.replace(b'"2000"', b'"2000"\x9d'))
            self.assertRaises(ValueError, tabular.read, cpl, "CPL")
            parts, _ = tabular.read(bom, "BOM", optional=True)
            self.assertEqual(parts["B1"]["lcsc"], "C455234")
            self.assertFalse(parts["R1"]["lcsc"])

    def test_bottom_and_outline_alias(self):
        with ZipFile(io.BytesIO(), "w") as z:
            for token in ("B_Cu", "B_SilkS", "B_Paste", "B_Mask"):
                z.writestr(f"example-{token}.gbr", "")
            z.writestr("board.GM1", "")
            z.writestr("board.drl", "")
            self.assertEqual(check_layers(z, "auto")[0], "bottom")
            self.assertEqual(grab(z, "GBO"), "example-B_SilkS.gbr")
            z.writestr("old.GKO", "")
            self.assertRaises(ValueError, grab, z, "GKO")
