"""Keep first-run examples and relative links valid in a fresh checkout."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReaderChecks(unittest.TestCase):
    def test_local_links(self):
        for folder in (".", "docs", "samples/FOC_Pocket2", "skills/atlas-render"):
            for path in (ROOT / folder).glob("*.md"):
                for target in re.findall(r"\]\(([^)]+)\)", path.read_text("utf8")):
                    if target.startswith(("https://", "http://", "#")):
                        continue
                    relative = (path.parent / target.split("#")[0]).resolve().relative_to(ROOT)
                    here = ROOT
                    for part in relative.parts:
                        self.assertIn(part, {p.name for p in here.iterdir()}, (path, target))
                        here /= part

    def test_interactive_sample_tracks_current_gallery(self):
        from atlas_render import __version__

        page = (ROOT / "docs/gallery.html").read_text("utf8")
        template = (ROOT / "atlas_render/gallery.html").read_text("utf8")
        encoded = re.search(r"^const frames=(.+);$", page, re.MULTILINE)[1]
        self.assertEqual(
            page,
            template.replace("__VERSION__", __version__).replace("__FRAMES__", encoded),
        )
        frames = json.loads(encoded)
        self.assertEqual(
            [(x["face"], x["shot"]) for x in frames],
            [("bottom", "fine"), ("top", "fine"), ("bottom", "enhanced"), ("bottom", "basic")],
        )
        for frame in frames:
            self.assertTrue(frame["sample"])
            self.assertTrue((ROOT / "docs" / frame["image"]).is_file())
            self.assertFalse({"blend", "board", "report", "share"} & frame.keys())
        for f, count, dnp in zip(frames[:2], (143, 150), ("R7", "R3")):
            rows = f["inspection"]
            self.assertEqual(f["joints"], count)
            self.assertEqual(f["dnp"], [dnp])
            self.assertEqual(sum(row["state"] == "joint" for row in rows), count)
            self.assertEqual(sum(row["state"] == "dnp" for row in rows), 2)
            via_ids = [row["number"] for row in rows if row["kind"] == "via"]
            self.assertTrue(via_ids)
            self.assertEqual(sorted(via_ids), list(range(1, len(via_ids) + 1)))
            self.assertEqual(rows[0]["state"], "joint")
            for item in rows:
                self.assertNotIn("xy", item)
                self.assertTrue(all(0 <= u <= 1 for u in item["uv"]))
        for doc in ["README.md", "README.en.md"]:
            self.assertIn(str(frames[1]["joints"]), (ROOT / doc).read_text("utf8"))

    def test_sample_commands(self):
        def blocks(name):
            return re.findall(r"```powershell\s+(.*?)```", (ROOT / name).read_text("utf8"), re.S)

        examples = blocks("README.md")
        self.assertEqual(examples, blocks("README.en.md"))
        self.assertEqual(examples[0], blocks("skills/atlas-render/SKILL.md")[0])
        self.assertTrue(examples[0].startswith(r".\Install.cmd --step"))
        self.assertEqual(examples[0].count("atlas.cmd step "), 3)
        self.assertNotIn("--parts", examples[0])
        self.assertIn("--cpl", examples[0])
        self.assertIn("--side top", examples[1])
        for arg in re.findall(r'\$p\\([^"]+)', examples[0]):
            self.assertTrue((ROOT / "samples/FOC_Pocket2" / arg).is_file(), arg)
