"""Immutable manifests over existing B02 and B03 results."""

from datetime import datetime
from uuid import UUID

import bindings
import cad
import components
import paths
import runs
import store
from access import WRITE, audit, membership, transaction
from contracts import Evidence, Wire
from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from path_types import PathEvidence
from psycopg.types.json import Jsonb

router = APIRouter(prefix="/api/projects/{project}")
BASE = "/revisions/{key}/validation"
KINDS = ["maintenance", "tool", "removal", "installation"]


class Check(Wire):
    kind: str
    subject: UUID
    state: str
    severity: str
    required: bool
    reason: str | None = None
    result_id: UUID | None = None
    obstacles: int = 0


class Manifest(Wire):
    static: Evidence
    motions: list[PathEvidence]
    checks: list[Check]
    not_requested: list[str]
    mapping_version: int
    mappings: list[dict]
    static_inputs: dict
    lineages: dict[str, str]
    evaluated_at: datetime | None


class Header(Wire):
    id: UUID
    seq: int
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    run_id: UUID
    configuration: str
    retryable: bool
    author: UUID
    created: datetime


class Bundle(Header):
    snapshot: Manifest


class Status(Wire):
    configuration: str
    latest: UUID | None
    stale: bool
    head: bool
    paths: dict[str, str]
    not_requested: list[str]
    history: list[Header]


class Recheck(runs.Evaluate):
    request_key: UUID


def fetch(db, project, bundle):
    return components.require(
        db.execute(
            "SELECT * FROM validation_bundles WHERE project_id=%s AND id=%s",
            (project, bundle),
        ).fetchone()
    )


def plan(db, project, key):
    from revisions import configuration_for

    rev = components.revision(db, project, key)
    model = rev["model_id"]
    db.execute("SELECT id FROM models WHERE id=%s FOR SHARE", (model,))
    initial, ids, static = configuration_for(db, project, key)
    head = db.execute(
        "SELECT max(number) n FROM revisions WHERE model_id=%s", (model,)
    ).fetchone()["n"]
    motions = bindings.specs(db, key)
    configs = {
        str(s["id"]): paths.snapshot(db, project, key, s["id"])["configuration"]
        for s in motions
    }
    active, _, seq = components.links(db, initial["parent_id"], key)
    # A withdrawn classification can restore an earlier rule set but cannot restore its approval.
    class_epoch = db.execute(
        "SELECT max(seq) n FROM component_events WHERE revision_id=%s AND class_id IS NOT NULL AND state IN ('confirmed','withdrawn')",
        (key,),
    ).fetchone()["n"]
    signature = paths.fingerprint(
        [
            str(project),
            initial["digest"],
            static["configuration"],
            configs,
            seq,
            cad.ENGINE,
            "bundle-1",
            class_epoch,
        ]
    )
    missing = [k for k in KINDS if k not in {m["nominal"]["kind"] for m in motions}]
    history = db.execute(
        """SELECT id,seq,project_id,model_id,revision_id,run_id,configuration,retryable,author,created
 FROM validation_bundles WHERE revision_id=%s ORDER BY seq DESC""",
        (key,),
    ).fetchall()
    latest = history[0] if history else None
    status = Status(
        configuration=signature,
        latest=latest and latest["id"],
        stale=not latest or latest["configuration"] != signature,
        head=head == rev["number"],
        paths=configs,
        not_requested=missing,
        history=history,
    )
    return status, initial, ids, static, motions, list(active.values()), seq


def checks(static, motions):
    rows = []
    for f in static["pairs"]:
        state = {
            "clear": "passed",
            "contact": "review",
            "incomplete": "incomplete",
        }.get(f["status"], "failed")
        rows.append(
            Check(
                kind="static",
                subject=f["id"],
                state=state,
                severity=f["severity"],
                required=True,
                reason=f["evaluation"]["basis"]
                if state == "incomplete" and f["evaluation"]
                else None,
            )
        )
    for m in motions:
        reason = m.reason
        state = {
            "clear": "passed",
            "blocked": "failed",
            "review": "review",
            "incomplete": "incomplete",
        }[m.outcome]
        if m.retryable:
            state = "failed_to_compute"
        elif reason and any(
            x in reason.lower()
            for x in ("supported", "only fixed", "verified box", "multi-solid")
        ):
            state = "unsupported"
        severity = "none" if state == "passed" else "review"
        if state == "failed":
            severity = max(
                (
                    "high"
                    if o.geometric == "clash"
                    else m.inputs["resolution"][str(o.obstacle_id)]["rule"]["severity"]
                    for o in m.obstacles
                    if o.outcome == "blocked"
                ),
                key=["low", "medium", "high"].index,
            )
        rows.append(
            Check(
                kind=m.kind,
                subject=m.spec_id,
                state=state,
                severity=severity,
                required=m.inputs["spec"]["nominal"].get("required", True),
                reason=reason,
                result_id=m.id,
                obstacles=len(m.obstacles),
            )
        )
    return rows


