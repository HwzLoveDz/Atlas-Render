"""Keep first-run examples and relative links valid in a fresh checkout."""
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
