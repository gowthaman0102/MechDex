"""Run write and read in separate processes. Supply an ephemeral test password via stdin."""

import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import os

os.chdir(ROOT / "backend")
import access
import store
from app import create_app
from test_protected import REV, URL, client, login, project, upload

mode, path = sys.argv[1], Path(sys.argv[2])
if mode not in ("write", "read") or not URL:
    raise RuntimeError("Specify write/read, absolute state path and MECHDEX_TEST_URL")
with store.connect(URL) as db:
    if not db.info.dbname.endswith("_test"):
        raise RuntimeError("Use an isolated _test database")
password = sys.stdin.readline().strip()
with client(create_app(url=URL)) as c:
    if mode == "write":
        assert not path.exists()
        username = "restart_" + uuid4().hex
        credentials = {"username": username, "password": password}
        with store.connect(URL) as db:
            access.provision(db, access.Credentials(**credentials))
        login(c, credentials)
        p, m = project(c)
        a = upload(c, p, m).json()
        b = upload(c, p, m, 110, a["id"]).json()
        assert a["pairs"][0]["deficit"] == 35 and b["pairs"][0]["gap"] == 110
        resource = REV + "/" + a["id"]
        created = c.post(
            f"/api/projects/{p}/rules",
            json={
                "scope": "model",
                "selectors": [m],
                "source_value": 60,
                "unit": "mm",
                "reference": "User-defined restart fixture",
            },
        )
        assert created.status_code == 201
        config = c.get(resource + "/configuration").json()
        evaluation = c.post(
            resource + "/runs", json={"configuration": config["configuration"]}
        )
        assert evaluation.status_code == 200
        second = evaluation.json()
        assert second["pairs"][0]["status"] == "clear"
        assert second["run_id"] != a["run_id"]
        route = f"/api/projects/{p}/revisions/{a['id']}"
        target = min(a["parts"], key=lambda o: o["center"][0])["id"]
        assert (
            c.post(
                f"/api/projects/{p}/path-rules",
                json={
                    "kind": "removal",
                    "scope": "project",
                    "selectors": [],
                    "source_value": 0,
                    "unit": "mm",
                    "reference": "restart",
                },
            ).status_code
            == 201
        )
        spec = c.post(
            route + "/paths",
            json={
                "kind": "removal",
                "target_id": target,
                "unit": "mm",
                "frame": "world",
                "direction": [1, 0, 0],
                "travel": 90,
                "reference": "restart",
            },
        ).json()
        endpoint = route + "/paths/" + spec["id"]
        signature = c.get(endpoint).json()["configuration"]
        motion = c.post(
            endpoint + "/evaluations", json={"configuration": signature}
        ).json()
        assert motion["outcome"] == "blocked", motion.get("reason")
        with path.open("x") as f:
            json.dump([username, a, b, second, config, motion], f)
        print("PASS protected write R01 and R02")
    else:
        username, a, b, second, config, motion = json.loads(path.read_text())
        login(c, {"username": username, "password": password})
        route = f"/api/projects/{motion['project_id']}/revisions/{a['id']}"
        assert c.get(route + "/path-results/" + motion["id"]).json() == motion
        print(
            "PASS exact B03 blocked result after restart",
            motion["id"],
            motion["obstacles"][0]["first_contact_mm"],
        )
        for result in (a, b):
            base = REV + "/" + result["id"]
            assert c.get(base).json() == result
            assert (
                c.get(base + "/source").content
                == (Path("samples") / result["filename"]).read_bytes()
            )
            assert c.get(base + "/evidence").json()["pairs"] == result["pairs"]
            assert result["review_state"] == "Pending review"
        resource = REV + "/" + a["id"]
        params = {"run_id": second["run_id"]}
        assert c.get(resource + "/evidence", params=params).json() == second
        assert c.get(resource + "/configuration", params=params).json() == config
        assert len(c.get(resource + "/runs").json()) == 2
        replay = c.post(
            resource + "/runs", json={"configuration": config["configuration"]}
        )
        assert replay.json() == second
        row = c.get(resource + "/compare/" + a["id"], params=params).json()["rows"][0]
        assert row["change"] == "Criteria changed" and row["delta"] == 0
        print(
            "Rule-only",
            json.dumps(
                {
                    k: row[k]
                    for k in (
                        "previous_gap",
                        "current_gap",
                        "previous_minimum",
                        "current_minimum",
                        "change",
                        "delta",
                        "provenance",
                    )
                }
            ),
        )
        for result in [a, b, second]:
            pair = result["pairs"][0]
            proof = pair["evaluation"]
            print(
                "Evidence",
                json.dumps(
                    {
                        "revision": result["number"],
                        "gap": pair["gap"],
                        "points": pair["points"],
                        "status": pair["status"],
                        "deficit": pair["deficit"],
                        "minimum": proof["rule"]["minimum_mm"],
                        "basis": proof["basis"],
                        "outcome": proof["outcome"],
                        "review": result["review_state"],
                    }
                ),
            )
        comparison = c.get(REV + "/" + b["id"] + "/compare/" + a["id"]).json()
        assert len(comparison["rows"]) == 1
        row = comparison["rows"][0]
        assert row["change"] == "Resolved" and row["delta"] == 45
        print(
            "Revision change",
            json.dumps(
                {
                    k: row[k]
                    for k in (
                        "previous_gap",
                        "current_gap",
                        "previous_minimum",
                        "current_minimum",
                        "change",
                        "delta",
                        "provenance",
                    )
                }
            ),
        )
        print(
            "PASS protected re-login, exact records, bytes, evidence, pending review, 45 mm resolved"
        )
    assert c.post("/api/logout").status_code == 204
