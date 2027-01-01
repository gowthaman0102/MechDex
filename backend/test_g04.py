"""G04 engineering deliverables, drawing check, BOM/quantities, alternatives, and security tests."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import ai_provider
import cadquery as cq
import ezdxf
import store
from app import create_app
from test_b02 import ok
from test_b04 import assembly, box
from test_protected import PR, REV, URL, client, new_user


def _step_bytes_box_pair(gap_x: float = 65.0) -> bytes:
    b1 = cq.Solid.makeBox(40.0, 60.0, 45.0, (0.0, 0.0, 0.0))
    b2 = cq.Solid.makeBox(200.0 - gap_x, 60.0, 45.0, (40.0 + gap_x, 0.0, 0.0))
    return assembly([("Bracket_Base", b1), ("Bracket_Cover", b2)])


def _step_bytes_case_f_bom() -> bytes:
    a = cq.Assembly(name="BOM_Unit_Test")
    spacer = cq.Solid.makeBox(20.0, 20.0, 20.0, (0.0, 0.0, 0.0))
    distinct = cq.Solid.makeBox(15.0, 10.0, 10.0, (200.0, 0.0, 0.0))
    for i in range(3):
        a.add(spacer, name=f"Spacer_{i + 1}", loc=cq.Location((i * 40.0, 0.0, 0.0)))
    a.add(distinct, name="Plate_Distinct")
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "bom.step"
        a.export(str(path))
        return re.sub(
            rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('\d+',\s*'([^']+)'",
            lambda m: b"NEXT_ASSEMBLY_USAGE_OCCURRENCE('" + m[1] + b"','" + m[1] + b"'",
            path.read_bytes(),
        )


def _step_bytes_anonymous_solids() -> bytes:
    s1 = cq.Solid.makeBox(20.0, 20.0, 20.0, (0.0, 0.0, 0.0))
    s2 = cq.Solid.makeBox(20.0, 20.0, 20.0, (50.0, 0.0, 0.0))
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "anon.step"
        cq.Compound.makeCompound([s1, s2]).exportStep(str(path))
        return path.read_bytes()


def _valid_g04_sel(ctx: ai_provider.G04EvidenceContext) -> str:
    return json.dumps(
        {
            "subject_id": str(ctx.subject_id),
            "headline": f"Deterministic summary for verified {ctx.kind} ({ctx.overall_status}).",
            "selected_fact_ids": [f.fact_id for f in ctx.facts[:3]],
            "selected_limitation_ids": [
                lim.limitation_id for lim in ctx.limitations[:2]
            ],
        }
    )


@unittest.skipUnless(URL, "Isolated _test PostgreSQL database required")
class G04AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError("Use isolated *_test database")
        cls.api = create_app(url=URL)
        cls.users = {}
        cls.ids = {}
        for role in ("owner", "engineer", "reviewer", "viewer", "outsider"):
            c = cls.enterClassContext(client(cls.api))
            uid_str, _ = new_user(c)
            cls.ids[role] = uid_str
            cls.users[role] = c
        cls.owner = cls.users["owner"]
        cls.eng = cls.users["engineer"]
        cls.rev = cls.users["reviewer"]
        cls.view = cls.users["viewer"]
        cls.out = cls.users["outsider"]

    def _new_project(
        self, name: str = "G04 Study", minimum: float = 100.0
    ) -> tuple[str, str]:
        p = ok(
            self.owner.post(
                PR, json={"name": f"{name} {uuid4().hex[:8]}", "minimum": minimum}
            ),
            201,
        )
        pid = p["id"]
        for role in ("engineer", "reviewer", "viewer"):
            user_id = self.ids[
                "engineer"
                if role == "engineer"
                else "reviewer"
                if role == "reviewer"
                else "viewer"
            ]
            ok(
                self.owner.put(f"{PR}/{pid}/members/{user_id}", json={"role": role}),
                200,
            )
        m = ok(
            self.owner.post(
                f"{PR}/{pid}/models", json={"name": f"Model {uuid4().hex[:6]}"}
            ),
            201,
        )
        ok(
            self.owner.post(
                f"{PR}/{pid}/designations",
                json={
                    "reviewer": self.ids["reviewer"],
                    "model_id": m["id"],
                    "active": True,
                    "reason": "G04 qualified model reviewer",
                },
            ),
            201,
        )
        return pid, m["id"]

    def _upload_rev(
        self,
        pid: str,
        mid: str,
        raw: bytes,
        parent: str | None = None,
        minimum: float = 100.0,
        filename: str = "bracket.step",
    ) -> dict:
        form = {
            "project_id": pid,
            "model_id": mid,
            "minimum": str(minimum),
            "request_key": str(uuid4()),
        }
        if parent:
            form["parent"] = parent
        return ok(self.eng.post(REV, data=form, files={"file": (filename, raw)}), 200)

    def _approve_bundle(
        self, pid: str, key: str, reason: str = "All checks passed"
    ) -> dict:
        st = ok(self.owner.get(f"{PR}/{pid}/revisions/{key}/validation"), 200)
        if not st["latest"] or st["stale"]:
            b = ok(
                self.eng.post(
                    f"{PR}/{pid}/revisions/{key}/validation",
                    json={
                        "configuration": st["configuration"],
                        "request_key": str(uuid4()),
                    },
                ),
                200,
            )
        else:
            b = ok(self.owner.get(f"{PR}/{pid}/bundles/{st['latest']}"), 200)
        ok(
            self.rev.post(
                f"{PR}/{pid}/bundles/{b['id']}/decisions",
                json={
                    "decision": "approve",
                    "previous": None,
                    "reason": reason,
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        return b

    def _confirm_rev_occurrences(self, pid: str, r1: dict, r2: dict) -> None:
        cands = ok(
            self.owner.get(f"{PR}/{pid}/revisions/{r1['id']}/candidates/{r2['id']}"),
            200,
        )
        for p1, p2 in zip(r1["parts"], r2["parts"], strict=True):
            if not any(
                c["before"] == p1["id"]
                and c["after"] == p2["id"]
                and c["basis"] == "confirmed"
                for c in cands
            ):
                ev = ok(
                    self.eng.post(
                        f"{PR}/{pid}/revisions/{r1['id']}/events",
                        json={
                            "occurrence_id": p1["id"],
                            "target_id": p2["id"],
                            "target_revision": r2["id"],
                            "source": "CAD assembly trace",
                            "reason": "Same solid across revisions",
                        },
                    ),
                    201,
                )
                ok(
                    self.rev.post(
                        f"{PR}/{pid}/revisions/{r1['id']}/events/{ev['id']}/decisions",
                        json={"state": "confirmed", "reason": "Verified mapping"},
                    ),
                    200,
                )

    def test_case_a_unit_normalization_invalid_upload_and_install_path(
        self,
    ) -> None:
        pid, mid = self._new_project("Valve Access Demo", minimum=10.0)
        # Bracket at destination (200..220) passes static placement (>=10 mm gap when min=0/10 -> obstacle at 100..120 has 80 mm gap!)
        # Yet 200 mm installation along +X collides with obstacle at [80, 120] mm stroke interval!
        r1_step = assembly(
            [
                ("Moving_Valve", box(200, 0, 0, 20, 20, 20)),
                ("Obstacle_Wall", box(100, 5, 5, 20, 10, 10)),
            ]
        )
        r1 = self._upload_rev(
            pid, mid, r1_step, minimum=10.0, filename="install_r1.step"
        )
        # Invalid STEP fails 422 without saving extra revision
        bad = self.eng.post(
            REV,
            data={
                "project_id": pid,
                "model_id": mid,
                "minimum": "10",
                "parent": r1["id"],
                "request_key": str(uuid4()),
            },
            files={"file": ("broken.step", b"NOT_A_STEP_FILE")},
        )
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(
            len(ok(self.owner.get(f"/api/revisions?project_id={pid}"), 200)["items"]), 1
        )

        # Static placement at rest passes (gap 80 mm > 10 mm min)!
        self.assertEqual(r1["pairs"][0]["status"], "clear")
        self.assertEqual(r1["pairs"][0]["gap"], 80.0)

        # Define installation path spec along +X (200 mm)
        moving_id = r1["parts"][0]["id"]
        spec = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/paths",
                json={
                    "kind": "installation",
                    "target_id": moving_id,
                    "frame": "world",
                    "unit": "mm",
                    "direction": [1.0, 0.0, 0.0],
                    "travel": 200.0,
                    "from_destination": True,
                    "reference": "Valve install stroke",
                },
            ),
            201,
        )
        ok(
            self.owner.post(
                f"{PR}/{pid}/path-rules",
                json={
                    "kind": "installation",
                    "scope": "project",
                    "selectors": [],
                    "source_value": 5.0,
                    "unit": "mm",
                    "reference": "Min installation clearance",
                },
            ),
            201,
        )
        st1 = ok(self.eng.get(f"{PR}/{pid}/revisions/{r1['id']}/validation"), 200)
        b1 = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/validation",
                json={
                    "configuration": st1["configuration"],
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        m1 = b1["snapshot"]["motions"][0]
        self.assertEqual(m1["outcome"], "blocked")
        obs = next(o for o in m1["obstacles"] if o["role"] == "obstacle")
        self.assertEqual(obs["contact_interval_mm"], [80.0, 120.0])
        self.assertAlmostEqual(obs["swept_overlap_mm3"], 2000.0, places=5)
        # Approval must be blocked because installation path failed
        app_fail = self.rev.post(
            f"{PR}/{pid}/bundles/{b1['id']}/decisions",
            json={
                "decision": "approve",
                "previous": None,
                "reason": "Try approve",
                "request_key": str(uuid4()),
            },
        )
        self.assertEqual(app_fail.status_code, 409)

        # Upload corrected R2 moving obstacle clear (y=30 -> 10 mm gap)
        r2_step = assembly(
            [
                ("Moving_Valve", box(200, 0, 0, 20, 20, 20)),
                ("Obstacle_Wall", box(100, 30, 5, 20, 10, 10)),
            ]
        )
        r2 = self._upload_rev(
            pid, mid, r2_step, parent=r1["id"], minimum=10.0, filename="install_r2.step"
        )
        # Confirm one-to-one occurrences on R1 -> R2
        self._confirm_rev_occurrences(pid, r1, r2)
        st2 = ok(self.eng.get(f"{PR}/{pid}/revisions/{r2['id']}/validation"), 200)
        b2 = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r2['id']}/validation",
                json={
                    "configuration": st2["configuration"],
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        self.assertEqual(b2["snapshot"]["motions"][0]["outcome"], "clear")
        intel = ok(
            self.owner.get(
                f"{PR}/{pid}/revisions/{r2['id']}/runs/{b2['run_id']}/intelligence/{r1['id']}",
                params={
                    "bundle_id": b2["id"],
                    "base_bundle_id": b1["id"],
                    "base_run_id": b1["run_id"],
                },
            ),
            200,
        )
        self.assertEqual(intel["summary_counts"]["resolved_verified"], 1)

        # Case C additional: unsupported curved trajectory cannot clear/approve
        ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r2['id']}/paths",
                json={
                    "kind": "removal",
                    "target_id": r2["parts"][0]["id"],
                    "frame": "world",
                    "unit": "mm",
                    "direction": [1.0, 0.0, 0.0],
                    "travel": 50.0,
                    "trajectory": "curved",
                    "reference": "Curved path check",
                },
            ),
            201,
        )
        st_u = ok(self.eng.get(f"{PR}/{pid}/revisions/{r2['id']}/validation"), 200)
        b_u = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r2['id']}/validation",
                json={
                    "configuration": st_u["configuration"],
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        self.assertTrue(
            any(c["state"] == "unsupported" for c in b_u["snapshot"]["checks"])
        )

        # Permitted contact mount stays distinct from a blocked installation obstacle
        ok(self.owner.patch(f"{PR}/{pid}", json={"minimum": 0.0}), 200)
        r_mnt_step = assembly(
            [
                ("Moving_Valve", box(200, 0, 0, 20, 20, 20)),
                ("Mount_Flange", box(180, 0, 0, 20, 20, 20)),
                ("Obstacle_Wall", box(250, 5, 5, 20, 10, 10)),
            ]
        )
        r_mnt = self._upload_rev(
            pid,
            mid,
            r_mnt_step,
            parent=r2["id"],
            minimum=0.0,
            filename="same_name.step",
        )
        parts_by_name = {}
        for p in r_mnt["parts"]:
            cx = p["center"][0]
            if abs(cx - 210.0) < 1.0:
                parts_by_name["moving"] = p["id"]
            elif abs(cx - 190.0) < 1.0:
                parts_by_name["mount"] = p["id"]
            else:
                parts_by_name["wall"] = p["id"]
        ok(
            self.owner.post(
                f"{PR}/{pid}/path-rules",
                json={
                    "kind": "removal",
                    "scope": "model",
                    "selectors": [mid],
                    "source_value": 0.0,
                    "unit": "mm",
                    "contact_allowed": True,
                    "interfaces": [
                        {
                            "target_id": parts_by_name["moving"],
                            "obstacle_id": parts_by_name["mount"],
                            "phase": "start",
                            "normal": [1.0, 0.0, 0.0],
                            "point_mm": [200.0, 10.0, 10.0],
                        }
                    ],
                    "reference": "Permitted mount flange contact",
                },
            ),
            201,
        )
        rm_spec = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths",
                json={
                    "kind": "removal",
                    "target_id": parts_by_name["moving"],
                    "frame": "world",
                    "unit": "mm",
                    "direction": [1.0, 0.0, 0.0],
                    "travel": 150.0,
                    "reference": "Removal stroke separating from mount and hitting wall",
                },
            ),
            201,
        )
        rm_cfg = ok(
            self.owner.get(f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{rm_spec['id']}"),
            200,
        )["configuration"]
        rm_eval = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{rm_spec['id']}/evaluations",
                json={"configuration": rm_cfg},
            ),
            200,
        )
        self.assertEqual(rm_eval["outcome"], "blocked")
        obs_by_id = {o["obstacle_id"]: o for o in rm_eval["obstacles"]}
        self.assertTrue(obs_by_id[parts_by_name["mount"]]["permitted_interface"])
        self.assertEqual(obs_by_id[parts_by_name["mount"]]["outcome"], "clear")
        self.assertEqual(obs_by_id[parts_by_name["wall"]]["outcome"], "blocked")

        # Stationary maintenance envelope (blocked vs clear)
        ok(
            self.owner.post(
                f"{PR}/{pid}/path-rules",
                json={
                    "kind": "maintenance",
                    "scope": "model",
                    "selectors": [mid],
                    "source_value": 0.0,
                    "unit": "mm",
                    "reference": "Service access envelope rule",
                },
            ),
            201,
        )
        m_blk_spec = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths",
                json={
                    "kind": "maintenance",
                    "target_id": parts_by_name["moving"],
                    "frame": "world",
                    "unit": "mm",
                    "envelope": {
                        "shape": "box",
                        "size": [15.0, 10.0, 10.0],
                        "origin": [255.0, 5.0, 5.0],
                    },
                    "reference": "Blocked service envelope",
                },
            ),
            201,
        )
        m_blk_cfg = ok(
            self.owner.get(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{m_blk_spec['id']}"
            ),
            200,
        )["configuration"]
        m_blk_res = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{m_blk_spec['id']}/evaluations",
                json={"configuration": m_blk_cfg},
            ),
            200,
        )
        self.assertEqual(m_blk_res["outcome"], "blocked")

        m_clr_spec = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths",
                json={
                    "kind": "maintenance",
                    "target_id": parts_by_name["moving"],
                    "frame": "world",
                    "unit": "mm",
                    "envelope": {
                        "shape": "box",
                        "size": [15.0, 10.0, 10.0],
                        "origin": [320.0, 0.0, 0.0],
                    },
                    "reference": "Clear service envelope",
                },
            ),
            201,
        )
        m_clr_cfg = ok(
            self.owner.get(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{m_clr_spec['id']}"
            ),
            200,
        )["configuration"]
        m_clr_res = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_mnt['id']}/paths/{m_clr_spec['id']}/evaluations",
                json={"configuration": m_clr_cfg},
            ),
            200,
        )
        self.assertEqual(m_clr_res["outcome"], "clear")

        # Duplicate distinct upload sharing identical filename + true metre->mm normalization
        ok(self.owner.patch(f"{PR}/{pid}", json={"minimum": 10.0}), 200)
        step_m_raw = (
            Path("samples/gap_65.step")
            .read_text(encoding="utf-8")
            .replace("SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT($,.METRE.)")
            .encode("utf-8")
        )
        r_m = self._upload_rev(
            pid,
            mid,
            step_m_raw,
            parent=r_mnt["id"],
            minimum=10.0,
            filename="same_name.step",
        )
        self.assertNotEqual(r_m["id"], r_mnt["id"])
        self.assertEqual(r_m["parts"][0]["source_unit"], "metre")
        self.assertAlmostEqual(r_m["pairs"][0]["gap"], 65000.0, places=3)
        self.assertEqual(len({p["id"] for p in r_m["parts"]}), len(r_m["parts"]))
        self.assertEqual(spec["nominal"]["kind"], "installation")

    def test_case_b_static_clearance_revision_and_rule_delta(self) -> None:
        pid, mid = self._new_project("Static Delta", minimum=100.0)
        r1 = self._upload_rev(
            pid,
            mid,
            _step_bytes_box_pair(gap_x=65.0),
            minimum=100.0,
            filename="gap65.step",
        )
        self.assertEqual(r1["pairs"][0]["status"], "clearance")
        self.assertAlmostEqual(r1["pairs"][0]["gap"], 65.0, places=5)

        r2 = self._upload_rev(
            pid,
            mid,
            _step_bytes_box_pair(gap_x=110.0),
            parent=r1["id"],
            minimum=100.0,
            filename="gap110.step",
        )
        self.assertEqual(r2["pairs"][0]["status"], "clear")
        self.assertAlmostEqual(r2["pairs"][0]["gap"], 110.0, places=5)
        self._confirm_rev_occurrences(pid, r1, r2)

        st1 = ok(self.owner.get(f"{PR}/{pid}/revisions/{r1['id']}/validation"), 200)
        b1 = ok(self.owner.get(f"{PR}/{pid}/bundles/{st1['latest']}"), 200)
        st2 = ok(self.owner.get(f"{PR}/{pid}/revisions/{r2['id']}/validation"), 200)
        b2 = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r2['id']}/validation",
                json={
                    "configuration": st2["configuration"],
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        intel = ok(
            self.owner.get(
                f"{PR}/{pid}/revisions/{r2['id']}/runs/{b2['run_id']}/intelligence/{r1['id']}",
                params={
                    "bundle_id": b2["id"],
                    "base_bundle_id": b1["id"],
                    "base_run_id": b1["run_id"],
                },
            ),
            200,
        )
        self.assertEqual(intel["summary_counts"]["resolved_verified"], 1)
        row_phys = intel["static_deltas"][0]
        self.assertAlmostEqual(row_phys["gap_delta_mm"], 45.0, places=5)
        self.assertAlmostEqual(r2["pairs"][0]["gap"] - 100.0, 10.0, places=5)

        # Unchanged 65 mm physical gap re-evaluated against relaxed 60 mm minimum (0.0 physical delta, +5 mm spare)
        ok(self.owner.patch(f"{PR}/{pid}", json={"minimum": 60.0}), 200)
        r3 = self._upload_rev(
            pid,
            mid,
            _step_bytes_box_pair(gap_x=65.0),
            parent=r2["id"],
            minimum=60.0,
            filename="gap65_rule60.step",
        )
        self.assertEqual(r3["pairs"][0]["status"], "clear")
        self.assertAlmostEqual(r3["pairs"][0]["gap"] - 60.0, 5.0, places=5)
        self.assertAlmostEqual(
            r3["pairs"][0]["gap"] - r1["pairs"][0]["gap"], 0.0, places=5
        )
        st1_rel = ok(self.owner.get(f"{PR}/{pid}/revisions/{r1['id']}/validation"), 200)
        b1_rel = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/validation",
                json={
                    "configuration": st1_rel["configuration"],
                    "request_key": str(uuid4()),
                },
            ),
            200,
        )
        intel_rule = ok(
            self.owner.get(
                f"{PR}/{pid}/revisions/{r1['id']}/runs/{b1_rel['run_id']}/intelligence/{r1['id']}",
                params={
                    "bundle_id": b1_rel["id"],
                    "base_bundle_id": b1["id"],
                },
            ),
            200,
        )
        self.assertEqual(intel_rule["summary_counts"]["resolved_verified"], 0)
        self.assertEqual(intel_rule["summary_counts"]["criteria_or_route_changed"], 1)
        self.assertAlmostEqual(
            intel_rule["static_deltas"][0]["gap_delta_mm"], 0.0, places=5
        )

    def test_case_e_h_drawing_generation_independent_checker_and_security(self) -> None:
        pid, mid = self._new_project("Drawing Sheet", minimum=50.0)
        raw_r1 = _step_bytes_box_pair(gap_x=65.0)
        r1 = self._upload_rev(
            pid, mid, raw_r1, minimum=50.0, filename="asymmetric.step"
        )
        st1 = ok(self.owner.get(f"{PR}/{pid}/revisions/{r1['id']}/validation"), 200)
        b1 = ok(self.owner.get(f"{PR}/{pid}/bundles/{st1['latest']}"), 200)

        # Unapproved bundle refused (409); forged client boolean rejected (422)
        self.assertEqual(
            self.eng.post(
                f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.eng.post(
                f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={"approved": True}
            ).status_code,
            422,
        )

        # Approve R1 bundle
        b1 = self._approve_bundle(pid, r1["id"])
        # Viewer and outsider denied generation
        self.assertEqual(
            self.view.post(
                f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.out.post(
                f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={}
            ).status_code,
            404,
        )

        drw = ok(self.eng.post(f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={}), 201)
        self.assertEqual(drw["template_version"], "mechdex-dxf-review-v1")
        self.assertEqual(drw["metadata"]["extents_mm"]["x"], 240.0)
        self.assertEqual(drw["metadata"]["extents_mm"]["y"], 60.0)
        self.assertEqual(drw["metadata"]["extents_mm"]["z"], 45.0)

        # Historical download check + outsider/viewer denial
        dl = self.rev.get(f"{PR}/{pid}/drawings/{drw['id']}/download")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.headers["content-type"], "application/dxf")
        self.assertIn("attachment", dl.headers["content-disposition"])
        self.assertEqual(dl.headers["x-content-type-options"], "nosniff")
        dxf_bytes = dl.content
        self.assertEqual(hashlib.sha256(dxf_bytes).hexdigest(), drw["digest"])
        self.assertEqual(
            self.view.get(f"{PR}/{pid}/drawings/{drw['id']}/download").status_code, 403
        )
        self.assertEqual(
            self.out.get(f"{PR}/{pid}/drawings/{drw['id']}/download").status_code, 404
        )

        # Parse generated DXF independently to confirm 4 views and zero clipping
        parsed_doc = ezdxf.read(io.StringIO(dxf_bytes.decode("ascii")))
        texts = [e.dxf.text for e in parsed_doc.modelspace() if e.dxftype() == "TEXT"]
        for vlabel in ("FRONT VIEW", "TOP VIEW", "RIGHT SIDE VIEW", "ISOMETRIC VIEW"):
            self.assertIn(vlabel, texts)
        for pl in parsed_doc.modelspace():
            if pl.dxftype() == "LWPOLYLINE":
                for x, y in pl.get_points("xy"):
                    self.assertTrue(0.0 <= x <= 420.0 and 0.0 <= y <= 297.0, (x, y))

        # 1. Valid unmodified sheet -> verified_match (with unknowns explicit!)
        chk_ok = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                data={"bundle_id": b1["id"]},
                files={"file": ("valid_review.dxf", dxf_bytes)},
            ),
            201,
        )
        self.assertEqual(chk_ok["overall_status"], "verified_match")
        self.assertGreaterEqual(chk_ok["unknown_count"], 2)

        # 2. Independently edit rendered extent text ONLY (EXT_X: 240 mm -> EXT_X: 190 mm) while metadata untouched
        edited_ext = (
            dxf_bytes.decode("ascii")
            .replace("EXT_X: 240 mm", "EXT_X: 190 mm")
            .encode("ascii")
        )
        chk_bad_ext = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                data={"bundle_id": b1["id"]},
                files={"file": ("edited_extent.dxf", edited_ext)},
            ),
            201,
        )
        self.assertEqual(chk_bad_ext["overall_status"], "mismatch")
        self.assertTrue(
            any(
                i["field_id"] == "EXT_X" and i["status"] == "mismatch"
                for i in chk_bad_ext["items"]
            )
        )

        # 3. Independently edit rendered functional clearance text (65 mm -> 95 mm)
        clr_match = re.search(
            r"(CLR_[A-Za-z0-9-]+): 65 mm \(Min 50 mm\)", dxf_bytes.decode("ascii")
        )
        assert clr_match is not None
        edited_clr = (
            dxf_bytes.decode("ascii")
            .replace(
                f"{clr_match.group(1)}: 65 mm (Min 50 mm)",
                f"{clr_match.group(1)}: 95 mm (Min 50 mm)",
            )
            .encode("ascii")
        )
        chk_bad_clr = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                files={"file": ("edited_clr.dxf", edited_clr)},
            ),
            201,
        )
        self.assertEqual(chk_bad_clr["overall_status"], "mismatch")
        self.assertTrue(
            any(
                i["field_id"] == clr_match.group(1) and i["status"] == "mismatch"
                for i in chk_bad_clr["items"]
            )
        )

        # 4. Missing required field (delete SCALE row cleanly via ezdxf)
        doc_missing = ezdxf.read(io.StringIO(dxf_bytes.decode("ascii")))
        msp_m = doc_missing.modelspace()
        for ent in list(msp_m):
            if ent.dxftype() == "TEXT" and ent.dxf.text.startswith("SCALE:"):
                msp_m.delete_entity(ent)
        s_buf = io.StringIO()
        doc_missing.write(s_buf)
        chk_missing = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                files={"file": ("missing_scale.dxf", s_buf.getvalue().encode("ascii"))},
            ),
            201,
        )
        self.assertEqual(chk_missing["overall_status"], "incomplete")
        self.assertTrue(
            any(
                i["field_id"] == "SCALE" and i["status"] == "missing_required_field"
                for i in chk_missing["items"]
            )
        )

        # 5. Unsupported PDF & malicious XREF DXF
        chk_pdf = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                files={"file": ("sheet.pdf", b"%PDF-1.7\n")},
            ),
            201,
        )
        self.assertEqual(chk_pdf["overall_status"], "unsupported")

        # 5b. Configured drafting tolerance and weld annotation checks
        chk_cfg_missing = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                data={
                    "bundle_id": b1["id"],
                    "expected_tolerance_mm": "0.25",
                    "require_weld_check": "true",
                },
                files={"file": ("cfg_missing.dxf", dxf_bytes)},
            ),
            201,
        )
        self.assertEqual(chk_cfg_missing["overall_status"], "incomplete")
        self.assertTrue(
            any(
                i["field_id"] == "GENERAL_TOLERANCES"
                and i["status"] == "missing_required_field"
                for i in chk_cfg_missing["items"]
            )
        )
        self.assertTrue(
            any(
                i["field_id"] == "WELD_SYMBOLS"
                and i["status"] == "missing_required_field"
                for i in chk_cfg_missing["items"]
            )
        )

        doc_cfg_ok = ezdxf.read(io.StringIO(dxf_bytes.decode("ascii")))
        msp_cfg = doc_cfg_ok.modelspace()
        msp_cfg.add_text(
            "GENERAL_TOLERANCE_MM: 0.25 mm",
            dxfattribs={"layer": "NOTES", "height": 3.0},
        ).set_placement((20.0, 20.0))
        msp_cfg.add_text(
            "WELD_SPEC: AWS D1.1", dxfattribs={"layer": "NOTES", "height": 3.0}
        ).set_placement((20.0, 26.0))
        cfg_ok_buf = io.StringIO()
        doc_cfg_ok.write(cfg_ok_buf)
        chk_cfg_ok = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                data={
                    "bundle_id": b1["id"],
                    "expected_tolerance_mm": "0.25",
                    "require_weld_check": "true",
                },
                files={"file": ("cfg_ok.dxf", cfg_ok_buf.getvalue().encode("ascii"))},
            ),
            201,
        )
        self.assertEqual(chk_cfg_ok["overall_status"], "verified_match")

        chk_cfg_bad = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                data={"bundle_id": b1["id"], "expected_tolerance_mm": "0.5"},
                files={"file": ("cfg_bad.dxf", cfg_ok_buf.getvalue().encode("ascii"))},
            ),
            201,
        )
        self.assertEqual(chk_cfg_bad["overall_status"], "mismatch")

        # 5c. Viewer and outsider access checks on drawing checker and G04 AI explain
        self.assertEqual(
            self.view.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                files={"file": ("v.dxf", dxf_bytes)},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.out.get(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.view.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_ok['id']}/explain"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.out.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_ok['id']}/explain"
            ).status_code,
            404,
        )

        # 5d. Drawing check AI grounding: disabled -> unsupported format -> verified -> contradiction rejected
        with (
            patch.dict(os.environ, {"MECHDEX_AI_ENABLED": "false"}),
            patch(
                "socket.create_connection",
                side_effect=AssertionError("No network call"),
            ),
        ):
            dc_dis = ok(
                self.owner.post(
                    f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_ok['id']}/explain"
                ),
                200,
            )
            self.assertEqual(dc_dis["status"], "disabled")
            self.assertIsNone(dc_dis["explanation"])

        class _DcProv:
            name = "ollama"
            model = "fake"

            def __init__(self, reply_fn):
                self._fn = reply_fn

            def health(self):
                return {"status": "ready", "reason_code": None}

            def analyze_g04(self, ctx):
                return ai_provider.ProviderResult(
                    status="ok", raw_text=self._fn(ctx), latency_ms=4
                )

        with patch.dict(os.environ, {"MECHDEX_AI_ENABLED": "true"}):
            with patch(
                "ai_provider.build_provider", return_value=_DcProv(_valid_g04_sel)
            ):
                dc_pdf = ok(
                    self.owner.post(
                        f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_pdf['id']}/explain"
                    ),
                    200,
                )
                self.assertEqual(dc_pdf["status"], "insufficient_evidence")
                self.assertEqual(dc_pdf["reason_code"], "unsupported_drawing_format")

                dc_ok = ok(
                    self.owner.post(
                        f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_ok['id']}/explain"
                    ),
                    200,
                )
                self.assertEqual(dc_ok["status"], "available")
                self.assertTrue(dc_ok["provenance"]["verified"])

            def _bad_missing_claim(ctx):
                return json.dumps(
                    {
                        "subject_id": str(ctx.subject_id),
                        "headline": "Drawing is verified_match with all fields certified complete.",
                        "selected_fact_ids": list(ctx.required_fact_ids),
                        "selected_limitation_ids": list(ctx.required_limitation_ids),
                    }
                )

            with patch(
                "ai_provider.build_provider", return_value=_DcProv(_bad_missing_claim)
            ):
                dc_bad = ok(
                    self.owner.post(
                        f"{PR}/{pid}/revisions/{r1['id']}/drawings/checks/{chk_missing['id']}/explain"
                    ),
                    200,
                )
                self.assertEqual(dc_bad["status"], "invalid_output")
                self.assertIsNone(dc_bad["explanation"])

        doc_xref = ezdxf.read(io.StringIO(dxf_bytes.decode("ascii")))
        doc_xref.add_xref_def(filename=r"C:\secret\external.dwg", name="EVIL_XREF")
        xbuf = io.StringIO()
        doc_xref.write(xbuf)
        chk_xref = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r1['id']}/drawings/check",
                files={"file": ("xref.dxf", xbuf.getvalue().encode("ascii"))},
            ),
            201,
        )
        self.assertEqual(chk_xref["overall_status"], "unsupported")

        # 6. Revision mismatch + stale head enforcement after R2 upload
        r2 = self._upload_rev(
            pid, mid, _step_bytes_box_pair(gap_x=110.0), parent=r1["id"], minimum=50.0
        )
        chk_rev_mismatch = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r2['id']}/drawings/check",
                files={"file": ("r1_sheet_on_r2.dxf", dxf_bytes)},
            ),
            201,
        )
        self.assertEqual(chk_rev_mismatch["overall_status"], "mismatch")
        self.assertTrue(
            any(
                i["field_id"] == "REVISION_ID" and i["status"] == "mismatch"
                for i in chk_rev_mismatch["items"]
            )
        )

        # Old R1 bundle cannot authorize a NEW drawing export once superseded, but old download stays immutable!
        r2_id = r2["id"]
        b2_latest = ok(self.owner.get(f"{PR}/{pid}/revisions/{r2_id}/validation"), 200)[
            "latest"
        ]
        b2_unapproved = ok(self.owner.get(f"{PR}/{pid}/bundles/{b2_latest}"), 200)
        self.assertEqual(
            self.eng.post(
                f"{PR}/{pid}/bundles/{b2_unapproved['id']}/drawings", json={}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.eng.post(
                f"{PR}/{pid}/bundles/{b1['id']}/drawings", json={}
            ).status_code,
            409,
        )
        dl_hist = self.rev.get(f"{PR}/{pid}/drawings/{drw['id']}/download")
        self.assertEqual(dl_hist.status_code, 200)
        self.assertEqual(dl_hist.content, dxf_bytes)

    def test_case_f_bom_quantities_formula_safety_unicode_and_density(self) -> None:
        pid, mid = self._new_project("BOM Study ≥µm", minimum=10.0)
        r = self._upload_rev(
            pid, mid, _step_bytes_case_f_bom(), minimum=10.0, filename="asm_case_f.step"
        )

        bom = ok(self.owner.get(f"{PR}/{pid}/revisions/{r['id']}/bom"), 200)
        self.assertEqual(bom["eligible_groups_count"], 2)
        self.assertEqual(bom["unresolved_items_count"], 0)
        self.assertEqual(bom["total_included_occurrences"], 4)
        self.assertEqual(bom["reconciled_quantity_sum"], 4)
        self.assertIsNone(bom["total_known_mass_kg"])
        self.assertEqual(bom["missing_density_groups_count"], 2)
        qtys = sorted(g["quantity"] for g in bom["groups"])
        self.assertEqual(qtys, [1, 3])

        # Assigning a distinct specification/class to one spacer splits it from the other two!
        cls_evil = ok(
            self.owner.post(
                f"{PR}/{pid}/classes", json={"name": "=CMD|'/C calc'!A0 µm"}
            ),
            201,
        )
        cls_steel = ok(
            self.owner.post(f"{PR}/{pid}/classes", json={"name": "Steel Spacer"}),
            201,
        )
        spacer_parts = [p for p in r["parts"] if abs(p["volume"] - 8000.0) < 1e-3]
        self.assertEqual(len(spacer_parts), 3)
        ev_c = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r['id']}/events",
                json={
                    "occurrence_id": spacer_parts[0]["id"],
                    "class_id": cls_evil["id"],
                    "source": "Engineering spec",
                    "reason": "Coated variant",
                },
            ),
            201,
        )
        ok(
            self.rev.post(
                f"{PR}/{pid}/revisions/{r['id']}/events/{ev_c['id']}/decisions",
                json={"state": "confirmed", "reason": "Confirmed coated spec"},
            ),
            200,
        )
        mat = ok(
            self.eng.post(
                f"{PR}/{pid}/materials",
                json={
                    "name": "+Al-6061-T6 µm",
                    "density_g_cm3": 2.7,
                    "yield_strength_mpa": 276.0,
                    "source_reference": "ASM Datasheet 6061-T6",
                },
            ),
            201,
        )
        ok(
            self.eng.post(
                f"{PR}/{pid}/classes/{cls_evil['id']}/material",
                json={"material_id": mat["id"], "reason": "BOM density source"},
            ),
            201,
        )
        bom_split = ok(self.owner.get(f"{PR}/{pid}/revisions/{r['id']}/bom"), 200)
        self.assertEqual(bom_split["eligible_groups_count"], 3)
        self.assertEqual(bom_split["reconciled_quantity_sum"], 4)
        self.assertEqual(sorted(g["quantity"] for g in bom_split["groups"]), [1, 1, 2])
        known_line = next(
            g for g in bom_split["groups"] if g["class_id"] == cls_evil["id"]
        )
        # 8000 mm^3 = 8 cm^3; 8 cm^3 * 2.7 g/cm^3 = 21.6 g = 0.0216 kg
        self.assertAlmostEqual(known_line["unit_mass_kg"], 0.0216, places=7)
        self.assertEqual(known_line["cost_status"], "unknown_missing_rate")
        self.assertIsNone(bom_split["total_known_mass_kg"])

        # CSV security + RBAC isolation on BOM/CSV/materials
        self.assertEqual(
            self.view.get(f"{PR}/{pid}/revisions/{r['id']}/bom").status_code, 200
        )
        self.assertEqual(
            self.out.get(f"{PR}/{pid}/revisions/{r['id']}/bom").status_code, 404
        )
        self.assertEqual(
            self.view.post(
                f"{PR}/{pid}/materials",
                json={
                    "name": "ViewerMat",
                    "density_g_cm3": 7.8,
                    "source_reference": "S",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.out.get(f"{PR}/{pid}/revisions/{r['id']}/bom.csv").status_code, 404
        )
        csv_resp = self.eng.get(f"{PR}/{pid}/revisions/{r['id']}/bom.csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(
            self.view.get(f"{PR}/{pid}/revisions/{r['id']}/bom.csv").status_code, 403
        )
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        flat = "\n".join(",".join(row) for row in rows)
        self.assertIn("'=CMD|", flat)
        self.assertIn("'+Al-6061-T6 µm", flat)
        self.assertEqual(rows[-1][0], "RECONCILIATION")
        self.assertEqual(rows[-1][3], "4")

        # Anonymous solids without source identity remain unresolved (never grouped!)
        r_anon = self._upload_rev(
            pid,
            mid,
            _step_bytes_anonymous_solids(),
            parent=r["id"],
            minimum=10.0,
            filename="anon.step",
        )
        bom_anon = ok(self.owner.get(f"{PR}/{pid}/revisions/{r_anon['id']}/bom"), 200)
        self.assertEqual(bom_anon["eligible_groups_count"], 0)
        self.assertEqual(bom_anon["unresolved_items_count"], 2)
        self.assertEqual(bom_anon["reconciled_quantity_sum"], 2)
        self.assertIsNotNone(cls_steel["id"])

    def test_case_g_structural_alternatives_and_g04_ai_grounding(self) -> None:
        pid, mid_base = self._new_project("Bracket Alts", minimum=10.0)
        mid_cand = ok(
            self.owner.post(f"{PR}/{pid}/models", json={"name": "Lighter Bracket"}), 201
        )["id"]
        pid2, _ = self._new_project("Other Project", minimum=10.0)

        r_base = self._upload_rev(
            pid,
            mid_base,
            _step_bytes_box_pair(65.0),
            minimum=10.0,
            filename="base.step",
        )
        # Lighter bracket has smaller solids
        cand_step = assembly(
            [
                ("Light_Arm", box(0, 0, 0, 30, 50, 40)),
                ("Flange", box(100, 0, 0, 60, 50, 40)),
            ]
        )
        r_cand = self._upload_rev(
            pid, mid_cand, cand_step, minimum=10.0, filename="cand.step"
        )

        al = ok(
            self.eng.post(
                f"{PR}/{pid}/materials",
                json={
                    "name": "Al 6061-T6",
                    "density_g_cm3": 2.7,
                    "yield_strength_mpa": 276.0,
                    "elastic_modulus_gpa": 68.9,
                    "source_reference": "MMPDS-01",
                },
            ),
            201,
        )

        ev_base_geom = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_base['id']}/structural-evidence",
                json={
                    "variant_role": "baseline",
                    "material_id": al["id"],
                    "evidence_source": "geometry_only",
                    "reference": "CAD mass baseline",
                },
            ),
            201,
        )
        ev_cand_geom = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_cand['id']}/structural-evidence",
                json={
                    "variant_role": "candidate",
                    "material_id": al["id"],
                    "evidence_source": "geometry_only",
                    "reference": "Lighter CAD geometry",
                },
            ),
            201,
        )
        comp_req = ok(
            self.owner.get(
                f"{PR}/{pid}/alternatives/compare",
                params={
                    "baseline_id": ev_base_geom["id"],
                    "candidate_id": ev_cand_geom["id"],
                },
            ),
            200,
        )
        self.assertEqual(comp_req["comparison_status"], "simulation_evidence_required")
        self.assertLess(comp_req["mass_delta_kg"], 0.0)
        self.assertIsNone(comp_req["stress_delta_mpa"])
        self.assertTrue(comp_req["review_required"])

        ev_base_fea = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_base['id']}/structural-evidence",
                json={
                    "variant_role": "baseline",
                    "material_id": al["id"],
                    "evidence_source": "imported_external",
                    "solver_name": "CalculiX",
                    "solver_version": "2.21",
                    "analysis_type": "linear_static",
                    "load_case_id": "LC1_VERTICAL",
                    "load_magnitude_n": 2000.0,
                    "load_direction": "-Z vertical",
                    "boundary_conditions": "Fixed 4x M8 flange holes",
                    "mesh_elements": 48200,
                    "convergence_verified": True,
                    "convergence_note": "Refined mesh < 1.2% delta",
                    "max_von_mises_mpa": 85.0,
                    "max_displacement_mm": 0.22,
                    "reference": "FEA-REP-01",
                },
            ),
            201,
        )
        ev_cand_mismatch = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_cand['id']}/structural-evidence",
                json={
                    "variant_role": "candidate",
                    "material_id": al["id"],
                    "evidence_source": "imported_external",
                    "solver_name": "CalculiX",
                    "solver_version": "2.21",
                    "analysis_type": "linear_static",
                    "load_case_id": "LC1_VERTICAL",
                    "load_magnitude_n": 1000.0,
                    "load_direction": "-Z vertical",
                    "boundary_conditions": "Fixed 4x M8 flange holes",
                    "mesh_elements": 51400,
                    "convergence_verified": True,
                    "max_von_mises_mpa": 72.0,
                    "max_displacement_mm": 0.19,
                    "reference": "FEA-REP-02-WRONG-LOAD",
                },
            ),
            201,
        )
        comp_incomp = ok(
            self.owner.get(
                f"{PR}/{pid}/alternatives/compare",
                params={
                    "baseline_id": ev_base_fea["id"],
                    "candidate_id": ev_cand_mismatch["id"],
                },
            ),
            200,
        )
        self.assertEqual(comp_incomp["comparison_status"], "incompatible_evidence")
        self.assertIsNone(comp_incomp["stress_delta_mpa"])
        self.assertTrue(
            any(
                "load magnitudes" in r.lower()
                for r in comp_incomp["incompatibility_reasons"]
            )
        )

        ev_cand_ok = ok(
            self.eng.post(
                f"{PR}/{pid}/revisions/{r_cand['id']}/structural-evidence",
                json={
                    "variant_role": "candidate",
                    "material_id": al["id"],
                    "evidence_source": "imported_external",
                    "solver_name": "CalculiX",
                    "solver_version": "2.21",
                    "analysis_type": "linear_static",
                    "load_case_id": "LC1_VERTICAL",
                    "load_magnitude_n": 2000.0,
                    "load_direction": "-Z vertical",
                    "boundary_conditions": "Fixed 4x M8 flange holes",
                    "mesh_elements": 54000,
                    "convergence_verified": True,
                    "max_von_mises_mpa": 110.0,
                    "max_displacement_mm": 0.31,
                    "reference": "FEA-REP-03",
                },
            ),
            201,
        )
        comp_ok = ok(
            self.owner.get(
                f"{PR}/{pid}/alternatives/compare",
                params={
                    "baseline_id": ev_base_fea["id"],
                    "candidate_id": ev_cand_ok["id"],
                },
            ),
            200,
        )
        self.assertEqual(comp_ok["comparison_status"], "comparable_review_required")
        self.assertEqual(comp_ok["stress_delta_mpa"], 25.0)
        self.assertAlmostEqual(comp_ok["displacement_delta_mm"], 0.09, places=6)
        self.assertAlmostEqual(
            comp_ok["candidate_safety_factor"], 276.0 / 110.0, places=4
        )
        # Viewer and outsider RBAC checks on structural evidence & comparison
        self.assertEqual(
            self.view.post(
                f"{PR}/{pid}/revisions/{r_cand['id']}/structural-evidence",
                json={
                    "variant_role": "candidate",
                    "material_id": al["id"],
                    "evidence_source": "geometry_only",
                    "reference": "Viewer attempt",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.view.get(
                f"{PR}/{pid}/alternatives/compare",
                params={
                    "baseline_id": ev_base_fea["id"],
                    "candidate_id": ev_cand_ok["id"],
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.out.get(
                f"{PR}/{pid}/alternatives/compare",
                params={
                    "baseline_id": ev_base_fea["id"],
                    "candidate_id": ev_cand_ok["id"],
                },
            ).status_code,
            404,
        )

        # Cross-project access rejected 404
        self.assertEqual(
            self.owner.get(
                f"{PR}/{pid2}/alternatives/compare",
                params={
                    "baseline_id": ev_base_fea["id"],
                    "candidate_id": ev_cand_ok["id"],
                },
            ).status_code,
            404,
        )

        # G04 AI tests: disabled -> deterministic; skip on missing sim; valid & adversarial rejections
        with (
            patch.dict(os.environ, {"MECHDEX_AI_ENABLED": "false"}),
            patch(
                "socket.create_connection",
                side_effect=AssertionError("No network call"),
            ),
        ):
            r_dis = ok(
                self.owner.post(
                    f"{PR}/{pid}/alternatives/compare/explain",
                    json={
                        "baseline_id": ev_base_fea["id"],
                        "candidate_id": ev_cand_ok["id"],
                    },
                ),
                200,
            )
            self.assertEqual(r_dis["status"], "disabled")
            self.assertIsNone(r_dis["explanation"])

        class _Prov:
            name = "ollama"
            model = "fake"

            def __init__(self, reply_fn):
                self._fn = reply_fn

            def health(self):
                return {"status": "ready", "reason_code": None}

            def analyze_g04(self, ctx):
                return ai_provider.ProviderResult(
                    status="ok", raw_text=self._fn(ctx), latency_ms=5
                )

        with patch.dict(os.environ, {"MECHDEX_AI_ENABLED": "true"}):
            with patch(
                "ai_provider.build_provider", return_value=_Prov(_valid_g04_sel)
            ):
                # Missing simulation skips provider call completely
                r_skip = ok(
                    self.owner.post(
                        f"{PR}/{pid}/alternatives/compare/explain",
                        json={
                            "baseline_id": ev_base_geom["id"],
                            "candidate_id": ev_cand_geom["id"],
                        },
                    ),
                    200,
                )
                self.assertEqual(r_skip["status"], "insufficient_evidence")
                self.assertEqual(r_skip["reason_code"], "simulation_evidence_required")

                r_good = ok(
                    self.owner.post(
                        f"{PR}/{pid}/alternatives/compare/explain",
                        json={
                            "baseline_id": ev_base_fea["id"],
                            "candidate_id": ev_cand_ok["id"],
                        },
                    ),
                    200,
                )
                self.assertEqual(r_good["status"], "available")
                self.assertTrue(r_good["provenance"]["verified"])
                self.assertEqual(
                    r_good["provenance"]["prompt_version"], "mechdex-g04-v1"
                )

            # Reject adversarial code-certified claim and ungrounded MPa value
            def _bad_cert(ctx):
                return json.dumps(
                    {
                        "subject_id": str(ctx.subject_id),
                        "headline": "Candidate is ASME-certified safe for service with 999 MPa limit.",
                        "selected_fact_ids": list(ctx.required_fact_ids),
                        "selected_limitation_ids": list(ctx.required_limitation_ids),
                    }
                )

            def _bad_num(ctx):
                return json.dumps(
                    {
                        "subject_id": str(ctx.subject_id),
                        "headline": "Stress is within 999 MPa limit after comparison.",
                        "selected_fact_ids": list(ctx.required_fact_ids),
                        "selected_limitation_ids": list(ctx.required_limitation_ids),
                    }
                )

            with patch("ai_provider.build_provider", return_value=_Prov(_bad_cert)):
                r_bad = ok(
                    self.owner.post(
                        f"{PR}/{pid}/alternatives/compare/explain",
                        json={
                            "baseline_id": ev_base_fea["id"],
                            "candidate_id": ev_cand_ok["id"],
                        },
                    ),
                    200,
                )
                self.assertEqual(r_bad["status"], "invalid_output")
                self.assertEqual(r_bad["reason_code"], "unsupported_approval_claim")
                self.assertIsNone(r_bad["explanation"])

            with patch("ai_provider.build_provider", return_value=_Prov(_bad_num)):
                r_bad_n = ok(
                    self.owner.post(
                        f"{PR}/{pid}/alternatives/compare/explain",
                        json={
                            "baseline_id": ev_base_fea["id"],
                            "candidate_id": ev_cand_ok["id"],
                        },
                    ),
                    200,
                )
                self.assertEqual(r_bad_n["status"], "invalid_output")
                self.assertEqual(r_bad_n["reason_code"], "ungrounded_measurement")

        assert UUID(ev_cand_ok["id"])
