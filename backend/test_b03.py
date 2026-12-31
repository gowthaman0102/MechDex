"""Real STEP uploads, protected sessions and PostgreSQL history."""

import json
import math
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import cadquery as cq
import store
from app import create_app
from test_b02 import ok
from test_identity import fixture
from test_protected import PR, REV, URL, client, new_user, project

REF = Path("../tests/B03_Reference")
X = [1, 0, 0]
CYL = [[0, 0, 1], [1, 0, 0], [0, 1, 0]]


def request(kind, target, **kw):
    return {
        "kind": kind,
        "target_id": target,
        "frame": "world",
        "unit": "mm",
        "reference": "Fixture drawing",
    } | kw


def mount(target, oid, phase, x):
    return {
        "target_id": target,
        "obstacle_id": oid,
        "phase": phase,
        "normal": X,
        "point_mm": [x, 0, 0],
    }


def save(name, content):
    if folder := os.getenv("B03_EVIDENCE"):
        (Path(folder) / name).write_text(json.dumps(content, indent=2), encoding="utf8")


@unittest.skipUnless(URL, "Requires test PostgreSQL")
class Paths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError
        cls.api = create_app(url=URL)
        cls.c = cls.enterClassContext(client(cls.api))
        new_user(cls.c)
        cls.p, _ = project(cls.c)
        cls.root = PR + "/" + cls.p
        ok(cls.c.patch(cls.root, json={"minimum": 50}))

    def load(self, raw):
        model = ok(self.c.post(self.root + "/models", json={"name": uuid4().hex}), 201)[
            "id"
        ]
        r = ok(
            self.c.post(
                REV,
                data={"project_id": self.p, "model_id": model, "minimum": 50},
                files={"file": (uuid4().hex + ".step", raw)},
            )
        )
        self.base = self.root + "/revisions/" + r["id"]
        self.model = model
        self.rev = r
        self.assertEqual(ok(self.c.get(self.base + "/path-results")), [])
        return r["parts"]

    def generated(self, *solids):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "generated.step"
            if solids:
                cq.Compound.makeCompound(solids).exportStep(str(path))
            else:
                fixture(path)
            return self.load(path.read_bytes())

    def policy(self, kind, value=0, interfaces=None, **kw):
        self.rule = {
            "scope": "model",
            "selectors": [self.model],
            "kind": kind,
            "source_value": value,
            "unit": "mm",
            "reference": "Fixture policy",
            "interfaces": interfaces or [],
            "contact_allowed": bool(interfaces),
        } | kw
        return ok(self.c.post(self.root + "/path-rules", json=self.rule), 201)["id"]

    def define(self, body, c=None):
        c = c or self.c
        path = self.base + "/paths"
        spec = ok(c.post(path, json=body), 201)
        url = path + "/" + spec["id"]
        return url + "/evaluations", {"configuration": ok(c.get(url))["configuration"]}

    def run_path(self, body):
        u, b = self.define(body)
        row = ok(self.c.post(u, json=b))
        self.assertEqual(row, ok(self.c.get(self.base + "/path-results/" + row["id"])))
        return row

    def test_reference(self):
        evidence = []
        for case in json.loads((REF / "cases.json").read_text()):
            with self.subTest(case=case["file"]):
                parts = self.load((REF / case["file"]).read_bytes())

                def identify(key, parts=parts, case=case):
                    (oid,) = [
                        p["id"]
                        for p in parts
                        if math.dist(p["center"], case[key + "_centroid_mm"]) < 1e-6
                    ]
                    return oid

                target, obstacle = identify("target"), identify("obstacle")
                inputs = case["inputs"]
                kind = inputs["kind"]
                if kind == "service":
                    kind = "maintenance"
                body = request(kind, target)
                interfaces = []
                if "envelope" in inputs:
                    interfaces = [mount(target, target, "static", 20)]
                    e = inputs["envelope"]
                    body["envelope"] = (
                        {
                            "shape": "box",
                            "origin": e["min_corner_mm"],
                            "size": e["size_mm"],
                        }
                        if e["shape"] == "box"
                        else {
                            "shape": "cylinder",
                            "origin": e["base_mm"],
                            "radius": e["radius_mm"],
                            "length": e["length_mm"],
                            "rotation": CYL,
                        }
                    )
                else:
                    body.update(
                        direction=inputs["direction"], travel=inputs["travel_mm"]
                    )
                    if kind == "installation":
                        body["start_offset"] = inputs[
                            "start_translation_from_stored_mm"
                        ]
                rule = self.policy(kind, interfaces=interfaces)
                result = self.run_path(body)
                self.assertIsNone(result["reason"], result["reason"])
                (m,) = [r for r in result["obstacles"] if r["obstacle_id"] == obstacle]
                print(
                    case["file"],
                    result["outcome"],
                    m["minimum_gap_mm"],
                    m["swept_overlap_mm3"],
                    m["contact_interval_mm"],
                )
                expected = case["expected"]
                self.assertEqual(
                    result["outcome"],
                    "review" if expected["state"] == "contact" else expected["state"],
                )
                for k, v in expected.items():
                    if k == "state":
                        continue
                    if k == "positive_overlap_open_interval_mm":
                        self.assertEqual(m["geometric"], "clash")
                        for a, b in zip(m["contact_interval_mm"], v, strict=True):
                            self.assertAlmostEqual(a, b, delta=1e-6)
                    else:
                        self.assertAlmostEqual(
                            m[
                                "first_contact_mm"
                                if k == "first_contact_travel_mm"
                                else k
                            ],
                            v,
                            delta=1e-6,
                        )
                item = {
                    "file": case["file"],
                    "expected": expected,
                    "request": body,
                    "static_gap": self.rev["pairs"][0]["gap"],
                    "static_status": self.rev["pairs"][0]["status"],
                    "result": result,
                }
                if case["file"].endswith("install_blocked.step"):
                    self.assertEqual(item["static_status"], "clear")
                    self.assertGreater(m["start_gap_mm"], 50)
                if case["file"].endswith("install_corrected.step"):
                    self.policy(kind, 15, previous=rule)
                    second = self.run_path(body)
                    self.assertEqual(second["spec_id"], result["spec_id"])
                    self.assertEqual(second["outcome"], "blocked")
                    self.assertAlmostEqual(second["obstacles"][0]["deficit_mm"], 5)
                    self.assertEqual(
                        result,
                        ok(self.c.get(self.base + "/path-results/" + result["id"])),
                    )
                    item["changed_policy"] = second
                evidence.append(item)
                save("application.json", evidence)
        self.assertEqual(len(evidence), 10)

    def test_local_world_reverse_and_versions(self):
        a, b = sorted(self.generated(), key=lambda x: x["center"][1])
        self.policy("removal")
        local = request(
            "removal",
            a["id"],
            frame="local",
            unit="m",
            direction=[4, 0, 0],
            travel=0.012,
        )
        first = self.run_path(local)
        self.assertEqual(first["outcome"], "blocked")
        self.assertAlmostEqual(first["obstacles"][0]["first_contact_mm"], 10)
        self.assertEqual(first["obstacles"][0]["obstacle_id"], b["id"])
        world = local | {
            "frame": "world",
            "unit": "mm",
            "direction": [0, 1, 0],
            "travel": 12,
            "previous": first["spec_id"],
        }
        second = self.run_path(world)
        self.assertEqual(second["outcome"], "blocked")
        self.assertAlmostEqual(second["obstacles"][0]["first_contact_mm"], 10)
        self.assertEqual(
            ok(self.c.get(self.base + "/paths/" + first["spec_id"]), 409)["detail"],
            "Superseded specification",
        )
        third = self.run_path(
            world
            | {"previous": second["spec_id"], "direction": [0, -2, 0], "travel": 14}
        )
        self.assertEqual(third["outcome"], "clear")
        self.assertAlmostEqual(third["obstacles"][0]["minimum_gap_mm"], 10)
        self.assertEqual(
            first, ok(self.c.get(self.base + "/path-results/" + first["id"]))
        )
        self.assertEqual(
            len(
                ok(
                    self.c.get(
                        self.base + "/path-results",
                        params={"run_id": self.rev["run_id"]},
                    )
                )
            ),
            3,
        )
        self.policy("tool")
        tool = request(
            "tool",
            a["id"],
            frame="local",
            envelope={
                "shape": "cylinder",
                "radius": 0.8,
                "length": 2,
                "origin": [3, 2, 3],
                "rotation": CYL,
            },
            direction=X,
            travel=10,
        )
        stroke = self.run_path(tool)
        self.assertEqual(stroke["outcome"], "blocked")
        save("transforms.json", [first, second, third, stroke])

    def test_start_permission_later_blocker(self):
        parts = sorted(
            self.generated(
                *(cq.Solid.makeBox(3, 7, 6, (x, 0, 0)) for x in [-3, 0, 13])
            ),
            key=lambda p: p["center"][0],
        )
        left, target, right = [p["id"] for p in parts]
        interfaces = [mount(target, left, "start", 0)]
        prev = self.policy("removal", interfaces=interfaces)
        body = request("removal", target, direction=X, travel=26)
        result = self.run_path(body)
        rows = {r["obstacle_id"]: r for r in result["obstacles"]}
        self.assertTrue(rows[left]["permitted_interface"])
        self.assertEqual(rows[left]["outcome"], "clear")
        self.assertEqual(rows[right]["outcome"], "blocked")
        self.assertEqual(rows[right]["contact_interval_mm"], [10, 16])
        self.policy("removal", 0.01, interfaces, previous=prev)
        updated = self.run_path(body)
        self.assertTrue(all(r["outcome"] == "blocked" for r in updated["obstacles"]))
        save("contacts.json", [result, updated])

    def test_aabb_and_unsupported(self):
        # Axial stroke. Circular cross sections are apart despite overlapping XY ranges.
        parts = sorted(
            self.generated(
                cq.Solid.makeCylinder(5, 9), cq.Solid.makeCylinder(5, 9, (8, 8, 0))
            ),
            key=lambda p: p["center"][0],
        )
        self.policy("removal")
        body = request("removal", parts[0]["id"], direction=[0, 0, -1], travel=17)
        result = self.run_path(body)
        self.assertEqual(result["outcome"], "clear")
        self.assertAlmostEqual(
            result["obstacles"][0]["minimum_gap_mm"], math.hypot(8, 8) - 10
        )
        save("disjoint.json", result)
        for edit in [
            {"frame": "local"},
            {"direction": X},
            {"rotation_degrees": 3},
            {"trajectory": "curved"},
            {"target_id": None},
            {"travel": None},
        ]:
            with self.subTest(edit=edit):
                self.assertEqual(self.run_path(body | edit)["outcome"], "incomplete")
        self.assertEqual(
            self.run_path(request("maintenance", parts[0]["id"]))["outcome"],
            "incomplete",
        )
        sphere = min(
            self.generated(
                cq.Solid.makeSphere(4), cq.Solid.makeBox(1, 2, 3, (12, 0, 0))
            ),
            key=lambda p: p["center"][0],
        )
        self.policy("removal")
        self.assertEqual(
            self.run_path(body | {"target_id": sphere["id"]})["outcome"], "incomplete"
        )

    def test_malformed(self):
        wrong = self.generated()[0]["id"]
        target = self.generated()[0]["id"]
        body = request(
            "installation", target, direction=X, travel=12, from_destination=True
        )
        path = self.base + "/paths"
        for edit in [
            {"direction": [0, 0, 0]},
            {"travel": 0},
            {"travel": "NaN"},
            {"unit": "ft"},
            {"start_offset": X},
            {"obstacles": []},
            {
                "kind": "tool",
                "from_destination": False,
                "envelope": {"shape": "box", "origin": X, "size": [1, -1, 2]},
            },
            {
                "kind": "tool",
                "from_destination": False,
                "envelope": {
                    "shape": "box",
                    "origin": X,
                    "size": X,
                    "rotation": [X, X, X],
                },
            },
        ]:
            ok(self.c.post(path, json=body | edit), 422)
        ok(
            self.c.post(
                path,
                content=json.dumps(body | {"travel": float("inf")}),
                headers={"Content-Type": "application/json"},
            ),
            422,
        )
        ok(self.c.post(path, json=body | {"target_id": wrong}), 404)
        self.assertEqual(ok(self.c.get(path)), [])

    def test_retry_and_history(self):
        a, b = sorted(self.generated(), key=lambda p: p["center"][1])
        body = request("removal", a["id"], direction=[0, 1, 0], travel=6)
        absent = self.run_path(body)
        self.assertEqual(absent["outcome"], "incomplete")
        self.assertIsNone(absent["obstacles"][0]["deficit_mm"])
        self.policy("removal", 7)
        self.policy(
            "removal",
            4.0001,
            scope="occurrence",
            selectors=[a["id"], b["id"]],
            tolerance_mm=0.0002,
        )
        u, data = self.define(body)
        for exc in [
            subprocess.TimeoutExpired("cad", 90),
            subprocess.CalledProcessError(1, "cad"),
        ]:
            with patch("paths.subprocess.run", side_effect=exc):
                failed = ok(self.c.post(u, json=data))
            self.assertTrue(failed["retryable"])
            self.assertEqual(failed["outcome"], "incomplete")
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: self.c.post(u, json=data), range(2)))
        self.assertIn(200, [r.status_code for r in responses])
        self.assertTrue(all(r.status_code in (200, 409) for r in responses))
        good = ok(self.c.post(u, json=data))
        self.assertEqual(good["outcome"], "clear")
        self.assertEqual(len(ok(self.c.get(self.base + "/path-results"))), 4)
        with self.assertRaises(store.psycopg.Error), store.connect(URL) as db:
            db.execute(
                "UPDATE path_results SET outcome='clear' WHERE id=%s", (good["id"],)
            )
        self.assertEqual(
            failed, ok(self.c.get(self.base + "/path-results/" + failed["id"]))
        )
        save("retry.json", [absent, failed, good])

    def test_authorization_and_stale(self):
        a = self.generated()[0]["id"]
        body = request("removal", a, direction=[0, 1, 0], travel=5)
        rule = self.policy("removal")
        users = {}
        for role in ["engineer", "reviewer", "viewer", "outside"]:
            c = self.enterContext(client(self.api))
            uid, _ = new_user(c)
            users[role] = c
            if role != "outside":
                ok(self.c.put(self.root + "/members/" + uid, json={"role": role}))
            if role == "engineer":
                engineer_id = uid
            ok(
                c.post(self.root + "/path-rules", json=self.rule),
                404 if role == "outside" else 403,
            )
        engineer = users["engineer"]
        u, data = self.define(body, engineer)
        ok(engineer.post(u, json=data, headers={"X-CSRF-Token": "bad"}), 403)
        with client(self.api) as anon:
            ok(anon.get(self.base + "/paths"), 401)
        row = ok(engineer.post(u, json=data))
        resource = self.base + "/path-results/" + row["id"]
        for role, c in users.items():
            code = 404 if role == "outside" else 200
            ok(c.get(resource), code)
            ok(c.get(resource + "/evidence"), 403 if role == "viewer" else code)
            if role != "engineer":
                ok(c.post(u, json=data), 403 if role != "outside" else 404)
                ok(
                    c.post(self.base + "/paths", json=body),
                    403 if role != "outside" else 404,
                )
        self.policy("removal", 1, previous=rule)
        ok(engineer.post(u, json=data), 409)
        u, data = self.define(body)

        def revoke(*args):
            ok(self.c.delete(self.root + "/members/" + engineer_id), 204)
            return {"reason": "simulated"}

        with patch("paths.worker", side_effect=revoke):
            ok(engineer.post(u, json=data), 404)

        def supersede(*args):
            ok(
                self.c.post(
                    self.base + "/paths",
                    json=body | {"previous": row["spec_id"], "travel": 9},
                ),
                201,
            )
            return {"reason": "simulated"}

        with patch("paths.worker", side_effect=supersede):
            ok(self.c.post(u, json=data), 409)
        self.assertEqual(len(ok(self.c.get(self.base + "/path-results"))), 1)

    def test_identity_guard(self):
        from motion_kernel import Unsupported, calculate

        parts = self.generated()
        url, _ = self.define(
            request("removal", parts[0]["id"], direction=[0, 1, 0], travel=8)
        )
        data = ok(self.c.get(url.removesuffix("/evaluations")))["inputs"]
        raw = self.c.get(REV + "/" + self.rev["id"] + "/source").content
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "proof.step"
            path.write_bytes(raw)
            records = data["occurrences"]
            records[parts[1]["id"]] = records[parts[0]["id"]]
            with self.assertRaisesRegex(Unsupported, "Ambiguous"):
                calculate(data, path)
            records[parts[0]["id"]]["trace"]["solid_count"] = 2
            with self.assertRaisesRegex(Unsupported, "multi-solid"):
                calculate(data, path)

    def test_rotated_installation(self):
        def shape(x, length):
            return (
                cq.Solid.makeBox(length, 4, 8, (x, 0, 0))
                .rotate((0, 0, 0), (0, 0, 1), 37)
                .translate((28, -3, 5))
            )

        parts = sorted(
            self.generated(shape(0, 6), shape(19, 2)), key=lambda p: p["center"][0]
        )
        self.policy("installation")
        angle = math.radians(37)
        body = request(
            "installation",
            parts[0]["id"],
            direction=[-math.cos(angle), -math.sin(angle), 0],
            travel=43,
            from_destination=True,
        )
        result = self.run_path(body)
        self.assertEqual(result["outcome"], "blocked")
        row = result["obstacles"][0]
        for t, expected in zip(row["contact_interval_mm"], [22, 30], strict=True):
            self.assertAlmostEqual(t, expected, delta=1e-6)
        self.assertAlmostEqual(row["swept_overlap_mm3"], 64, delta=1e-6)
        save("rotated.json", result)

    def test_wrong_interface_and_intrusion(self):
        parts = sorted(
            self.generated(
                cq.Solid.makeBox(7, 6, 5), cq.Solid.makeBox(2, 2, 2, (35, 0, 0))
            ),
            key=lambda p: p["center"][0],
        )
        target = parts[0]["id"]
        wrong = self.policy(
            "maintenance", interfaces=[mount(target, target, "static", 6)]
        )
        envelope = {"shape": "box", "size": [8, 5, 4], "origin": [7, 0, 0]}
        body = request("maintenance", target, envelope=envelope)
        self.assertEqual(self.run_path(body)["outcome"], "review")
        self.policy(
            "maintenance",
            interfaces=[mount(target, target, "static", 7)],
            previous=wrong,
        )
        self.assertEqual(self.run_path(body)["outcome"], "clear")
        envelope["origin"][0] = 6
        clash = self.run_path(body)
        self.assertEqual(clash["outcome"], "blocked")
        self.assertAlmostEqual(
            max(m["swept_overlap_mm3"] for m in clash["obstacles"]), 20
        )
