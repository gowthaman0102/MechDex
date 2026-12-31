from copy import deepcopy
import unittest
from compare import compare
from geometry import describe
from fixture import fixture


class Matching(unittest.TestCase):
    def setUp(self):
        self.a = dict(
            id="first",
            model_id="test",
            rule_id="A",
            engine="v1",
            number=1,
            minimum=100,
            parts=[describe(p) for p in fixture(65).Solids()],
            pairs=[dict(id=1, a=0, b=1, status="clearance", gap=65)],
        )
        self.b = deepcopy(self.a)
        self.b.update(
            id="second",
            number=2,
            parts=[describe(p) for p in reversed(fixture(110).Solids())],
            pairs=[dict(id=2, a=0, b=1, status="clear", gap=110)],
        )

    def test_reordered_pair(self):
        row = compare(self.a, self.b)["rows"][0]
        self.assertEqual(row["change"], "Resolved")
        self.assertEqual(row["delta"], 45)

    def test_ambiguous(self):
        self.b["parts"].append(self.b["parts"][0])
        self.b["pairs"].append(dict(id=3, a=1, b=2, status="clear", gap=110))
        result = compare(self.a, self.b)
        self.assertEqual(result["unmatched_before"], [1])
        self.assertTrue(all(row["change"] == "Unmatched" for row in result["rows"]))

    def test_changed_threshold_or_engine(self):
        for field in ("rule_id", "engine"):
            copy = deepcopy(self.b)
            copy[field] = "changed"
            self.assertEqual(
                compare(self.a, copy)["rows"][0]["change"], "Criteria changed"
            )

    def test_contact(self):
        self.b["pairs"][0].update(status="contact", gap=0)
        self.assertEqual(compare(self.a, self.b)["rows"][0]["change"], "Review contact")

    def test_scope(self):
        with self.assertRaises(ValueError):
            compare(self.b, self.a)
        self.b["model_id"] = "another"
        with self.assertRaises(ValueError):
            compare(self.a, self.b)


class ImportTests(unittest.TestCase):
    def test_metres_normalized_to_mm(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geometry import analyze

        source = Path("samples/gap_65.step").read_text()
        with TemporaryDirectory() as root:
            path = Path(root) / "metres.step"
            path.write_text(
                source.replace("SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)")
            )
            d = analyze(path, 100)
            self.assertEqual(d["parts"][0]["source_unit"], "metre")
            self.assertAlmostEqual(d["pairs"][0]["gap"], 65000, places=4)

    def test_reject_non_solid_face(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geometry import analyze
        import cadquery as cq

        with TemporaryDirectory() as root:
            path = Path(root) / "partial.step"
            cq.Compound.makeCompound(
                fixture(65).Solids() + [cq.Face.makePlane(10, 10)]
            ).exportStep(str(path))
            with self.assertRaisesRegex(ValueError, "loose"):
                analyze(path, 100)
