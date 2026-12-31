"""Protected access checks with immutable, revision-scoped input snapshots."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

import bindings
import cad
import components
import engineering
from access import ADMIN, EXPORT, WRITE, audit, membership, transaction
from components import require
from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from path_types import (
    Execute,
    Margin,
    PathConfiguration,
    PathEvidence,
    PathInput,
    PathMeasurement,
    Rule,
    Spec,
    Summary,
)
from psycopg.types.json import Jsonb

router = APIRouter(prefix="/api/projects/{project}")
RULES = "/path-rules"
BASE = "/revisions/{key}"
SPECS = BASE + "/paths"
RESULTS = BASE + "/path-results"


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


@router.get(RULES, response_model=list[Rule])
def history(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return db.execute(
            "SELECT id,project_id,version,author,created,policy FROM path_rules WHERE project_id=%s ORDER BY created",
            (project,),
        ).fetchall()


@router.post(RULES, response_model=Rule, status_code=201)
def margin(request: Request, project: UUID, body: Margin):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        ids = sorted(body.selectors)
        if body.scope in ("model", "class"):
            table = "models" if body.scope == "model" else "component_classes"
            for oid in ids:
                require(
                    db.execute(
                        f"SELECT id FROM {table} WHERE project_id=%s AND id=%s",
                        (project, oid),
                    ).fetchone()
                )
        pairs = [(i.target_id, i.obstacle_id) for i in body.interfaces]
        if body.scope == "occurrence":
            pairs.append(ids)
        for pair in pairs:
            rows = db.execute(
                """SELECT r.id,r.model_id FROM occurrences o JOIN revisions r ON o.revision_id=r.id JOIN models m ON r.model_id=m.id
   WHERE m.project_id=%s AND o.id=ANY(%s)""",
                (project, list(pair)),
            ).fetchall()
            if (
                len(rows) != len(set(pair))
                or rows[0] != rows[-1]
                or (body.scope == "model" and rows[0]["model_id"] != ids[0])
            ):
                raise HTTPException(404, "Interface or selector unavailable")
        body.selectors = ids
        selector = fingerprint([body.kind, body.scope, list(map(str, ids))])
        old = db.execute(
            "SELECT id,version FROM path_rules WHERE project_id=%s AND selector=%s ORDER BY version DESC LIMIT 1",
            (project, selector),
        ).fetchone()
        if (old and old["id"]) != body.previous:
            raise HTTPException(409, "Provide latest rule version")
        row = db.execute(
            """INSERT INTO path_rules(project_id,selector,version,author,policy) VALUES(%s,%s,%s,%s,%s)
   RETURNING id,project_id,version,author,created,policy""",
            (
                project,
                selector,
                old["version"] + 1 if old else 1,
                actor,
                Jsonb(body.model_dump(mode="json")),
            ),
        ).fetchone()
        audit(db, actor, "path.rule", project, row["id"], minimum=body.normalized())
        return row


def latest(db, key, version):
    spec = require(
        db.execute(
            "SELECT * FROM path_specs WHERE revision_id=%s AND id=%s", (key, version)
        ).fetchone()
    )
    if db.execute(
        "SELECT 1 FROM path_specs WHERE series=%s AND version>%s",
        (spec["series"], spec["version"]),
    ).fetchone():
        raise HTTPException(409, "Superseded specification")
    return spec


@router.post(SPECS, response_model=Spec, status_code=201)
def define(request: Request, project: UUID, key: UUID, body: PathInput):
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        model = components.revision(db, project, key)["model_id"]
        if body.target_id:
            components.occurrence(db, key, body.target_id)
        nominal = body.model_dump(mode="json")
        existing = db.execute(
            "SELECT * FROM path_specs WHERE revision_id=%s AND nominal=%s",
            (key, Jsonb(nominal)),
        ).fetchone()
        if existing:
            return existing
        old = latest(db, key, body.previous) if body.previous else None
        if old and old["nominal"].get("required", True) and not body.required:
            raise HTTPException(409, "Required checks cannot be downgraded")
        if old and old["nominal"]["kind"] != body.kind:
            raise HTTPException(409, "Check kind changed")
        row = db.execute(
            """INSERT INTO path_specs(project_id,model_id,revision_id,target_id,series,version,nominal,normalized,author)
  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                project,
                model,
                key,
                body.target_id,
                old["series"] if old else uuid4(),
                old["version"] + 1 if old else 1,
                Jsonb(nominal),
                Jsonb(body.normalized()),
                actor,
            ),
        ).fetchone()
        if old:
            origin = db.execute(
                "SELECT * FROM path_origins WHERE spec_id=%s", (old["id"],)
            ).fetchone()
            if origin:
                if body.target_id is not None:
                    raise HTTPException(
                        409, "Use confirmed mapping for inherited targets"
                    )
                db.execute(
                    "INSERT INTO path_origins VALUES(%s,%s,%s)",
                    (row["id"], origin["parent_spec"], origin["root_series"]),
                )
        audit(db, actor, "path.define", project, row["id"])
        return row


