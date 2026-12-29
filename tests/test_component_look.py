"""Package appearance is an interpretation, distinct from PCB legend or lot markings."""

from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from atlas_render.step_studio import appearance, catalog, capture, finishes, markings, tabular


def shape(name="U1~QFN", width=4, height=4, rgb=None):
    return {
        "names": ["assy", name],
        "lo": [0, 0, -1.2],
        "hi": [width, height, 0],
        "key": "x",
        "rgb": rgb,
    }


class Printing(unittest.TestCase):
    def test_qfn_corner_must_agree_in_both_sources(self):
        import shapely as sh
        from shapely.affinity import rotate
        from atlas_render.step_studio.packages import qfn_index

        spec = dict(xy=[0, 0], offset=0.0, deg=270)
        pad = sh.Polygon([(-0.8, -0.8), (0.8, -0.8), (0.8, 0.48), (0.48, 0.8), (-0.8, 0.8)])
        pins = [
            rotate(sh.box(1.1, v - 0.12, 1.7, v + 0.12), angle, origin=(0, 0))
            for angle in range(0, 360, 90)
            for v in (-0.75, -0.25, 0.25, 0.75)
        ]
        mark = sh.box(1.95, 0.57, 2.31, 0.93)
        other = rotate(mark, 90, origin=(0, 0))

        def infer(*marks, angle=0, center=pad, leads=pins):
            windows = [rotate(p, angle, origin=(0, 0)) for p in [center, *leads]]
            legend = sh.STRtree([rotate(p, angle, origin=(0, 0)) for p in marks])
            return qfn_index(spec, [(i, p, p, p) for i, p in enumerate(windows)], legend)

        for n, expected in enumerate(["NW", "NE", "SE", "SW"]):
            self.assertEqual(infer(mark, angle=n * 90), expected)
        self.assertIsNone(infer())
        self.assertIsNone(infer(other))
        self.assertIsNone(infer(mark, other))
        self.assertIsNone(infer(mark, center=pad.envelope))
        self.assertIsNone(infer(mark, leads=pins[:-1]))
        self.assertIsNone(infer(mark, angle=30))
        spec["offset"] = 0.1
        self.assertIsNone(infer(mark))

    def test_top_mark_layout_keeps_unknown_fields_blank(self):
        model = [shape("U21~QFN-16", 3, 3)]
        row = {"U21": {"mpn": "MA600AGQE-0000-Z"}}

        def auto(**kwargs):
            return appearance.plan(model, row, "offline", **kwargs)

        info = auto()
        self.assertEqual(info["marks"], {"U21": "CLG"})
        self.assertNotIn("angle", info["styles"]["U21"])
        self.assertEqual(info["items"]["U21"]["omitted_fields"], ["year", "lot"])
        profile = {"U21": {"mould_index": "SW", "index_source": "step-chamfer+silkscreen"}}
        guided = auto(profiles=profile)
        self.assertEqual(guided["styles"]["U21"]["angle"], 90)
        self.assertEqual(guided["styles"]["U21"]["reserved_rows"], 2)
        self.assertEqual(guided["styles"]["U21"]["reserved_columns"], 4)
        self.assertEqual(auto(data={"marks": {"U21": "CLG8"}})["marks"], {"U21": "CLG8"})
        self.assertEqual(appearance.plan(model, row, "source", profiles=profile)["marks"], {})

    def test_vendor_dependent_short_mark(self):
        part = {"mpn": "SMBJ26A", "lcsc": "C19077580"}

        def select():
            return markings.text_for("chip", part, {}, 4, 4)[:2]

        self.assertEqual(select(), ("ME", "product-photo"))
        part["lcsc"] = "C11111"
        self.assertEqual(select(), ("SMBJ26A", "model-illustration"))
        part["mpn"] = "LMR51606XDBVR"
        self.assertEqual(select(), ("606X", "manufacturer"))

    def test_numeric_quantities(self):
        for text, expected in [
            ("1k5", "1500"),
            ("10 KΩ", "10000"),
            ("4R7", "4.7"),
            ("47mΩ", ".047"),
            ("1.5MΩ", "1500000"),
            ("0Ω", "0"),
        ]:
            self.assertEqual(markings.quantity(text, "resistor"), Decimal(expected))
        for text in ("10 uH", "10000nH", "0.01mH", "10µH", "10μH"):
            self.assertEqual(markings.quantity(text, "inductor"), Decimal(10))
        for text in ("22/100", "0.1%", "1k 5%", "10R x2", "-10Ω", "10k ; 22Ω", "NaN", "1E999"):
            self.assertIsNone(markings.quantity(text, "resistor"))
        for text in ("1040", "100", "10uF", "µH", "4.7µH / 10uH"):
            self.assertIsNone(markings.quantity(text, "inductor"))

    def test_package_specific_resistor_codes(self):
        for pkg, value, tol, expected in [
            ("0603", "10k", "1%", "01C"),
            ("R_0805_2012Metric", "9.53k", "0.1%", "9531"),
            ("2512", "18R", "1%", "18R0"),
            ("1206", "47Ω", "1%", "47R0"),
            ("0805", "4.7", "5%", "4R7"),
            ("0805", "0.1", "5%", "R10"),
            ("0805", "1", "1%", "1R00"),
            ("0805", "10k", "5%", "103"),
            ("0402", "10k", "1%", None),
            ("0201", "10k", "1%", None),
            ("0805", "0Ω", "", "0"),
            ("1206", "3.14159k", "1%", None),
            ("1206", "4.7mΩ", "1%", None),
        ]:
            with self.subTest(pkg=pkg, value=value):
                self.assertEqual(markings.resistor("", pkg, value, tol), expected)
        self.assertEqual(markings.resistor("0603WAF1002T5E", "0603", "", ""), "01C")
        self.assertIsNone(markings.resistor("0603WAF1002T5E", "0603", "9.1kΩ", ""))

    def test_unmarked_chip_lot_and_source_priority(self):
        part = {"mpn": "MA600AGQE-0000-Z"}
        self.assertEqual(markings.text_for("chip", part, {}, 3, 3)[:2], ("CLG", "manufacturer"))
        for value in ("NO MARK", "无", "-", "N/A", "bad!", "a\n\nb"):
            self.assertIsNone(markings.text_for("chip", dict(part, marking=value), {}, 3, 3)[0])
        self.assertEqual(
            markings.text_for("chip", dict(part, marking="Example"), {}, 3, 3)[:2], ("Example", "bom")
        )
        self.assertIsNone(markings.text_for("chip", part, {"status": "mismatch"}, 3, 3)[0])
        self.assertIsNone(
            markings.text_for("chip", {"mpn": "TPS82130SILR"}, {"device_marking": "H6"}, 3, 3)[0]
        )
        self.assertIsNone(markings.text_for("chip", {"mpn": "Unknown1"}, {}, 1, 1)[0])
        self.assertEqual(
            markings.text_for("chip", {"mpn": "STM32G473CEU6"}, {}, 7, 7)[:2],
            ("STM32G473\nCEU6", "model-illustration"),
        )

    def test_inductor_body_not_package_size(self):
        for model, expected in [("DH1040H-100M", "100"), ("IHLP4040DZER100M01", "10uH")]:
            self.assertEqual(
                markings.text_for("inductor", {"mpn": model}, {}, 10, 10)[:2],
                (expected, "product-photo"),
            )
            self.assertIsNone(
                markings.text_for("inductor", {"mpn": model, "value": "1µH"}, {}, 10, 10)[0]
            )
        self.assertEqual(
            markings.text_for("inductor", {"value": "10µH"}, {}, 10, 10)[:2],
            ("100", "value-illustration"),
        )
        self.assertIsNone(markings.text_for("inductor", {"value": "10µH"}, {}, 2, 1.6)[0])
        self.assertIsNone(markings.text_for("inductor", {"package": "1040"}, {}, 10, 10)[0])

    def test_photo_vs_donor_colour_in_switches(self):
        devices = [shape("B5~TACTILE"), shape("S6~PUSH"), shape("SW1~TS24CA")]
        rows = {"B5": {"lcsc": "C455234"}, "S6": {"lcsc": "C7470150"}}
        matches = {
            ("C455234", ""): dict(status="live", mpn="TS-1003ST-26", tone="graphite"),
            ("C7470150", ""): dict(status="live", mpn="ZX-QC66-4.3TP", tone="graphite"),
        }
        with patch.object(catalog, "lookup", return_value=matches):
            items = appearance.plan(devices, rows, "auto")["items"]
        self.assertEqual(items["B5"]["frame"], "dark")
        self.assertEqual(items["S6"]["tone"], "graphite")
        self.assertNotIn("frame", items["S6"])
        self.assertEqual(items["SW1"]["plunger"], "side")
        self.assertEqual(items["SW1"]["sku"], "C393942")
        with patch.object(catalog, "lookup", return_value={("C455234", ""): dict(status="mismatch")}):
            item = appearance.plan(devices, rows, "auto")["items"]["B5"]
        self.assertNotIn("frame", item)
        self.assertNotIn("tone", item)
        self.assertNotIn(
            "sku",
            appearance.plan([shape("SW4~private-TS24CA~C123456")], {}, "offline")["items"]["SW4"],
        )

    def test_one_colour_switch_features_are_translation_invariant(self):
        import numpy as np

        pts = np.array(
            [
                [x, y, z]
                for z, w in [(0, 1), (0.44, 0.94), (0.49, 0.88), (0.93, 0.22)]
                for x, y in [(-w, -w), (w, -w), (w, w), (-w, w)]
            ]
        )
        triangles = np.array([[0, 1, 2], [0, 1, 5], [4, 5, 6], [8, 9, 10], [12, 13, 14], [1, 2, 16]])
        pts = np.vstack([pts, [1, 0, 0.005]])
        a = finishes.switch_surfaces(pts * 5, triangles, {})
        self.assertEqual(set(a), {0, 1, 2, 3})
        np.testing.assert_array_equal(
            a, finishes.switch_surfaces(pts * 5 + [55, -81, 13], triangles, {})
        )
        self.assertIsNone(finishes.switch_surfaces(pts[:12] * 5, triangles[:4], {}))
        self.assertIsNone(finishes.switch_surfaces(pts * 5, triangles, {"plunger": "side"}))

    def test_split_chip_film_alumina_and_contacts(self):
        face = {"key": "film", "wh": [0.95, 0.85], "z": 0.5}

        def get(k, rgb, w, z, h):
            p = dict(
                shape("R8~R8~Res", w, 0.85, rgb),
                key=k,
                source_names=["chip", "solid"],
                lo=[0, 0, -z],
                hi=[w, 0.85, -h],
            )
            return finishes.classify(p, {"family": "resistor"}, "resblack", [p], face)

        self.assertEqual(get("leads", None, 1.55, 0.5, 0), "nickel")
        self.assertEqual(get("alumina", [0.95] * 3, 1.45, 0.45, 0.05), "alumina")
        self.assertEqual(get("film", [0.03] * 3, 0.95, 0.5, 0.45), "resblack")

    def test_parallel_identity_paths(self):
        parts = [shape("L9~IND-1040", 10, 10), shape("U42~QFN"), shape("SW1~Tactile")]
        rows = {"L9": {"value": "33u"}, "U42": {"lcsc": "C22445415"}, "SW1": {"mpn": "YZA-032-5.0W"}}
        hit = {"status": "live", "mpn": "TCAN3413DRBR"}
        with patch.object(catalog, "lookup", return_value={("C22445415", ""): hit}):
            result = appearance.plan(parts, rows, "auto")
        self.assertEqual(result["marks"], {"L9": "330", "U42": "3413"})
        self.assertEqual(result["items"]["U42"]["origin"], "catalog-by-sku")
        self.assertEqual(result["items"]["L9"]["basis"], "value-illustration")
        self.assertEqual(result["items"]["SW1"]["actuator"], "ivory")
        self.assertEqual(result["items"]["SW1"]["lookup"], "unavailable")
        with patch.object(
            catalog, "lookup", return_value={("C22445415", ""): {"status": "mismatch"}}
        ):
            self.assertNotIn("U42", appearance.plan(parts, rows, "auto")["marks"])

    def test_recessed_mark_patch_preserves_index(self):
        from atlas_render.step_studio.step_finish import legend_fill
        import shapely as sh
        import numpy as np

        top = sh.box(-1, -0.6, 1, 0.6)
        dot = sh.Point(-0.68, 0.36).buffer(0.09)

        def triangles(poly):
            return np.array(
                [
                    list(t.exterior.coords)[:3]
                    for t in sh.get_parts(sh.constrained_delaunay_triangles(poly))
                ]
            )

        self.assertFalse(legend_fill(triangles(top - dot), top))
        letters = sh.union_all(
            [sh.box(i - 0.025, -0.19, i + 0.025, 0.19) for i in (-0.56, -0.19, 0.19, 0.56)]
        )
        patch = sh.union_all(sh.polygons(np.array(legend_fill(triangles(top - dot - letters), top))))
        self.assertTrue(top.contains(patch))
        self.assertTrue(dot.disjoint(patch))
        self.assertTrue(patch.covers(letters))

    def test_anonymous_step_uses_geometry_and_source_colour_only(self):
        from atlas_render.step_studio.step_finish import matte

        first = shape("@part1~UJ31-CH-G2-SMT-TR~SOLID")
        second = shape("@part2~C_0805_2012Metric~SOLID", rgb=[0.12, 0.06, 0.04])
        second["source_names"] = ["C_0805_2012Metric", "SOLID"]
        rows = {"@PART1": {"marking": "BAD", "lcsc": "C55539821"}}
        with patch.object(catalog, "lookup", return_value={}) as lookup:
            plan = appearance.plan([first, second], rows, "auto")
            lookup.assert_called_once_with([], False)
        self.assertFalse(plan["marks"])
        self.assertEqual(plan["items"]["@part1"]["family"], "usb-c")
        self.assertEqual(plan["items"]["@part1"]["basis"], "step-geometry")
        self.assertNotIn("@part2", plan["items"])
        self.assertEqual(matte(second), "stepRGB")

    def test_exact_switch_name_only_when_no_bom_identity(self):
        switch = shape("B3~B3~b3fs-4052p")
        with patch.object(catalog, "lookup", return_value={}):
            self.assertEqual(
                appearance.plan([switch], {}, "offline")["items"]["B3"]["tone"], "graphite"
            )
            rows = {"B3": {"mpn": "OTHER"}}
            self.assertNotIn("tone", appearance.plan([switch], rows, "offline")["items"]["B3"])

    def test_source_controls_and_dnp(self):
        parts = [
            shape("U1~QFN"),
            shape("R1~R0805"),
            shape("R2~R0402"),
            shape("R3~R0805"),
            shape("Board~board"),
        ]
        population = {
            "U1": {"mpn": "TCAN3413DRBR", "lcsc": "C22445415"},
            "R1": {"value": "4.7k"},
            "R2": {"value": "4.7k"},
            "R3": {"value": "4.7k", "fit": "DNP"},
        }
        with patch.object(catalog, "fetch", side_effect=AssertionError) as req:
            result = appearance.plan(parts, population, "offline")
            self.assertEqual(result["marks"], {"U1": "3413", "R1": "472"})
            self.assertEqual(appearance.plan(parts, population, "source")["marks"], {})
            explicit = {"marks": {"U1": "CUSTOM"}}
            self.assertEqual(
                appearance.plan(parts, population, "offline", explicit)["marks"]["U1"], "CUSTOM"
            )
            self.assertEqual(
                appearance.plan(parts, population, "source", explicit)["marks"], {"U1": "CUSTOM"}
            )
            req.assert_not_called()

    def test_bom_with_optional_details_and_blank_mark(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "test.csv"
            p.write_text(
                "Reference,Value,Footprint,Top Marking,Tolerance\nR1,18R,R_2512,UNMARKED,1%\n",
                encoding="utf-8",
            )
            self.assertRaises(ValueError, tabular.read, p, "BOM")
            row = tabular.read(p, "BOM", optional=True)[0]["R1"]
            self.assertEqual(row["value"], "18R")
            self.assertEqual(row["marking"], "UNMARKED")
            self.assertIsNone(markings.text_for("resistor", row, {}, 6, 3)[0])

    def test_family_and_material_separation(self):
        for ref, model, kind in [
            ("USB1", "TYPE-C_16P", "usb-c"),
            ("J2", "USB_C_Receptacle", "usb-c"),
            ("JUSB1", "USB-A", "other"),
            ("D1", "LED_0603", "led"),
            ("SW2", "MSK13", "slide"),
            ("KEY3", "TACT", "button"),
            ("R4", "R_0201", "resistor"),
        ]:
            self.assertEqual(appearance.family(ref, model), kind)
        led = shape("D3~LED", 1.6, 0.8, [0, 1, 0.03])
        self.assertEqual(finishes.classify(led, {"family": "led"}, "epoxy", [led], None), "ledIndex")
        key = shape("SW1~SMD", 3, 2, [0.01] * 3)
        for cfg, expected in [
            ({"actuator": "ivory"}, "switchIvory"),
            ({"tone": "graphite"}, "switchCap"),
        ]:
            self.assertEqual(
                finishes.classify(key, dict(cfg, family="button"), "epoxy", [key, shape()], None),
                expected,
            )


class PublicMetadata(unittest.TestCase):
    sku = "C123456"
    model = "ABC123"
    photo = "https://assets.lcsc.com/images/lcsc/900x900/X_C123456_front.jpg"

    def record(self, **changes):
        rec = {
            "@type": "Product",
            "sku": self.sku,
            "mpn": self.model,
            "brand": {"name": "TI"},
            "image": [self.photo],
            "description": "Product code example",
        }
        rec.update(changes)
        return ('<script type="application/ld+json">' + json.dumps(rec) + "</script>").encode()

    def test_public_urls_only(self):
        for addr in (
            "file:///x.png",
            "https://127.0.0.1/image.jpg",
            self.photo.replace("X_", "%2f"),
            self.photo.replace("X_", "../X_"),
            self.photo.replace("C123456", "C98765"),
            self.photo + "?x=3",
            self.photo.replace("lcsc.com/", "lcsc.com.evil.example/"),
        ):
            self.assertIsNone(catalog.metadata(self.record(image=addr), self.sku)["photo"])
        with self.assertRaises(ValueError):
            catalog.metadata(self.record(sku="C654321"), self.sku)
        for code in (
            "C123/../x",
            "https://example.com",
            "C00",
            "C123?ref=U1",
            "C１２３４５",
            "C12345\n",
        ):
            self.assertIsNone(catalog.SKU.fullmatch(code))

    @staticmethod
    def photo_data(color=40, side=160):
        buf = io.BytesIO()
        Image.new("RGB", (side, side), (color,) * 3).save(buf, "PNG")
        return buf.getvalue()

    def test_conservative_photo_tone(self):
        self.assertEqual(catalog.tone(self.photo_data()), "graphite")
        self.assertEqual(catalog.tone(self.photo_data(161)), "silver")
        self.assertEqual(catalog.tone(self.photo_data(253)), "uncertain")
        with self.assertRaises(ValueError):
            catalog.tone(self.photo_data(110, 24))

    def test_verified_lookup_and_cache(self):
        calls = []
        ti = b'var partNum = ("ABC123"); <th>Device Marking</th><td><span>A35</span></td>'
        self.assertIsNone(catalog.manufacturer_code(ti, "ABC1234"))
        self.assertIsNone(catalog.manufacturer_code(ti * 2, "ABC123"))

        def get(url, *args):
            calls.append(url)
            if url == self.photo:
                return self.photo_data()
            if "ti.com/" in url:
                return ti
            return self.record()

        with tempfile.TemporaryDirectory() as td:

            def read(offline=False, model=self.model):
                return catalog.retrieve(
                    self.sku, model, time.monotonic() + 3, offline=offline, root=Path(td), request=get
                )

            self.assertEqual(read(True)["status"], "offline")
            self.assertEqual(calls, [])
            self.assertEqual(read(model="not a public model?")["status"], "mismatch")
            self.assertEqual(calls, ["https://www.lcsc.com/product-detail/C123456.html"])
            record = read()
            self.assertEqual(
                (record["status"], record["device_marking"], record["tone"]),
                ("live", "A35", "graphite"),
            )
            self.assertEqual(len(record["photo_hash"]), 64)
            self.assertEqual(len(calls), 4)
            self.assertEqual(read(True)["status"], "cache")
            self.assertEqual(read()["status"], "cache")
            self.assertEqual(len(calls), 4)
            p = Path(td) / (self.sku + ".json")
            self.assertEqual(list(Path(td).iterdir()), [p])
            p.write_text(json.dumps(dict(record, summary=42)), encoding="utf8")
            self.assertEqual(read(True)["status"], "offline")
            p.write_text(json.dumps(dict(record, manufacturer_url="file://bad")), encoding="utf8")
            self.assertEqual(read(True)["status"], "offline")

    def test_late_cached_mark_survives_order_and_network_budget(self):
        parts = [shape(f"U{i}~SOT-23-6", 3, 1.6) for i in range(1, 22)]
        bom = {f"U{i}": {"lcsc": f"C{100 + i}"} for i in range(1, 22)}
        bom["U1"]["lcsc"] = self.sku
        entry = dict(
            sku=self.sku,
            mpn=self.model,
            brand="TI",
            summary="",
            device_marking="A35",
            url=f"https://www.lcsc.com/product-detail/{self.sku}.html",
            manufacturer_url=catalog.report_url(self.model),
        )
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(catalog, "cache_root", return_value=Path(td)),
        ):
            (Path(td) / (self.sku + ".json")).write_text(json.dumps(entry), encoding="utf8")
            with patch.object(catalog, "fetch") as fetch:
                batch = [(f"C{i}", "") for i in range(101, 122)] + [(self.sku, "")]
                offline = catalog.lookup(batch, True)
                self.assertEqual(offline[self.sku, ""]["device_marking"], "A35")
                self.assertEqual(offline["C121", ""]["status"], "offline")
                for objects in (parts, parts[::-1]):
                    plan = appearance.plan(objects, bom, "offline")
                    self.assertEqual(plan["marks"]["U1"], "A35")
                    self.assertEqual(plan["items"]["U1"]["lookup"], "cache")
                fetch.assert_not_called()
            with patch.object(catalog, "retrieve", return_value={"status": "unavailable"}) as read:
                result = catalog.lookup(batch, False)
                self.assertEqual(result[self.sku, ""]["device_marking"], "A35")
                self.assertEqual(read.call_count, catalog.LIMIT)
                self.assertEqual(result["C121", ""]["status"], "budget")
                self.assertNotIn(self.sku, [c.args[0] for c in read.call_args_list])

    def test_one_product_lookup_preserves_conflicts(self):
        pairs = [(self.sku, "OTHER"), (self.sku, self.model), (self.sku, "")]
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(catalog, "cache_root", return_value=Path(td)),
        ):
            with patch.object(
                catalog, "fetch", return_value=self.record(image=[], brand="ACME")
            ) as get:
                for offline in (False, True):
                    records = catalog.lookup(pairs * 2, offline)
                    self.assertEqual(records[pairs[0]]["status"], "mismatch")
                    self.assertNotIn("mpn", records[pairs[0]])
                    self.assertEqual(records[pairs[1]]["mpn"], self.model)
                    self.assertEqual(records[pairs[2]]["mpn"], self.model)
                get.assert_called_once()

    def test_appearance_priority_is_stable_for_uncached_parts(self):
        parts = [shape("U1~QFN", 3, 3), shape("U2~QFN", 7, 7), shape("USBC1~TYPE-C")]
        bom = {"U1": {"lcsc": "C101"}, "U2": {"lcsc": "C102"}, "USBC1": {"lcsc": "C103"}}
        with patch.object(catalog, "lookup", return_value={}) as lookup:
            for objects in (parts, parts[::-1]):
                appearance.plan(objects, bom, "auto")
                self.assertEqual(
                    [sku for sku, _ in lookup.call_args.args[0]], ["C103", "C102", "C101"]
                )

    def test_incomplete_photo_retains_metadata_when_network_fails(self):
        pair = (self.sku, self.model)
        hit = dict(status="cache", mpn=self.model, photo=self.photo, tone="unavailable")
        with (
            patch.object(catalog, "cached", return_value=hit),
            patch.object(catalog, "retrieve", return_value={"status": "unavailable"}) as read,
        ):
            self.assertEqual(catalog.lookup([pair], True)[pair], hit)
            read.assert_not_called()
            self.assertEqual(catalog.lookup([pair], False)[pair], hit)
            read.assert_called_once()

    def test_limits_and_offline(self):
        with (
            patch.object(catalog, "cached", return_value=None),
            patch.object(catalog, "retrieve", return_value={"status": "unavailable"}) as read,
        ):
            batch = [("C" + str(100 + i), "XYZ") for i in range(catalog.LIMIT + 3)]
            result = catalog.lookup(batch * 2, False)
            self.assertEqual(read.call_count, catalog.LIMIT)
            self.assertEqual(result[batch[-1]]["status"], "budget")
        with tempfile.TemporaryDirectory() as td:
            got = catalog.retrieve(
                self.sku,
                self.model,
                time.monotonic() + 3,
                root=Path(td),
                request=lambda *args: (_ for _ in ()).throw(TimeoutError()),
            )
            self.assertEqual(got["status"], "unavailable")


