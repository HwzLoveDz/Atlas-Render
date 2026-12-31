"""Assisted assembly never supplies purchasing or production data."""

from io import BytesIO
from zipfile import ZipFile
import json
import unittest

from atlas_render.step_studio import infer, choose
from atlas_render.step_studio.appearance import plan


def probe(rows=None, unit="mil"):
    return json.dumps(
        dict(
            lengthUnit=unit,
            components=dict(
                fields="COMPONENT_NO COMPONENT_NAME LAYER X_COORDINATE Y_COORDINATE ANGLE".split(),
                rows=rows
                if rows is not None
                else [[1, "U1", "T", 100, 200, 90], [2, "U7", "T", 200, 200, 0]],
            ),
            pins=dict(
                fields=["PIN_NAME", "PIN_X", "PIN_Y", "LAYER", "NET_NAME"],
                rows=[["U7_1", 204, 205, "T", "NEVER_COPY_ME"]],
            ),
        )
    ).encode()


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    data.seek(0)
    return data


def model(ref="U1", x=-2.54, y=5.08):
    return dict(
        names=["Assembly", ref + "~QFN-16~STM32G473CEU6"],
        lo=[x - 1, y - 1, -0.7],
        hi=[x + 1, y + 1, 0],
    )


def ipc(ref, unit=1, x=2540, y=5080, face=1):
    return (
        f"P  UNITS CUST {unit}\n327{'MOTOR_NET':17}{ref:<6}-1          A{face:02}"
        f"X{x:+07d}Y{y:+07d}\n999\n"
    ).encode()


class AssistedTests(unittest.TestCase):
    def test_no_implicit_downgrade_of_the_strict_path(self):
        self.assertEqual(choose(1, None, None, None, "auto"), "enhanced")
        self.assertEqual(choose(1, None, None, None, "auto", True), "fine")
        for args in (
            (None, None, None, None, "auto"),
            (1, 1, 1, None, "auto"),
            (1, 1, None, None, "auto"),
            (1, None, None, 1, "auto"),
            (1, None, None, None, "basic"),
        ):
            with self.assertRaises(ValueError):
                choose(*args, True)

    def test_native_positions_mil_and_missing_model_not_dnp(self):
        source = infer.probe(archive({"cam/FlyingProbeTesting.json": probe()}))
        data, report = infer.reconstruct([model()], True, source)
        self.assertNotIn("NEVER_COPY_ME", json.dumps([data, report]))
        self.assertEqual(report["unmodelled"], ["U7"])
        self.assertEqual(data["bottom"], ["U1"])
        self.assertEqual(data["bom"]["U1"]["fit"], "UNKNOWN")
        self.assertEqual(data["bom"]["U1"]["mpn"], "")
        self.assertNotIn("U7", data["bom"])
        self.assertAlmostEqual(data["cpl"]["U1"]["x_mm"], 2.54)
        self.assertEqual(data["cpl"]["U1"]["deg"], 90)
        self.assertEqual(data["unmodelled_pins"][0]["ref"], "U7")
        self.assertEqual(plan([model()], data["bom"], "auto", data)["marks"], {})

    def test_unsupported_input_is_not_ignored(self):
        for files in (
            {"FlyingProbeTesting.json": probe(unit="pixels")},
            {"FlyingProbeTesting.json": probe(), "X.ipc": ipc("U1")},
            {"X.ipc": b"327 nonsense\n999\n"},
            {"X.ipc": b"P  UNITS CUST 1\n327bad\n"},
            {"FlyingProbeTesting.json": probe([[1, "U1", "T", 1, 1, 0], [2, "U1", "T", 1, 1, 0]])},
        ):
            with self.assertRaises(ValueError):
                infer.probe(archive(files))

    def test_conflicting_side_or_coordinate_is_blocked(self):
        for ref, side, x in (("U1", "B", 100), ("U1", "T", 265), ("U9", "T", 100)):
            source = infer.probe(
                archive({"FlyingProbeTesting.json": probe([[1, ref, side, x, 200, 0]])})
            )
            with self.assertRaises(ValueError):
                infer.reconstruct([model()], True, source)

    def test_ipc_anchor_is_a_pin_not_a_centroid(self):
        for u, x, y in [(0, 1080, 2000), (1, 2743, 5080), (2, 1080, 2000)]:
            source = infer.probe(archive({"Flying.ipc": ipc("U1", u, x, y)}))
            data, report = infer.reconstruct([model()], True, source)
            self.assertNotIn("MOTOR_NET", json.dumps([data, report]))
            self.assertIsNone(data["cpl"]["U1"]["deg"])
            self.assertAlmostEqual(data["cpl"]["U1"]["x_mm"], 2.54)
            self.assertEqual(report["placements"]["U1"]["basis"], "step+probe-pin")

    def test_step_only_declares_uncertainty(self):
        source = infer.probe(archive({}))
        data, report = infer.reconstruct([model("SW3", x=4)], False, source)
        self.assertEqual(data["cpl"]["SW3"]["side"], "B")
        self.assertEqual(report["placements"]["SW3"]["basis"], "step-only")
        self.assertEqual(report["unmodelled"], [])
        for parts in ([model("@1")], [model(), model("u1")], []):
            with self.assertRaises(ValueError):
                infer.reconstruct(parts, True, source)