def validate(request, project, key, body=None):
    token = body and body.request_key
    digest = paths.fingerprint(
        [str(project), str(key), body.configuration if body else "automatic"]
    )
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE)
        previous = bindings.replay(db, actor, token, "validate", digest)
        if previous:
            return fetch(db, project, previous)
        status, *_ = plan(db, project, key)
        if body is None and (status.latest or not status.head):
            return None
        if body and body.configuration != status.configuration:
            raise HTTPException(409, "Stale validation plan")
        if not status.stale and not status.history[0].retryable:
            bindings.remember(db, actor, token, "validate", digest, status.latest)
            return fetch(db, project, status.latest)
        head = db.execute(
            "SELECT max(number) n FROM revisions WHERE model_id=(SELECT model_id FROM revisions WHERE id=%s)",
            (key,),
        ).fetchone()["n"]
    # No open transaction spans a CAD worker. Partial evidence remains independently readable.
    results = [
        paths.execute(
            request, project, key, UUID(sid), paths.Execute(configuration=signature)
        )
        for sid, signature in status.paths.items()
    ]
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        previous = bindings.replay(db, actor, token, "validate", digest)
        if previous:
            return fetch(db, project, previous)
        now, original, ids, static, motions, links, seq = plan(db, project, key)
        model = original["model_id"]
        if (
            now.configuration != status.configuration
            or head
            != db.execute(
                "SELECT max(number) n FROM revisions WHERE model_id=%s", (model,)
            ).fetchone()["n"]
        ):
            raise HTTPException(409, "Validation inputs changed")
        if now.latest != status.latest:
            if now.stale:
                raise HTTPException(409, "Validation superseded")
            bindings.remember(db, actor, token, "validate", digest, now.latest)
            return fetch(db, project, now.latest)
        minimum = db.execute(
            "SELECT minimum_mm FROM projects WHERE id=%s", (project,)
        ).fetchone()["minimum_mm"]
        rule = (
            store.minimum_rule(db, model, minimum)
            if minimum is not None
            else original["rule_id"]
        )
        run = runs.insert(db, actor, model, rule, static, original["pairs"], ids)
        evidence = store.load(db, key, False, run)
        when = db.execute(
            "SELECT evaluated_at FROM validation_runs WHERE id=%s", (run,)
        ).fetchone()["evaluated_at"]
        snapshot = Manifest(
            static=evidence,
            motions=results,
            checks=checks(evidence, results),
            not_requested=now.not_requested,
            mapping_version=seq,
            mappings=jsonable_encoder(links),
            static_inputs={
                **static,
                "traces": {
                    str(p.id): jsonable_encoder(p.trace)
                    for p in components.components(db, key)
                },
            },
            lineages={str(m["id"]): str(m["lineage"]) for m in motions},
            evaluated_at=when,
        )
        row = db.execute(
            """INSERT INTO validation_bundles(project_id,model_id,revision_id,run_id,configuration,snapshot,retryable,author)
  VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                project,
                model,
                key,
                run,
                status.configuration,
                Jsonb(snapshot.model_dump(mode="json")),
                any(r.retryable for r in results),
                actor,
            ),
        ).fetchone()
        audit(db, actor, "validation.bundle", project, row["id"])
        bindings.remember(db, actor, token, "validate", digest, row["id"])
        return row


def automatic(request, project, key):
    validate(request, project, key)


@router.get(BASE, response_model=Status)
def status(request: Request, project: UUID, key: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return plan(db, project, key)[0]


@router.post(BASE, response_model=Bundle)
def revalidate(request: Request, project: UUID, key: UUID, body: Recheck):
    return validate(request, project, key, body)


@router.get("/bundles/{bundle}", response_model=Bundle)
def detail(request: Request, project: UUID, bundle: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return fetch(db, project, bundle)