class CyclesChoice(unittest.TestCase):
    def test_retries_respect_explicit_requests(self):
        choice = {"backend": "OPTIX"}
        retry = capture.retry_choice
        self.assertEqual(retry(choice, "AUTO", "auto", "ultra", "out of memory"), ("CUDA", "final"))
        self.assertEqual(retry(choice, "AUTO", "ultra", "ultra", "OptiX failed"), ("CUDA", "ultra"))
        self.assertIsNone(retry(choice, "AUTO", "auto", "ultra", "path is read-only"))
        self.assertIsNone(retry(choice, "CUDA", "auto", "ultra", "GPU out of memory"))
        self.assertEqual(
            retry({"backend": "CUDA"}, "AUTO", "auto", "final", "CUDA error"), ("CPU", "proof")
        )
        self.assertIsNone(retry({"backend": "CPU"}, "AUTO", "auto", "proof", "out of memory"))

    def test_optix_and_fallback(self):
        cuda = SimpleNamespace(type="CUDA", name="gpu", id=7, use=True)
        opt = SimpleNamespace(type="OPTIX", name="gpu", id=12, use=False)
        prefs = SimpleNamespace(
            devices=[cuda, opt],
            refresh_devices=lambda: None,
            has_optixdenoiser_gpu_devices=lambda: True,
        )
        selected = {"backend": "CUDA", "name": "gpu", "total_mib": 8188, "free_mib": 5000}
        self.assertEqual(capture.prefer_optix(prefs, selected, "CUDA", "ultra"), selected)
        self.assertEqual(capture.prefer_optix(prefs, selected, "AUTO", "ultra")["backend"], "OPTIX")
        self.assertTrue(opt.use and not cuda.use)
        prefs.has_optixdenoiser_gpu_devices = lambda: False
        self.assertEqual(capture.prefer_optix(prefs, selected, "AUTO", "ultra"), selected)
        self.assertTrue(cuda.use and not opt.use)

    def test_default_and_explicit(self):
        devices = [
            SimpleNamespace(name=name, type=t, id=i, use=True)
            for i, (name, t) in enumerate(
                [("CPU", "CPU"), ("small", "CUDA"), ("large", "CUDA"), ("large", "OPTIX")]
            )
        ]
        p = SimpleNamespace(devices=devices, refresh_devices=lambda: None)
        selected = capture.choose_device(p, "AUTO", {"large": (8188, 4000), "small": (4096, 3200)})
        self.assertEqual(selected["backend"], "CUDA")
        self.assertEqual([d.name for d in devices if d.use], ["large"])
        self.assertEqual(capture.quality("auto", selected, "fine"), "ultra")
        self.assertEqual(capture.quality("auto", dict(selected, free_mib=350), "fine"), "final")
        self.assertEqual(capture.quality("auto", selected, "enhanced"), "final")
        self.assertEqual(capture.quality("final", selected, "fine"), "final")
        self.assertEqual(
            capture.quality("auto", capture.choose_device(p, "CPU", {}), "fine"), "proof"
        )
        p.devices = []
        self.assertEqual(capture.choose_device(p, "AUTO", {})["backend"], "CPU")
        with self.assertRaises(RuntimeError):
            capture.choose_device(p, "CUDA", {})
