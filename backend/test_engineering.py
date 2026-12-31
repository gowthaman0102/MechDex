"""These test-only inputs specify no external engineering standard."""

from unittest import TestCase
from uuid import uuid4

from pydantic import ValidationError

from engineering import NewRule, evaluate, select
from fixture import fixture
from geometry import analyze, check


class Engineering(TestCase):
    def setUp(self):
        self.rule = {
            "scope": "project",
            "selectors": [],
            "source_value": 100,
            "unit": "mm",
            "reference": "User-defined fixture",
        }
        self.a, self.b = str(uuid4()), str(uuid4())

    def evaluate(self, fact, **kw):
        rule = NewRule(**{**self.rule, **kw})
        policy = dict(**rule.model_dump(mode="json"), minimum_mm=rule.normalized())
        return evaluate(fact, {"rules": [policy], "assignments": {}}, self.a, self.b)

    def test_threshold_and_tolerance(self):
        for gap, expected in [
            (99.9999998, "clearance"),
            (99.99999995, "clear"),
            (100, "clear"),
            (100.0000001, "clear"),
        ]:
            fact = check(*fixture(gap).Solids(), 100)
            result = self.evaluate(fact)
            self.assertAlmostEqual(fact["gap"], gap, places=8)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["deficit"], max(0, 100 - fact["gap"]))
        self.assertEqual(
            self.evaluate(check(*fixture(99.99999995).Solids(), 100), tolerance_mm=0)[
                "status"
            ],
            "clearance",
        )

    def test_contact_and_clash(self):
        contact = check(*fixture(0).Solids(), 0)
        self.assertEqual(self.evaluate(contact, source_value=0)["status"], "contact")
        self.assertEqual(
            self.evaluate(contact, source_value=0, contact_allowed=True)["status"],
            "clear",
        )
        self.assertEqual(
            self.evaluate(contact, source_value=1, contact_allowed=True)["status"],
            "clearance",
        )
        overlap = analyze("samples/gap_-5.step", 0)["pairs"][0]
        self.assertGreater(overlap["overlap"], 0)
        self.assertEqual(
            self.evaluate(overlap, source_value=0, contact_allowed=True)["status"],
            "clash",
        )

    def test_validation_and_normalization(self):
        for v in [float("inf"), float("nan"), -1, 10001, True]:
            with self.assertRaises(ValidationError):
                NewRule(**{**self.rule, "source_value": v})
        for unit, n in [("mm", 100), ("cm", 10), ("m", 0.1)]:
            self.assertEqual(
                NewRule(**{**self.rule, "unit": unit, "source_value": n}).normalized(),
                100,
            )
        with self.assertRaises(ValueError):
            select([dict(self.rule, active=True)] * 2, {}, self.a, self.b)

    def test_precedence(self):
        rules = [
            {"active": True, "scope": s, "selectors": ids}
            for s, ids in [
                ("project", []),
                ("model", [str(uuid4())]),
                ("class", ["a", "b"]),
                ("occurrence", sorted([self.a, self.b])),
            ]
        ]
        for scope in ["occurrence", "class", "model", "project"]:
            rule, _ = select(
                rules,
                {self.a: {"class_id": "b"}, self.b: {"class_id": "a"}},
                self.b,
                self.a,
            )
            self.assertEqual(rule["scope"], scope)
            rules.pop()
