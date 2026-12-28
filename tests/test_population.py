import unittest
from pathlib import Path

from atlas_render.step_studio.tabular import filter_population

def group(name, z=-0.12):
    return {"names": ["assy", name], "lo": [0, 0, z]}


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.parts = [group("Board~a"), group("r7~x"), group("r7~x"), group("R70~y")]
        self.bom = {"R7": {"fit": "DNP"}}

    def test_multi_material(self):
        keep, hidden = filter_population(self.parts, self.bom, {})
        self.assertEqual(hidden, ["R7"])
        self.assertEqual(keep, [self.parts[0], self.parts[-1]])
        self.assertEqual(len(self.parts), 4)

    def test_absent_or_not_dnp(self):
        for bom in [{}, {"R7": {"fit": "EXCLUDE"}}, {"R7": {"fit": "FIT"}}, {"R8": {"fit": "DNP"}}]:
            self.assertEqual(filter_population(self.parts, bom, {}), (self.parts, []))

    def test_duplicate_instance(self):
        with self.assertRaisesRegex(ValueError, "多个"):
            filter_population(self.parts + [group("R7~other")], self.bom, {})

    def test_side_conflict(self):
        with self.assertRaisesRegex(ValueError, "顶面"):
            filter_population(self.parts, self.bom, {"R7": {"side": "T"}})

    def test_sample_has_unfiltered_part(self):
        path = Path(__file__).resolve().parents[1] / "samples/FOC_Pocket2/board.step"
        self.assertIn(b"PRODUCT('R7~", path.read_bytes())

    def test_reverse_conflict(self):
        parts=[dict(group("Board~a",0),hi=[1,1,1]),dict(group("R7~a",1),hi=[1,1,1.5])]
        with self.assertRaises(ValueError):
            filter_population(parts,self.bom,{"R7":{"side":"B"}})