@router.get(SPECS, response_model=list[Spec])
def specifications(request: Request, project: UUID, key: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        components.revision(db, project, key)
        return db.execute(
            "SELECT * FROM path_specs WHERE revision_id=%s ORDER BY created", (key,)
        ).fetchall()


def snapshot(db, project, key, version):
    model = components.revision(db, project, key)["model_id"]
    db.execute("SELECT id FROM models WHERE id=%s FOR SHARE", (model,))
    spec = jsonable_encoder(latest(db, key, version))
    binding = bindings.resolve(db, spec)
    s = spec["normalized"]
    rev = db.execute(
        """SELECT r.digest,v.id run_id,(SELECT max(number) FROM revisions WHERE model_id=r.model_id) head
 FROM revisions r JOIN validation_runs v ON r.id=v.revision_id AND v.is_initial WHERE r.id=%s""",
        (key,),
    ).fetchone()
    records = {
        str(o["id"]): dict(
            signature=o["signature"], trace=o["identity_data"], **o["properties"]
        )
        for o in db.execute(
            "SELECT id,signature,identity_data,properties FROM occurrences WHERE revision_id=%s",
            (key,),
        )
    }
    classes = jsonable_encoder(components.assignments(db, key))
    rules = []
    for r in db.execute(
        "SELECT DISTINCT ON(selector) * FROM path_rules WHERE project_id=%s ORDER BY selector,version DESC",
        (project,),
    ):
        policy = r["policy"]
        if policy["kind"] != s["kind"] or (
            policy["scope"] == "model" and str(model) not in policy["selectors"]
        ):
            continue
        rules.append(
            dict(
                **policy,
                id=str(r["id"]),
                version=r["version"],
                minimum_mm=Margin(**policy).normalized(),
            )
        )
    resolution = {}
    for oid in records:
        if oid == s["target_id"] and s["kind"] in ("installation", "removal"):
            continue
        rule, basis = engineering.select(rules, classes, s["target_id"], oid)
        resolution[oid] = {"rule": rule, "basis": basis}
    data = jsonable_encoder(
        dict(
            **rev,
            spec=spec,
            binding=binding,
            occurrences=records,
            assignments=classes,
            resolution=resolution,
            engine="continuous-axis-1 / " + cad.ENGINE,
            policy_engine=engineering.ENGINE,
            contact_mm=engineering.CONTACT,
            volume_mm3=engineering.VOLUME,
            scope="All revision obstacles, envelope mount checked separately",
        )
    )
    # A later revision guards in-flight work without invalidating historical cache keys.
    return {
        "configuration": fingerprint({k: v for k, v in data.items() if k != "head"}),
        "inputs": data,
    }


@router.get(SPECS + "/{version}", response_model=PathConfiguration)
def configuration(request: Request, project: UUID, key: UUID, version: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return snapshot(db, project, key, version)


def worker(data, raw):
    if not cad.lock.acquire(False):
        raise HTTPException(409, "CAD busy. Retry shortly")
    try:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "part.step").write_bytes(raw)
            (root / "input.json").write_text(json.dumps(data, allow_nan=False))
            subprocess.run(
                [sys.executable, str(cad.ROOT / "motion_kernel.py"), folder],
                timeout=90,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            result = json.loads((root / "output.json").read_text())
            if "reason" in result:
                return result
            rows = [PathMeasurement(**r) for r in result["obstacles"]]
            if (
                not result["overlay"]
                or not rows
                or sorted(str(r.obstacle_id) for r in rows)
                != sorted(data["resolution"])
            ):
                raise ValueError
            return result
    except subprocess.TimeoutExpired:
        return {"reason": "CAD timeout", "retryable": True}
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError):
        return {"reason": "CAD calculation failed", "retryable": True}
    finally:
        cad.lock.release()


SUMMARY = """SELECT id,project_id,revision_id,spec_id,run_id,configuration,inputs->'spec'->'normalized'->>'kind' kind,outcome,reason,retryable,author,created """


def read(db, key, result):
    row = require(
        db.execute(
            SUMMARY
            + ",inputs,overlay FROM path_results WHERE revision_id=%s AND id=%s",
            (key, result),
        ).fetchone()
    )
    row["obstacles"] = [
        r["measurement"]
        for r in db.execute(
            "SELECT measurement FROM path_obstacles WHERE result_id=%s ORDER BY obstacle_id",
            (result,),
        )
    ]
    return PathEvidence(**row)


@router.post(SPECS + "/{version}/evaluations", response_model=PathEvidence)
def execute(request: Request, project: UUID, key: UUID, version: UUID, body: Execute):
    def verify(db, actor):
        membership(db, actor, project, WRITE)
        current = snapshot(db, project, key, version)
        if current["configuration"] != body.configuration:
            raise HTTPException(409, "Configuration changed")
        return current["inputs"]

    with transaction(request) as (db, actor):
        data = verify(db, actor)
        old = db.execute(
            "SELECT id FROM path_results WHERE configuration=%s AND NOT retryable",
            (body.configuration,),
        ).fetchone()
        if old:
            return read(db, key, old["id"])
        raw = db.execute(
            "SELECT source_step FROM revisions WHERE id=%s", (key,)
        ).fetchone()["source_step"]
    if data.get("binding") and not data["spec"]["normalized"]["target_id"]:
        result = {
            "reason": "Unresolved target. Confirm a one-to-one occurrence mapping and revalidate"
        }
    else:
        result = worker(data, raw)
    rows = result.get("obstacles", [])
    reason = result.get("reason")
    if not reason and any(not v["rule"] for v in data["resolution"].values()):
        reason = "Missing or unresolved margin rule"
    outcome = (
        "incomplete"
        if reason
        else next(
            x
            for x in ("blocked", "review", "clear")
            if any(r["outcome"] == x for r in rows)
        )
    )
    with transaction(request) as (db, actor):
        if verify(db, actor)["head"] != data["head"]:
            raise HTTPException(409, "Revision changed during calculation")
        row = db.execute(
            """INSERT INTO path_results(project_id,revision_id,spec_id,run_id,configuration,inputs,outcome,reason,overlay,retryable,author)
  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (
                project,
                key,
                version,
                data["run_id"],
                body.configuration,
                Jsonb(data),
                outcome,
                reason,
                Jsonb(result.get("overlay")),
                result.get("retryable", False),
                actor,
            ),
        ).fetchone()
        if not row:
            return read(
                db,
                key,
                db.execute(
                    "SELECT id FROM path_results WHERE configuration=%s AND NOT retryable",
                    (body.configuration,),
                ).fetchone()["id"],
            )
        for r in rows:
            db.execute(
                "INSERT INTO path_obstacles(project_id,revision_id,result_id,obstacle_id,rule_id,measurement) VALUES(%s,%s,%s,%s,%s,%s)",
                (project, key, row["id"], r["obstacle_id"], r["rule_id"], Jsonb(r)),
            )
        audit(db, actor, "path." + outcome, project, row["id"])
        return read(db, key, row["id"])


@router.get(RESULTS, response_model=list[Summary])
def results(request: Request, project: UUID, key: UUID, run_id: UUID | None = None):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        components.revision(db, project, key)
        return db.execute(
            SUMMARY
            + " FROM path_results WHERE revision_id=%s AND (%s::uuid IS NULL OR run_id=%s) ORDER BY created",
            (key, run_id, run_id),
        ).fetchall()


@router.get(RESULTS + "/{result}", response_model=PathEvidence)
def detail(request: Request, project: UUID, key: UUID, result: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        components.revision(db, project, key)
        return read(db, key, result)


@router.get(RESULTS + "/{result}/evidence", response_model=PathEvidence)
def export(request: Request, project: UUID, key: UUID, result: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        components.revision(db, project, key)
        evidence = read(db, key, result)
        audit(db, actor, "path.export", project, result)
        return evidence
