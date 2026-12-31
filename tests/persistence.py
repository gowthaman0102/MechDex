"""Two independent invocations, with a database restart between them.
Use an isolated test database. Keeps test revisions for inspection."""

import hashlib
import json
import os
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

os.environ["MECHDEX_MODE"] = "demo"
os.environ["MECHDEX_DEMO_URL"] = os.environ["MECHDEX_TEST_URL"]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import app

mode, state = sys.argv[1], Path(sys.argv[2])
with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:

    def post(gap, proj, parent="", minimum=100, code=200):
        name = f"gap_{gap}.step"
        raw = c.get("/samples/" + name).content
        r = c.post(
            "/api/revisions",
            data={
                "project": proj,
                "model": "Cover",
                "minimum": minimum,
                "parent": parent,
            },
            files={"file": (name, raw)},
        )
        assert r.status_code == code, (r.status_code, r.text[:260])
        return r.json()

    def get(path, code=200):
        r = c.get("/api/revisions/" + path)
        assert r.status_code == code, r.text[:300]
        return r.json()

    if mode == "write":
        assert not state.exists(), "Choose a fresh state filename."
        project = "Verification " + str(uuid.uuid4())
        a = post(65, project)
        b = post(110, project, a["id"])
        assert b["parent_id"] == a["id"] and b["number"] == 2
        assert a["rule_id"] == b["rule_id"]
        assert (
            a["pairs"][0]["deficit"] == 35 and b["pairs"][0]["gap"] - b["minimum"] == 10
        )
        assert b["id"] == post(110, project, a["id"])["id"]
        post(-5, project, a["id"], code=409)
        assert (
            len(
                [
                    h
                    for h in c.get("/api/revisions").json()["items"]
                    if h["project"] == project
                ]
            )
            == 2
        )
        d = post(-5, project + " other")
        print("Overlap volume (mm^3)", d["pairs"][0]["overlap"])
        assert d["pairs"][0]["overlap"] > 0 and d["pairs"][0]["status"] == "clash"
        get(b["id"] + "/compare/" + d["id"], 409)
        get(a["id"] + "/compare/" + b["id"], 409)
        post(110, " ", code=422)
        post(65, project, b["id"], -5, 422)
        bad = c.post(
            "/api/revisions",
            data={"project": project, "model": "Cover", "minimum": 100},
            files={"file": ("big.stp", b"A" * 5000001)},
        )
        assert bad.status_code == 413
        state.write_text(json.dumps([a, b]))
        print(
            "PASS saved two revisions, retry, stale write, scope, input rejection, overlap and lineage"
        )
    elif mode == "read":
        a, b = json.loads(state.read_text())
        for d in [a, b]:
            key = d["id"]
            assert get(key) == d
            raw = c.get("/api/revisions/" + key + "/source").content
            assert raw == c.get("/samples/" + d["filename"]).content
            assert hashlib.sha256(raw).hexdigest() == d["digest"]
            evidence = get(key + "/evidence")
            assert evidence["pairs"] == d["pairs"] and "v" not in evidence["parts"][0]
            pair = evidence["pairs"][0]
            assert (
                pair["left_id"] == d["parts"][pair["a"]]["id"]
                and pair["right_id"] == d["parts"][pair["b"]]["id"]
            )
            assert d["review_state"] == "Pending review" and len(d["unchecked"]) == 4
        result = get(b["id"] + "/compare/" + a["id"])
        row = result["rows"][0]
        assert row["change"] == "Resolved" and row["delta"] == 45
        print(
            "PASS reopened identical records including meshes, source bytes, evidence, digests and pending state"
        )
        print("Comparison", result)
    else:
        raise ValueError("Use write or read")
