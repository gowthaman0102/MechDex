import tempfile
import unittest
from pathlib import Path

import cadquery as cq
from geometry import analyze


def fixture(path, scale=1):
    bolt = cq.Solid.makeBox(2 * scale, 4 * scale, 6 * scale)
    sub = cq.Assembly(name="Bracket")
    for i in (0, 12):
        sub.add(bolt, name="Pin" + str(i), loc=cq.Location((i * scale, 0, 0)))
    root = cq.Assembly(name="Fixture")
    root.add(sub, loc=cq.Location((30 * scale, 20 * scale, 0), (0, 0, 1), 90))
    root.export(str(path))


class Identity(unittest.TestCase):
    def test_nested(self):
        with tempfile.TemporaryDirectory() as f:
            path = Path(f) / "named.step"
            fixture(path)
            result = analyze(path, 100)
            self.assertEqual(len(result["parts"]), 2)
            parts = sorted(result["parts"], key=lambda p: p["center"][1])
            for i, p in enumerate(parts):
                self.assertAlmostEqual(p["center"][0], 28)
                self.assertAlmostEqual(p["center"][1], 21 + 12 * i)
                trace = p["identity"]["path"]
                self.assertEqual(
                    [node["product_name"] for node in trace],
                    ["Fixture", "Bracket", "Pin0"],
                )
                self.assertEqual(trace[0]["product_id"], "Fixture")
                self.assertEqual(trace[-1]["product_id"], "Pin0")
                self.assertAlmostEqual(trace[-1]["world"][1][3], 20 + 12 * i)
                self.assertAlmostEqual(trace[-1]["local"][0][3], 12 * i)
            a, b = (p["identity"]["path"][-1] for p in parts)
            self.assertEqual(a["definition"], b["definition"])
            self.assertNotEqual(a["instance_id"], b["instance_id"])
            self.assertAlmostEqual(result["pairs"][0]["gap"], 10)

    def test_generated(self):
        result = analyze("samples/gap_65.step", 100)
        self.assertEqual(result["parts"][0]["identity"]["identity"], "uncertain")

    def test_nested_metres(self):
        with tempfile.TemporaryDirectory() as f:
            path = Path(f) / "metres.step"
            fixture(path)
            path.write_text(
                path.read_text().replace(
                    "SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)"
                )
            )
            result = analyze(path, 100)
            self.assertAlmostEqual(result["pairs"][0]["gap"], 10000)
            for part in result["parts"]:
                self.assertEqual(part["source_unit"], "metre")
                self.assertAlmostEqual(
                    part["identity"]["path"][-1]["world"][0][3], 30000
                )
                self.assertAlmostEqual(part["center"][0], 28000)

    def test_equivalent_metres(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scaled.step"
            fixture(path, 0.001)
            path.write_text(
                path.read_text().replace(
                    "SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)"
                )
            )
            result = analyze(path, 100)
            self.assertAlmostEqual(result["pairs"][0]["gap"], 10)
            self.assertEqual(result["parts"][0]["source_unit"], "metre")
