"""PostgreSQL and real STEP workflow for the protected B02 API."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import store
from app import create_app
from test_identity import fixture
from test_protected import PR, REV, URL, client, new_user, project, upload


def ok(response, status=200):
    assert response.status_code == status, (
        response.status_code,
        response.text[:140] if response.status_code >= 400 else "unexpected success",
    )
    return response.json() if response.content else None


@unittest.skipUnless(URL, "Requires isolated PostgreSQL")
class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError("Test database required")
        api = create_app(url=URL)
        cls.owner = cls.enterClassContext(client(api))
        new_user(cls.owner)
        cls.p, cls.m = project(cls.owner)
        cls.root = f"{PR}/{cls.p}"
        for role in ["engineer", "reviewer", "viewer", "outside"]:
            c = cls.enterClassContext(client(api))
            uid, _ = new_user(c)
            setattr(cls, role, c)
            if role != "outside":
                ok(cls.owner.put(f"{cls.root}/members/{uid}", json={"role": role}))
        cls.foreign, cls.fm = project(cls.outside)
        cls.foreign_rev = ok(upload(cls.outside, cls.foreign, cls.fm))
        cls.a = ok(upload(cls.engineer, cls.p, cls.m))
        cls.b = ok(upload(cls.engineer, cls.p, cls.m, 110, cls.a["id"]))

    def new_model(self):
        return ok(
            self.engineer.post(self.root + "/models", json={"name": uuid4().hex}), 201
        )["id"]

    def base(self, r):
        return self.root + "/revisions/" + r["id"]

    def define(self):
        return ok(
            self.owner.post(self.root + "/classes", json={"name": uuid4().hex}), 201
        )["id"]

    def event(self, r, oid, **kwargs):
        return ok(
            self.engineer.post(
                self.base(r) + "/events",
                json=dict(
                    occurrence_id=oid, reason="Fixture", source="Test drawing", **kwargs
                ),
            ),
            201,
        )

    def decision(self, r, e, state="confirmed", c=None):
        return (c or self.reviewer).post(
            self.base(r) + "/events/" + e["id"] + "/decisions",
            json={"state": state, "reason": "Fixture review"},
        )

    def test_identity_events(self):
        r = self.b
        root = self.base(r)
        rows = ok(self.viewer.get(root + "/occurrences"))
        self.assertEqual(len(rows), 2)
        self.assertNotIn("v", rows[0])
        self.assertEqual(rows[0]["trace"]["identity"], "uncertain")
        oid = rows[0]["id"]
        detail = root + "/occurrences/" + oid
        self.assertEqual(ok(self.viewer.get(detail)), rows[0])
        ok(self.outside.get(detail), 404)
        ok(
            self.viewer.get(
                root + "/occurrences/" + self.foreign_rev["parts"][0]["id"]
            ),
            404,
        )
        ok(self.viewer.post(self.root + "/classes", json={"name": "bad"}), 403)
        other_class = ok(
            self.outside.post(f"{PR}/{self.foreign}/classes", json={"name": "Foreign"}),
            201,
        )["id"]
        payload = {
            "occurrence_id": oid,
            "class_id": other_class,
            "reason": "Fixture",
            "source": "Test",
        }
        ok(self.engineer.post(root + "/events", json=payload), 404)
        ok(self.viewer.post(root + "/events", json=payload), 403)
        cid = self.define()
        proposal = self.event(r, oid, class_id=cid)
        self.assertEqual(ok(self.viewer.get(detail))["classification"], "proposed")
        for user in (self.owner, self.viewer, self.engineer):
            ok(self.decision(r, proposal, c=user), 403)
        rejected = ok(self.decision(r, proposal, "rejected"))
        self.assertEqual(ok(self.viewer.get(detail))["classification"], "unknown")
        ok(self.decision(r, proposal), 409)
        updated = self.event(r, oid, class_id=cid, supersedes=rejected["id"])
        confirmed = ok(self.decision(r, updated))
        self.assertEqual(ok(self.viewer.get(detail))["confirmation"], confirmed["id"])
        self.assertEqual(len(ok(self.viewer.get(root + "/events"))), 4)

    def test_concurrent_mappings(self):
        with tempfile.TemporaryDirectory() as f:
            path = Path(f) / "nested.step"
            fixture(path)
            data = {"project_id": self.p, "model_id": self.new_model(), "minimum": 100}

            def put():
                return ok(
                    self.engineer.post(
                        REV, data=data, files={"file": (path.name, path.read_bytes())}
                    )
                )

            old = put()
            data["parent"] = old["id"]
            # Repeated source bytes with distinct parent create another revision.
            new = put()
        first, second = [part["id"] for part in old["parts"]]
        one, two = [part["id"] for part in new["parts"]]
        candidates = self.base(old) + "/candidates/" + new["id"]
        self.assertEqual(len(ok(self.viewer.get(candidates))), 4)
        compare = REV + "/" + new["id"] + "/compare/" + old["id"]
        self.assertEqual(ok(self.viewer.get(compare))["rows"][0]["change"], "Unmatched")
        invalid = {"occurrence_id": first, "reason": "x", "source": "x"}
        for rev, code in [(old, 409), (self.foreign_rev, 404), (self.b, 409)]:
            ok(
                self.engineer.post(
                    self.base(old) + "/events",
                    json=dict(
                        **invalid,
                        target_revision=rev["id"],
                        target_id=rev["parts"][0]["id"],
                    ),
                ),
                code,
            )
        proposals = [
            self.event(old, oid, target_revision=new["id"], target_id=one)
            for oid in (first, second)
        ]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda e: self.decision(old, e), proposals))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409])
        loser = next(e for e, r in zip(proposals, results) if r.status_code == 409)
        replacement = self.event(
            old,
            loser["occurrence_id"],
            target_revision=new["id"],
            target_id=two,
            supersedes=loser["id"],
        )
        decision = ok(self.decision(old, replacement))
        self.assertEqual(
            sum(x["basis"] == "confirmed" for x in ok(self.viewer.get(candidates))), 2
        )
        confirmed = ok(self.viewer.get(compare))
        self.assertEqual(confirmed["rows"][0]["provenance"], ["confirmed", "confirmed"])
        ok(self.decision(old, decision, "withdrawn"))
        self.assertEqual(ok(self.viewer.get(compare))["rows"][0]["change"], "Unmatched")
        self.assertEqual(
            ok(
                self.viewer.get(
                    compare, params={"mapping_version": confirmed["mapping_version"]}
                )
            ),
            confirmed,
        )
        self.assertEqual(
            sum(x["basis"] == "confirmed" for x in ok(self.viewer.get(candidates))), 1
        )

    def config(self, r):
        return ok(self.engineer.get(REV + "/" + r["id"] + "/configuration"))[
            "configuration"
        ]

    def evaluate(self, r, config=None, user=None):
        actor = user or self.engineer
        return actor.post(
            REV + "/" + r["id"] + "/runs",
            json={
                "configuration": config
                or ok(actor.get(REV + "/" + r["id"] + "/configuration"))[
                    "configuration"
                ]
            },
        )

    def rule(self, scope, selectors, value, unit="mm", **kwargs):
        return self.owner.post(
            self.root + "/rules",
            json=dict(
                scope=scope,
                selectors=selectors,
                source_value=value,
                unit=unit,
                reference="User-defined fixture",
                **kwargs,
            ),
        )

    def edit(self, rule, value, **kwargs):
        return self.owner.post(
            self.root + "/rules/" + rule["rule_id"] + "/versions",
            json=dict(
                previous=rule["id"],
                source_value=value,
                unit="mm",
                reference="User-defined fixture",
                **kwargs,
            ),
        )

    def test_rule_only_and_scope(self):
        a = self.a
        resource = REV + "/" + a["id"]
        compare = REV + "/" + self.b["id"] + "/compare/" + a["id"]
        original = ok(self.viewer.get(compare))["rows"][0]
        self.assertEqual((original["change"], original["delta"]), ("Resolved", 45))
        self.assertTrue(all("provisional" in x for x in original["provenance"]))
        self.assertEqual(ok(self.evaluate(a))["run_id"], a["run_id"])
        stale = self.config(a)
        policy = ok(self.rule("model", [self.m], 10, "cm"), 201)
        self.assertEqual(policy["minimum_mm"], 100)
        ok(self.rule("model", [self.m], 90), 409)
        ok(self.evaluate(a, stale), 409)
        equal = ok(self.evaluate(a))
        self.assertEqual(equal["pairs"][0]["deficit"], 35)
        self.assertEqual(equal["pairs"][0]["evaluation"]["rule"]["unit"], "cm")
        changed = ok(self.edit(policy, 60), 201)
        self.assertEqual(changed["version"], 2)
        ok(self.edit(policy, 70), 409)
        config = self.config(a)
        with ThreadPoolExecutor(2) as pool:
            reports = list(pool.map(lambda _: ok(self.evaluate(a, config)), range(2)))
        after = reports[0]
        self.assertEqual(after, reports[1])
        self.assertEqual(after["pairs"][0]["status"], "clear")
        self.assertEqual(
            after["pairs"][0]["gap"]
            - after["pairs"][0]["evaluation"]["rule"]["minimum_mm"],
            5,
        )
        self.assertEqual(len(ok(self.owner.get(resource + "/runs"))), 3)
        self.assertEqual(ok(self.viewer.get(resource)), a)
        self.assertEqual(
            len([r for r in ok(self.viewer.get(REV))["items"] if r["id"] == a["id"]]), 1
        )
        for run in [a, equal, after]:
            params = {"run_id": run["run_id"]}
            self.assertEqual(
                ok(self.engineer.get(resource + "/evidence", params=params))["pairs"],
                run["pairs"],
            )
            self.assertEqual(
                ok(self.viewer.get(resource, params=params))["pairs"], run["pairs"]
            )
        args = {"run_id": after["run_id"], "base_run_id": a["run_id"]}
        row = ok(self.viewer.get(resource + "/compare/" + a["id"], params=args))[
            "rows"
        ][0]
        self.assertEqual(
            (
                row["change"],
                row["delta"],
                row["previous_minimum"],
                row["current_minimum"],
            ),
            ("Criteria changed", 0, 100, 60),
        )
        for role in [self.viewer, self.reviewer]:
            ok(self.evaluate(a, config, role), 403)
        ok(self.evaluate(a, config, self.outside), 404)
        ok(
            self.engineer.post(
                resource + "/runs", json={"configuration": config, "minimum": 0}
            ),
            422,
        )
        ok(
            self.engineer.post(
                resource + "/runs",
                json={"configuration": config},
                headers={"X-CSRF-Token": ""},
            ),
            403,
        )
        for suffix in ["", "/evidence", "/configuration"]:
            ok(
                self.owner.get(
                    resource + suffix, params={"run_id": self.foreign_rev["run_id"]}
                ),
                404,
            )
        ok(
            self.owner.get(compare, params={"base_run_id": self.foreign_rev["run_id"]}),
            404,
        )
        ok(self.viewer.get(resource + "/evidence", params=args), 403)
        ok(
            self.owner.post(
                self.root
                + "/rules/"
                + self.foreign_rev["pairs"][0]["evaluation"]["rule"]["rule_id"]
                + "/versions",
                json={
                    "previous": policy["id"],
                    "source_value": 1,
                    "unit": "mm",
                    "reference": "fixture",
                },
            ),
            404,
        )
        for user in (self.engineer, self.viewer, self.reviewer):
            ok(
                user.post(
                    self.root + "/rules",
                    json={
                        "scope": "project",
                        "selectors": [],
                        "source_value": 1,
                        "unit": "mm",
                        "reference": "fixture",
                    },
                ),
                403,
            )
        ok(self.rule("model", [self.fm], 1), 404)
        ok(
            self.rule(
                "occurrence",
                [a["parts"][0]["id"], self.foreign_rev["parts"][0]["id"]],
                1,
            ),
            404,
        )
        ok(
            self.rule("occurrence", [a["parts"][0]["id"], self.b["parts"][0]["id"]], 1),
            409,
        )
        ok(self.rule("project", [], 1, "yd"), 422)
        ok(self.rule("class", [], 1), 422)
        ok(self.rule("model", [self.m], -1), 422)
        ok(self.rule("model", [self.m], "NaN"), 422)
        with store.connect(URL) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) AS n FROM findings WHERE revision_id=%s",
                    (a["id"],),
                ).fetchone()["n"],
                3,
            )
            with (
                self.assertRaises(store.psycopg.errors.RaiseException),
                db.transaction(),
            ):
                db.execute(
                    "UPDATE engineering_versions SET active=false WHERE id=%s",
                    (policy["id"],),
                )
        print(
            "Rule comparison",
            row["previous_gap"],
            row["current_gap"],
            row["delta"],
            row["change"],
        )

    def test_z_classification_precedence(self):
        r = ok(upload(self.engineer, self.p, self.new_model()))
        ids = [a["id"] for a in r["parts"]]
        classes = [self.define(), self.define()]
        rule = ok(self.rule("class", classes, 60), 201)
        ok(self.rule("class", classes[::-1], 80), 409)
        config = self.config(r)
        props = [self.event(r, oid, class_id=cid) for oid, cid in zip(ids, classes)]
        self.assertEqual(self.config(r), config)
        unknown = ok(self.evaluate(r))
        self.assertEqual(unknown["pairs"][0]["status"], "incomplete")
        self.assertIsNone(unknown["pairs"][0]["deficit"])
        for e in props:
            ok(self.decision(r, e))
        ok(self.evaluate(r, config), 409)
        classified = ok(self.evaluate(r))
        decision = classified["pairs"][0]["evaluation"]
        self.assertEqual(decision["rule"]["id"], rule["id"])
        self.assertEqual(decision["outcome"], "pass")
        self.assertEqual(len(decision["assignments"]), 2)
        explicit = ok(self.rule("occurrence", ids, 85), 201)
        rerun = ok(self.evaluate(r))
        self.assertEqual(rerun["pairs"][0]["deficit"], 20)
        self.assertEqual(rerun["pairs"][0]["evaluation"]["rule"]["id"], explicit["id"])
        self.assertEqual(ok(self.viewer.get(REV + "/" + r["id"]))["pairs"], r["pairs"])
        self.assertEqual(
            ok(
                self.engineer.get(
                    REV + "/" + r["id"] + "/evidence",
                    params={"run_id": classified["run_id"]},
                )
            ),
            classified,
        )
        ok(self.edit(rule, 60, active=False), 201)

    def test_missing_rule_and_overlap(self):
        p, m = project(self.owner)
        root = f"{PR}/{p}/rules"
        one = ok(upload(self.owner, p, m))
        clash = ok(upload(self.owner, p, m, -5, one["id"]))
        rule = ok(self.owner.get(root))[0]
        payload = {
            "previous": rule["id"],
            "source_value": 0,
            "unit": "mm",
            "reference": "User-defined",
            "contact_allowed": True,
        }
        version = ok(
            self.owner.post(root + "/" + rule["rule_id"] + "/versions", json=payload),
            201,
        )
        hard = ok(self.evaluate(clash, user=self.owner))
        self.assertEqual(hard["pairs"][0]["status"], "clash")
        self.assertGreater(hard["pairs"][0]["overlap"], 0)
        payload.update(previous=version["id"], active=False)
        ok(
            self.owner.post(root + "/" + rule["rule_id"] + "/versions", json=payload),
            201,
        )
        missing = ok(self.evaluate(one, user=self.owner))["pairs"][0]
        self.assertEqual(missing["status"], "incomplete")
        self.assertEqual(missing["evaluation"]["basis"], "No active clearance rule")
        self.assertEqual(
            ok(self.evaluate(clash, user=self.owner))["pairs"][0]["status"], "clash"
        )
