"""B04 acceptance against real protected PostgreSQL projects and CAD."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import cad
import cadquery as cq
import store
from app import create_app
from dashboard import totals
from test_b02 import ok
from test_b03 import REF, X, request
from test_identity import fixture
from test_protected import PR, REV, URL, client, login, new_user


def uid():
    return str(uuid4())


def evidence(name, obj):
    if root := os.getenv("B04_EVIDENCE"):
        (Path(root) / name).write_text(
            obj if isinstance(obj, str) else json.dumps(obj, indent=2), encoding="utf8"
        )


def assembly(parts):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "input.step"
        a = cq.Assembly(name="Assembly")
        for name, solid in parts:
            a.add(solid, name=name)
        a.export(str(path))
        # Exporters allocate process-local counters. Author persistent usage IDs for this fixture.
        return re.sub(
            rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('\d+',\s*'([^']+)'",
            lambda m: b"NEXT_ASSEMBLY_USAGE_OCCURRENCE('" + m[1] + b"','" + m[1] + b"'",
            path.read_bytes(),
        )


def box(x, y=0, z=0, w=20, h=20, d=20):
    return cq.Solid.makeBox(w, h, d, (x, y, z))


@unittest.skipUnless(URL, "Isolated test database needed")
class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError
        cls.api = create_app(url=URL)
        cls.users = {}
        cls.ids = {}
        for role in ["owner", "reviewer", "viewer", "engineer", "outside"]:
            c = cls.enterClassContext(client(cls.api))
            i, _ = new_user(c)
            cls.ids[role] = i
            cls.users[role] = c
        cls.c = cls.users["owner"]
        cls.r = cls.users["reviewer"]
        cls.foreign = ok(
            cls.users["outside"].post(PR, json={"name": "Foreign", "minimum": 50}), 201
        )["id"]

    def setUp(self):
        self.examples = []
        name = "Study <script>alert(1)</script> & " + uid()[:8]
        form = {"name": name, "minimum": 100}
        data = ok(self.c.post(PR, json=form), 201)
        self.p = data["id"]
        self.root = PR + "/" + self.p
        self.examples.append([PR, form, data])
        for role in ("engineer", "reviewer", "viewer"):
            ok(
                self.c.put(
                    self.root + "/members/" + self.ids[role], json={"role": role}
                )
            )
        self.model()

    def tearDown(self):
        evidence(self._testMethodName + ".json", self.examples)

    def model(self):
        f = {"name": uid()}
        row = ok(self.c.post(self.root + "/models", json=f), 201)
        self.m = row["id"]
        self.examples.append([self.root + "/models", f, row])

    def upload(self, raw=65, parent=None, minimum=100, token=None, c=None, code=200):
        if isinstance(raw, int):
            raw = Path(f"samples/gap_{raw}.step").read_bytes()
        data = {
            "project_id": self.p,
            "model_id": self.m,
            "minimum": minimum,
            "request_key": token or uid(),
        }
        if parent:
            data["parent"] = parent
        row = ok(
            (c or self.c).post(REV, data=data, files={"file": ("case.step", raw)}), code
        )
        self.examples.append(
            [REV, data, code, {k: v for k, v in row.items() if k != "parts"}]
        )
        return row.get("id")

    def base(self, key):
        return self.root + "/revisions/" + key

    def bundle(self, key, rerun=False):
        u = self.base(key) + "/validation"
        status = ok(self.c.get(u))
        if rerun:
            f = {"configuration": status["configuration"], "request_key": uid()}
            b = ok(self.c.post(u, json=f))
            self.assertEqual(b, ok(self.c.post(u, json=f)))
            self.examples.append([u, f, b])
        else:
            self.assertFalse(status["stale"])
            b = ok(self.c.get(self.link(status["latest"])))
            self.examples.append([u, status, b])
        return b

    def link(self, b):
        return self.root + "/bundles/" + b

    def compare(self, first, last):
        url = self.link(last["id"]) + "/compare/" + first["id"]
        result = ok(self.c.get(url))
        self.examples.append([url, result])
        return result

    def rule(self, kind, value=0, previous=None):
        f = {
            "kind": kind,
            "scope": "model",
            "selectors": [self.m],
            "source_value": value,
            "unit": "mm",
            "reference": "Test requirement",
            "previous": previous,
        }
        row = ok(self.c.post(self.root + "/path-rules", json=f), 201)
        self.examples.append([self.root + "/path-rules", f, row])
        return row["id"]

    def path(self, key, kind, target, **kwargs):
        f = request(kind, target, **kwargs)
        url = self.base(key) + "/paths"
        row = ok(self.c.post(url, json=f), 201)
        self.examples.append([url, f, row])
        return row["id"]

    def part(self, key, i=0):
        return ok(self.c.get(REV + "/" + key))["parts"][i]["id"]

    def scope(self, active=True):
        body = {
            "model_id": self.m,
            "reviewer": self.ids["reviewer"],
            "active": active,
            "reason": "Isolated test designation only",
        }
        row = ok(self.c.post(self.root + "/designations", json=body), 201)
        self.examples.append(["designation", body, row])

    def decision(
        self, b, action="approve", code=200, c=None, previous=None, token=None
    ):
        url = self.link(b["id"]) + "/decisions"
        f = {
            "request_key": token or uid(),
            "decision": action,
            "previous": previous,
            "reason": "test <script>alert(2)</script>",
        }
        row = ok((c or self.r).post(url, json=f), code)
        self.examples.append([url, f, code, row])
        return row

    def test_T01(self):
        self.assertEqual(len(json.loads((REF / "cases.json").read_text())), 10)
        me = ok(self.c.get("/api/me"))
        self.assertTrue(me.pop("csrf"))
        me.pop("username")
        self.examples.append(["/api/me", me])
        with store.connect(URL) as db:
            self.assertEqual(
                db.execute("select count(*) n from md_migrations").fetchone()["n"],
                len(list(Path("migrations").glob("*.sql"))),
            )

    def test_T02(self):
        a = self.upload()
        first = self.bundle(a)
        b = self.upload(110, a)
        last = self.bundle(b)
        self.assertEqual(first["snapshot"]["static"]["pairs"][0]["deficit"], 35)
        self.assertEqual(last["snapshot"]["static"]["pairs"][0]["gap"] - 100, 10)
        row = self.compare(first, last)["static"]["rows"][0]
        self.assertEqual((row["delta"], row["change"]), (45, "Resolved"))
        self.assertIn("provisional", row["provenance"][0])
        self.assertEqual(
            ok(self.c.get(self.root + "/dashboard", params={"baseline": first["id"]}))[
                "selections"
            ][0]["review"],
            "pending",
        )

    def test_T03(self):
        a = self.upload()
        first = self.bundle(a)
        ok(self.c.patch(self.root, json={"minimum": 60}))
        last = self.bundle(a, True)
        self.assertNotEqual(first["run_id"], last["run_id"])
        row = self.compare(first, last)["static"]["rows"][0]
        self.assertEqual(
            (row["delta"], row["change"], row["current_gap"] - row["current_minimum"]),
            (0, "Criteria changed", 5),
        )
        self.assertEqual(ok(self.c.get(self.link(first["id"]))), first)

    def installation(self):
        ok(self.c.patch(self.root, json={"minimum": 50}))
        self.product, self.obstacle = uid(), uid()
        key = self.upload(
            assembly(
                [(self.product, box(200)), (self.obstacle, box(100, 5, 5, 20, 10, 10))]
            ),
            minimum=50,
        )
        self.policy = self.rule("installation")
        self.path(
            key,
            "installation",
            self.part(key),
            direction=X,
            travel=200,
            from_destination=True,
        )
        return key, self.bundle(key, True)

    def test_T04(self):
        _, b = self.installation()
        m = b["snapshot"]["motions"][0]["obstacles"][0]
        self.assertEqual(
            (m["start_gap_mm"], m["end_gap_mm"], m["contact_interval_mm"]),
            (80, 80, [80, 120]),
        )
        self.assertAlmostEqual(m["swept_overlap_mm3"], 2000, delta=1e-6)
        self.scope()
        self.decision(b, code=409)

    def test_T05(self):
        key, blocked = self.installation()
        new = self.upload(
            assembly(
                [(self.product, box(200)), (self.obstacle, box(100, 30, 5, 20, 10, 10))]
            ),
            key,
            50,
        )
        clear = self.bundle(new)
        (m,) = clear["snapshot"]["motions"]
        self.assertEqual(m["outcome"], "clear")
        self.assertAlmostEqual(m["obstacles"][0]["minimum_gap_mm"], 10)
        self.assertEqual(self.compare(blocked, clear)["paths"][0]["change"], "Resolved")
        self.rule("installation", 15, self.policy)
        failed = self.bundle(new, True)
        self.assertEqual(
            failed["snapshot"]["motions"][0]["obstacles"][0]["deficit_mm"], 5
        )
        row = self.compare(clear, failed)["paths"][0]
        self.assertEqual((row["change"], row["delta"]), ("Criteria changed", 0))
        self.path(
            new,
            "installation",
            None,
            direction=X,
            travel=50,
            from_destination=True,
            previous=m["spec_id"],
        )
        self.assertEqual(
            self.compare(failed, self.bundle(new, True))["paths"][0]["change"],
            "Route changed",
        )

    def test_T06(self):
        for name, kind in [
            ("install_narrow", "installation"),
            ("remove_blocked", "removal"),
            ("remove_clear", "removal"),
            ("service_clear", "maintenance"),
            ("tool_clear", "tool"),
        ]:
            with self.subTest(name=name):
                self.model()
                raw = (REF / "step" / (name + ".step")).read_bytes()
                key = self.upload(raw)
                self.rule(kind)
                params = (
                    {"direction": X, "travel": 90}
                    if kind == "removal"
                    else {"direction": X, "travel": 200, "from_destination": True}
                    if kind == "installation"
                    else {
                        "envelope": {
                            "shape": "box",
                            "origin": [20, 0, 0],
                            "size": [25, 20, 20],
                        }
                    }
                    if kind == "maintenance"
                    else {
                        "envelope": {
                            "shape": "cylinder",
                            "origin": [20, 10, 10],
                            "rotation": [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
                            "radius": 5,
                            "length": 25,
                        }
                    }
                )
                self.path(key, kind, self.part(key), **params)
                check = self.bundle(key, True)["snapshot"]["motions"][0]
                (m,) = [x for x in check["obstacles"] if x["role"] == "obstacle"]
                if name == "install_narrow":
                    self.assertEqual(m["contact_interval_mm"], [72.125, 73.375])
                elif name == "remove_blocked":
                    self.assertAlmostEqual(m["first_contact_mm"], 65)
                else:
                    self.assertAlmostEqual(
                        m["minimum_gap_mm"],
                        {"remove_clear": 20, "service_clear": 6, "tool_clear": 11}[
                            name
                        ],
                    )
                child = self.upload(raw, key)
                self.assertIn(
                    "Unresolved target",
                    self.bundle(child)["snapshot"]["motions"][0]["reason"],
                )

    def test_T07(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "nested.step"
            fixture(path)
            a = self.upload(path.read_bytes())
        target = self.part(a)
        self.rule("removal")
        self.path(a, "removal", target, frame="local", direction=X, travel=15)
        original = self.bundle(a, True)
        b = self.upload(
            assembly([(uid(), box(0)), (uid(), box(70)), (uid(), box(25))]), a
        )
        pending = self.bundle(b)
        self.assertIn("Unresolved", pending["snapshot"]["motions"][0]["reason"])
        self.scope()
        prior = self.decision(pending, "request_changes")
        self.decision(pending, code=409, previous=prior["id"])
        url = self.base(a) + "/events"
        data = {
            "occurrence_id": target,
            "target_revision": b,
            "target_id": self.part(b),
            "reason": "Manual fixture correspondence",
            "source": "Test",
        }
        proposal = ok(self.c.post(url, json=data), 201)
        decision = ok(
            self.r.post(
                url + "/" + proposal["id"] + "/decisions",
                json={"state": "confirmed", "reason": "Test link"},
            )
        )
        self.examples.append([url, data, proposal, decision])
        last = self.bundle(b, True)
        motion = last["snapshot"]["motions"][0]
        self.assertEqual(motion["outcome"], "blocked")
        self.assertEqual(len(motion["obstacles"]), 2)
        self.assertEqual(motion["overlay"]["displacement"], [15, 0, 0])
        self.assertTrue(self.compare(original, last)["static"]["unmatched_before"])
        removed = self.upload(assembly([(uid(), box(300)), (uid(), box(550))]), b)
        orphan = self.bundle(removed)
        self.assertIn("Unresolved", orphan["snapshot"]["motions"][0]["reason"])
        self.assertEqual(self.compare(last, orphan)["paths"][0]["change"], "Incomplete")

    def test_T08(self):
        key = self.upload(-5)
        target = self.part(key)
        self.path(key, "removal", target, direction=X, travel=5)
        self.path(key, "removal", target, direction=X, travel=5, rotation_degrees=15)
        b = self.bundle(key, True)
        self.assertEqual(b["snapshot"]["static"]["pairs"][0]["status"], "clash")
        self.assertEqual(
            {x["state"] for x in b["snapshot"]["checks"]},
            {"failed", "incomplete", "unsupported"},
        )
        self.model()
        a = self.upload(assembly([(uid(), box(0)), (uid(), box(20))]))
        self.assertEqual(self.bundle(a)["snapshot"]["checks"][0]["state"], "review")

    def test_T09(self):
        key = self.upload(110)
        b = self.bundle(key)
        for c in self.users.values():
            self.decision(b, code=404 if c == self.users["outside"] else 403, c=c)
        self.scope()
        self.decision(b, "request_changes")
        first = ok(self.r.get(self.link(b["id"]) + "/decisions"))[0]
        token = uid()
        approved = self.decision(b, previous=first["id"], token=token)
        self.assertEqual(approved, self.decision(b, previous=first["id"], token=token))
        self.assertEqual(approved["actor"], self.ids["reviewer"])
        self.decision(b, "reject", 409, previous=first["id"], token=token)
        with (
            self.assertRaises(store.psycopg.errors.RaiseException),
            store.connect(URL) as db,
        ):
            db.execute(
                """INSERT INTO reviewer_scope(project_id,model_id,reviewer,active,reason,author,membership_event)
             SELECT project_id,model_id,reviewer,active,reason,author,-1 FROM reviewer_scope WHERE id=%s""",
                (approved["designation"],),
            )
        self.scope(False)
        self.decision(b, "reject", 403, previous=approved["id"])
        self.scope()
        ok(self.c.patch(self.root, json={"minimum": 80}))
        self.decision(b, code=409, previous=approved["id"])
        fresh = self.bundle(key, True)
        self.assertEqual(ok(self.r.get(self.link(fresh["id"]) + "/decisions")), [])
        child = self.upload(110, key, 80)
        self.assertFalse(
            ok(self.r.get(self.link(self.bundle(child)["id"]) + "/decisions"))
        )
        self.assertEqual(len(ok(self.r.get(self.link(b["id"]) + "/decisions"))), 2)
        self.assertIn(
            "review.approve",
            [e["action"] for e in ok(self.r.get(self.root + "/audit"))],
        )
        with self.assertRaises(store.psycopg.Error), store.connect(URL) as db:
            db.execute("DELETE FROM review_events WHERE id=%s", (approved["id"],))

    def test_T10(self):
        token = uid()
        key = self.upload(110, token=token)
        self.assertEqual(self.upload(110, token=token), key)
        self.upload(65, token=token, code=409)
        self.scope()
        bundle = self.bundle(key)
        gate = Barrier(2, timeout=30)

        def decide(action):
            gate.wait()
            return self.r.post(
                self.link(bundle["id"]) + "/decisions",
                json={"decision": action, "reason": "race", "request_key": uid()},
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            decisions = sorted(pool.map(decide, ["approve", "reject"]))
            self.assertEqual(decisions, [200, 409])
            # Both requests reach commit after real geometry has finished.
            raw = [
                Path("samples/gap_" + str(g) + ".step").read_bytes() for g in [65, -5]
            ]
            facts = {data: cad.calculate(data, 100) for data in raw}

            def sync(data, minimum):
                gate.wait()
                return facts[data]

            def send(data):
                return self.c.post(
                    REV,
                    data={
                        "project_id": self.p,
                        "model_id": self.m,
                        "parent": key,
                        "minimum": 100,
                        "request_key": uid(),
                    },
                    files={"file": ("race.step", data)},
                )

            with patch("cad.calculate", side_effect=sync):
                responses = list(pool.map(send, raw))
        codes = sorted(r.status_code for r in responses)
        self.assertEqual(codes, [200, 409])
        child = next(r.json()["id"] for r in responses if r.status_code == 200)
        self.assertEqual(ok(self.c.get(self.root + "/dashboard"))["revisions"], 2)
        self.rule("removal")
        self.path(child, "removal", self.part(child), direction=X, travel=30)
        u = self.base(child) + "/validation"
        body = {
            "request_key": uid(),
            "configuration": ok(self.c.get(u))["configuration"],
        }

        def revoke(*args):
            ok(self.c.delete(self.root + "/members/" + self.ids["engineer"]), 204)
            return {"reason": "suspended"}

        with patch("paths.worker", side_effect=revoke):
            ok(self.users["engineer"].post(u, json=body), 404)

        def late(*args):
            ok(self.c.patch(self.root, json={"minimum": 85}))
            return {"reason": "interrupted", "retryable": True}

        with patch("paths.worker", side_effect=late):
            ok(self.c.post(u, json=body), 409)
        self.assertTrue(ok(self.c.get(u))["stale"])
        with patch(
            "paths.subprocess.run", side_effect=subprocess.TimeoutExpired("CAD", 90)
        ):
            failed = self.bundle(child, True)
        self.assertTrue(failed["retryable"])
        final = self.bundle(child, True)
        self.assertFalse(final["retryable"])
        self.assertEqual(final["id"], self.bundle(child, True)["id"])
        self.examples.append(
            {
                "competing_uploads": codes,
                "decisions": decisions,
                "late": 409,
                "revoked": 404,
            }
        )

    def test_T11(self):
        url = self.root + "/dashboard"
        self.assertIsNone(ok(self.c.get(url))["counts"]["pass_rate"])
        key = self.upload(110)
        target = self.part(key)
        self.path(key, "maintenance", target)
        self.bundle(key, True)
        partial = ok(self.c.get(url))
        self.assertEqual(partial["counts"]["pass_rate"], 100)
        self.assertFalse(partial["counts"]["complete"])
        self.rule("removal")
        self.path(key, "removal", target, direction=X, travel=12)
        self.path(key, "removal", target, direction=X, travel=150)
        self.bundle(key, True)
        data = ok(self.c.get(url))
        counts = data["counts"]
        self.assertEqual(counts["states"], {"passed": 2, "failed": 1, "incomplete": 1})
        self.assertAlmostEqual(counts["pass_rate"], 200 / 3)
        self.assertEqual(counts["binary_denominator"], 3)
        self.model()
        new = self.upload(
            assembly([(uid(), box(0)), (uid(), box(150)), (uid(), box(350))])
        )
        self.rule("removal")
        self.path(new, "removal", self.part(new), direction=X, travel=5)
        self.bundle(new, True)
        historical = ok(self.c.get(url, params={"revision": new}))
        self.assertEqual(historical["counts"]["checks"], 4)
        self.assertEqual(historical["counts"]["obstacle_rows"], 2)
        self.examples.extend([partial, data, historical])

    def test_T12(self):
        key, b = self.installation()
        self.scope()
        u = self.link(b["id"])
        report = u + "/report?decision_version="
        pending = self.c.get(report + "0")
        self.assertEqual(pending.status_code, 200)
        self.assertIn("text/html", pending.headers["content-type"])
        self.assertIn("attachment", pending.headers["content-disposition"])
        self.assertIn("no-store", pending.headers["cache-control"])
        event = self.decision(b, "request_changes")
        doc = self.r.get(report + "1")
        self.assertIn("&lt;script&gt;", doc.text)
        self.assertNotIn("<script>", doc.text)
        for value in [
            b["run_id"],
            b["snapshot"]["motions"][0]["id"],
            event["id"],
            b["snapshot"]["static"]["digest"],
            "swept overlap mm3",
            "first contact mm",
        ]:
            self.assertIn(value, doc.text)
        self.decision(b, "reject", previous=event["id"])
        ok(self.c.patch(self.root, json={"minimum": 49}))
        self.assertEqual(doc.content, self.c.get(report + "1").content)
        self.assertEqual(pending.content, self.c.get(report + "0").content)
        for role, c in self.users.items():
            export = 404 if role == "outside" else 403 if role == "viewer" else 200
            source = (
                404
                if role == "outside"
                else 200
                if role in ("owner", "engineer")
                else 403
            )
            self.assertEqual(c.get(report + "1").status_code, export)
            self.assertEqual(c.get(REV + "/" + key + "/evidence").status_code, export)
            self.assertEqual(c.get(REV + "/" + key + "/source").status_code, source)
            self.examples.append([role, export, source])
        outsider = self.users["outside"]
        ok(outsider.get(self.root + "/dashboard"), 404)
        ok(
            outsider.get(
                PR + "/" + self.foreign + "/dashboard", params={"baseline": b["id"]}
            ),
            404,
        )
        ok(
            outsider.get(
                u.replace(self.p, self.foreign) + "/report?decision_version=0"
            ),
            404,
        )
        ok(self.r.get(report + "3"), 404)
        evidence("sample.html", doc.text)
        self.examples.append([report + "1", dict(doc.headers)])

    def test_T13(self):
        b = self.bundle(self.upload(110))
        self.scope()
        with patch(
            "socket.create_connection", side_effect=AssertionError("Network call")
        ):
            data = ok(self.r.get(self.link(b["id"]) + "/advice"))
        self.assertEqual(data["status"], "disabled")
        self.assertEqual(data["facts"][0]["gap_mm"], 110)
        self.assertNotIn("recommendations", data)
        self.decision(b)
        self.assertEqual(
            self.r.get(self.link(b["id"]) + "/report?decision_version=1").status_code,
            200,
        )
        self.examples.append(data)

    def test_T14(self):
        with store.connect(URL) as db:
            ids = db.execute("SELECT name FROM md_migrations ORDER BY name").fetchall()
            self.assertEqual([r["name"][:3] for r in ids[-3:]], ["008", "009", "010"])
        store.migrate(URL)
        with store.connect(URL) as db:
            self.assertEqual(
                db.execute("SELECT name FROM md_migrations ORDER BY name").fetchall(),
                ids,
            )

    def test_T15(self):
        schema = self.api.openapi()
        for path, ops in schema["paths"].items():
            if path != "/api/login":
                self.assertTrue(all(op["security"] for op in ops.values()))
        with client(create_app("demo")) as demo:
            self.assertEqual(demo.get(self.root + "/dashboard").status_code, 404)
        with client(self.api) as c:
            user, creds = new_user(c)
            ok(c.post("/api/logout"), 204)
            reply = login(c, creds).json()
            self.assertEqual(reply["id"], user)
            self.assertEqual(ok(c.get("/api/me")), reply)
            self.examples.append(
                [
                    "/api/login",
                    {"username": "<redacted>", "password": "<redacted>"},
                    {"id": user, "username": "<redacted>", "csrf": "<redacted>"},
                ]
            )


class Boundaries(unittest.TestCase):
    def test_count(self):
        self.assertIsNone(totals([]).pass_rate)
        self.assertFalse(totals([]).complete)

    def test_escape(self):
        from reports import table

        self.assertNotIn("<img", table({"label": "<img src=x>"}))
